"""Bounded plugin inspection and settings conversion, never importing plugins in the host."""

from __future__ import annotations

import importlib
import inspect
import json
import os
import selectors
import subprocess
import sys
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from functools import lru_cache
from importlib.metadata import EntryPoint
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from types import MappingProxyType
from typing import Any, cast

from pydantic import TypeAdapter

from solarr_plugin_api import PluginManifest

#: Characters kept of the error that stopped a definition from loading.
_MAX_CAUSE = 300
#: The most a settings conversion may answer, as JSON.
_MAX_ANSWER = 1024 * 1024
#: The child's first argument when it converts settings rather than inspects.
_UPGRADE = "--upgrade"


def _resolve(module: str, name: str) -> Any:
    found: Any = importlib.import_module(module)
    for part in name.split("."):
        found = getattr(found, part)
    return found


def importable_name(function: object, what: str) -> tuple[str, str]:
    """The module and qualified name a child imports ``function`` by.

    Refuses what cannot be imported by name: a lambda, a function defined
    inside another, or a method bound to an object (importing its name gives
    the plain function, without the object). A classmethod is importable.
    """

    if inspect.ismethod(function) and not inspect.isclass(function.__self__):
        raise TypeError(f"plugin {what} must be importable")

    module = getattr(function, "__module__", None)
    name = getattr(function, "__qualname__", None)
    if not isinstance(module, str) or not isinstance(name, str) or not module or not name:
        raise TypeError(f"plugin {what} must be importable")
    if "<" in name:  # <lambda>, or <locals> of another function
        raise TypeError(f"plugin {what} must be importable")
    return module, name


@dataclass(frozen=True, slots=True)
class FactoryReference:
    """A plugin's factory by name; ``path`` is its managed folder, if it has one."""

    module: str
    name: str
    path: str | None = None

    def __call__(self, configuration: Mapping[str, str]) -> Any:
        """Only the explicitly injected in-process channel uses this path."""
        if self.path is not None:
            raise RuntimeError("a managed plugin runs only in its own process")
        return _resolve(self.module, self.name)(configuration)


@dataclass(frozen=True, slots=True)
class InspectedPlugin:
    """What inspection learned of one definition, without importing it in the host."""

    manifest: PluginManifest
    factory: FactoryReference
    #: Its settings conversion, if it declares one.
    upgrade: FactoryReference | None


def describe(error: BaseException) -> str:
    """The error's type and the first line of its message, bounded in length."""
    return f"{type(error).__name__}: {error}".splitlines()[0][:_MAX_CAUSE]


def _cause_file(result: Path) -> Path:
    return result.with_suffix(".error")


@lru_cache(maxsize=128)
def inspect_entry_point(
    value: str, definition_name: str, timeout: float = 15.0, path: str | None = None
) -> InspectedPlugin:
    """Load one definition in a child, from the folder ``path`` when given.

    When the child fails, ``CalledProcessError.stderr`` is the one line that
    ``describe`` made of its error, or None if it left none.
    """

    # A file keeps arbitrary plugin stdout out of the protocol and prevents
    # capture_output from retaining an unbounded stream of plugin logging.
    with TemporaryDirectory(prefix="solarr-discover-") as directory:
        result = Path(directory) / "definition.json"
        command = [sys.executable, "-m", "solarr.plugins.discovery"]
        command += [value, definition_name, str(result)]
        if path is not None:
            command.append(path)
        try:
            subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                check=True,
            )
        except subprocess.CalledProcessError as error:
            with suppress(OSError), _cause_file(result).open(errors="replace") as cause:
                error.stderr = cause.read(_MAX_CAUSE)
            raise
        if result.stat().st_size > 1024 * 1024:
            raise ValueError("plugin definition exceeds 1 MiB")
        manifest, module, name, upgrade = json.loads(result.read_text())
    return InspectedPlugin(
        TypeAdapter(PluginManifest).validate_json(json.dumps(manifest), strict=True),
        FactoryReference(module, name, path),
        None if upgrade is None else FactoryReference(*upgrade, path),
    )


class UpgradeFailed(ValueError):
    """A settings conversion failed, ran out of time or answered unusably.

    The message may repeat what the conversion said, which may hold a setting:
    redact it before showing it to anyone.
    """


def run_upgrade(
    upgrade: FactoryReference,
    from_version: int,
    configuration: Mapping[str, str],
    timeout: float = 15.0,
) -> dict[str, str]:
    """Convert settings saved under ``from_version`` with a plugin's conversion.

    It runs in a child, as inspection does, from the plugin's folder when it has
    one; a built-in takes the same path. The settings go in on the child's
    stdin, never its command line or environment, and the answer comes back on a
    pipe of its own, so whatever the plugin prints cannot corrupt it. One
    deadline covers starting the child, writing, reading and stopping it.
    """

    deadline = monotonic() + timeout
    request = json.dumps({"from_version": from_version, "configuration": dict(configuration)})
    command = [sys.executable, "-m", "solarr.plugins.discovery", _UPGRADE]
    try:
        answer, child_end = os.pipe()
    except OSError as error:
        raise UpgradeFailed(
            f"the settings conversion could not start: {describe(error)}"
        ) from error
    try:
        command += [upgrade.module, upgrade.name, str(child_end)]
        if upgrade.path is not None:
            command.append(upgrade.path)
        try:
            child = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                pass_fds=(child_end,),
            )
        except OSError as error:
            raise UpgradeFailed(
                f"the settings conversion could not start: {describe(error)}"
            ) from error
        finally:
            os.close(child_end)
        try:
            received = _exchange(child, request.encode(), answer, deadline)
        except BaseException:
            child.kill()
            child.wait()
            raise
        _stop(child, deadline)
    except TimeoutError:
        raise UpgradeFailed(
            f"the settings conversion did not finish within {timeout:g} s"
        ) from None
    except OSError as error:
        raise UpgradeFailed(f"the settings conversion failed: {describe(error)}") from error
    finally:
        os.close(answer)
    return _converted(received)


def _exchange(
    child: subprocess.Popen[bytes], request: bytes, answer: int, deadline: float
) -> bytes:
    """Write ``request`` to the child's stdin while reading its whole answer."""

    stdin = child.stdin
    assert stdin is not None
    os.set_blocking(stdin.fileno(), False)
    sent = 0
    received = bytearray()
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(stdin.fileno(), selectors.EVENT_WRITE)
            selector.register(answer, selectors.EVENT_READ)
            while True:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError
                for key, _events in selector.select(remaining):
                    if key.fd == answer:
                        chunk = os.read(answer, 65536)
                        if not chunk:
                            return bytes(received)
                        received += chunk
                        if len(received) > _MAX_ANSWER:
                            raise UpgradeFailed("the converted settings exceed 1 MiB")
                        continue
                    try:
                        sent += os.write(key.fd, request[sent:])
                    except BrokenPipeError:  # it stopped reading; its answer says why
                        sent = len(request)
                    if sent == len(request):
                        selector.unregister(key.fd)
                        stdin.close()
    finally:
        with suppress(OSError):
            stdin.close()


def _stop(child: subprocess.Popen[bytes], deadline: float) -> None:
    """Let the child exit until the deadline, then kill it."""

    try:
        child.wait(max(0.0, deadline - monotonic()))
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def _converted(received: bytes) -> dict[str, str]:
    try:
        answer = json.loads(received)
    except ValueError:
        raise UpgradeFailed("the settings conversion stopped without an answer") from None
    if not isinstance(answer, dict):
        raise UpgradeFailed("the settings conversion stopped without an answer")
    answer = cast(dict[str, object], answer)
    if "error" in answer:
        raise UpgradeFailed(f"the settings conversion failed: {answer['error']}")
    converted = answer.get("configuration")
    if not isinstance(converted, dict) or not all(
        isinstance(value, str) for value in cast(dict[str, object], converted).values()
    ):
        raise UpgradeFailed("the converted settings must map names to text")
    return cast(dict[str, str], converted)


def main() -> None:
    if sys.argv[1:2] == [_UPGRADE]:
        module, name, answer, *path = sys.argv[2:]
        sys.path[:0] = path
        _write_upgrade(module, name, int(answer))
        return
    value, definition_name, output, *path = sys.argv[1:]
    sys.path[:0] = path
    try:
        _write_definition(value, definition_name, Path(output))
    except BaseException as error:
        _cause_file(Path(output)).write_text(describe(error), errors="replace")
        raise


def _write_upgrade(module: str, name: str, answer_fd: int) -> None:
    # Nothing the plugin starts inherits the answer pipe.
    os.set_inheritable(answer_fd, False)
    with os.fdopen(answer_fd, "w", encoding="utf-8") as answer:
        try:
            request = json.load(sys.stdin)
            converted = _resolve(module, name)(
                request["from_version"], MappingProxyType(request["configuration"])
            )
            if not isinstance(converted, Mapping):
                raise TypeError("a settings conversion must return a mapping")
            reply: object = {"configuration": dict(cast(Mapping[str, object], converted))}
            text = json.dumps(reply)
        except BaseException as error:  # noqa: BLE001 -- every failure is the plugin's answer
            text = json.dumps({"error": describe(error)})
        answer.write(text)
    # A thread the plugin left running must not hold the child open.
    os._exit(0)


def _write_definition(value: str, definition_name: str, output: Path) -> None:
    import solarr_plugin_api

    definition = EntryPoint(name="candidate", value=value, group="solarr").load()
    if not isinstance(definition, getattr(solarr_plugin_api, definition_name)):
        raise TypeError("invalid plugin definition")
    module, name = importable_name(definition.factory, "factory")
    upgrade = (
        None
        if definition.upgrade_configuration is None
        else importable_name(definition.upgrade_configuration, "settings conversion")
    )
    manifest = TypeAdapter(PluginManifest).dump_json(
        cast(PluginManifest, definition.manifest), warnings="error"
    )
    output.write_text(json.dumps([json.loads(manifest), module, name, upgrade]))


if __name__ == "__main__":
    main()
