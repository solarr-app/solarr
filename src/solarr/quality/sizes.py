"""Quality size limits applied to a release (ADR-0048).

Pure over its inputs. A limit is stated the way upstream states it, in
megabytes per minute of runtime with one megabyte being 1024 × 1024 bytes, so a
release's allowed range is the limit times the runtime of everything it covers.
Bounds are inclusive: only a size strictly below the minimum or strictly above
the maximum is refused.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "MEGABYTE",
    "SIZE_STEP",
    "SizeLimit",
    "SizeVerdict",
    "check_size",
    "format_bytes",
    "size_rank",
]

#: Upstream's `Megabytes()`: a binary megabyte.
MEGABYTE = 1024 * 1024


@dataclass(frozen=True, slots=True)
class SizeLimit:
    """One quality's limits, in MB per minute.

    ``maximum`` of ``None`` or ``0`` is unlimited, as upstream reads it; a
    ``minimum`` of ``0`` admits everything. ``preferred`` never refuses a
    release: it only ranks accepted ones (``size_rank``), and ``None`` prefers
    the largest. It is not checked against the range, because a compat client
    may have stored one outside it and the ranking still reads it as stored.
    """

    minimum: float = 0
    maximum: float | None = None
    preferred: float | None = None

    def __post_init__(self) -> None:
        if self.minimum < 0:
            raise ValueError(f"size minimum must not be negative: {self.minimum}")
        if self.preferred is not None and self.preferred < 0:
            raise ValueError(f"size preference must not be negative: {self.preferred}")
        # The same rule the stored row and the compat write apply, so every
        # entry point refuses the same values.
        if self.maximum is not None and self.maximum < self.minimum:
            raise ValueError(
                f"size maximum {self.maximum} must not be below the minimum {self.minimum}"
            )

    @property
    def bounded_above(self) -> bool:
        return bool(self.maximum)

    @property
    def enabled(self) -> bool:
        return self.minimum > 0 or self.bounded_above


@dataclass(frozen=True, slots=True)
class SizeVerdict:
    """A refusal, or the note an accepted release carries (possibly empty)."""

    refusal: str | None = None
    note: str = ""


def format_bytes(value: float) -> str:
    """A byte count in binary units, one decimal place above bytes."""

    units = ("B", "KiB", "MiB", "GiB", "TiB")
    amount = float(value)
    for unit in units:
        if amount < 1024 or unit == units[-1]:
            return f"{int(amount)} {unit}" if unit == "B" else f"{amount:.1f} {unit}"
        amount /= 1024
    raise AssertionError("unreachable")


def _bytes_per_minute(rate: float) -> int:
    """Upstream's ``Convert.ToInt64(rate * 1024 * 1024)``, which rounds half to even.

    Rounded before multiplying by the runtime, as upstream does, so a
    fractional rate such as ``199.9`` puts the boundary on the same byte.
    """

    return round(rate * MEGABYTE)


#: Upstream compares release sizes in steps of 200 binary megabytes.
SIZE_STEP = 200 * MEGABYTE


def size_rank(
    preferred: float | None,
    size: int | None,
    runtime: int | None,
    *,
    step: int = SIZE_STEP,
) -> int:
    """How well a release's size suits its quality; higher ranks first.

    Upstream's ``DownloadDecisionComparer.CompareSize``, the last tie-break
    between releases the rest of the decision considers equal. With a
    preferred size and a known runtime the release closest to
    ``preferred × runtime`` wins; with no preference, or no runtime, the
    larger release wins. Either way the bytes are truncated toward zero to
    ``step`` first (upstream's ``Round(200.Megabytes())`` for video), so
    releases within one step tie. A preference of 0 is still a preference, for
    the smallest release, as upstream's ``HasValue`` reads it; an unknown size
    counts as 0, as upstream's ``Release.Size`` does.
    """

    if step <= 0:
        raise ValueError(f"size step must be positive: {step}")
    released = size or 0
    if preferred is None or runtime is None or runtime <= 0:
        return released // step * step
    target = _bytes_per_minute(preferred) * runtime
    return -(abs(released - target) // step * step)


def _rate(value: float) -> str:
    return f"{int(value)}" if float(value).is_integer() else f"{value:g}"


def check_size(
    limit: SizeLimit | None, size: int | None, runtime: int | None, quality: str
) -> SizeVerdict:
    """Apply one quality's limit to a release of ``size`` bytes covering ``runtime`` minutes.

    No limit, or a disabled one, is silent. An unknown size or runtime is not
    checked, and says so, so an explanation never implies a check that did not
    happen (ADR-0048 Decision 2).
    """

    if limit is None or not limit.enabled:
        return SizeVerdict()
    if not size or size <= 0:
        return SizeVerdict(note="size not checked: release size unknown")
    if runtime is None or runtime <= 0:
        return SizeVerdict(note="size not checked: runtime unknown")
    minimum = _bytes_per_minute(limit.minimum) * runtime
    if size < minimum:
        return SizeVerdict(
            f"size {format_bytes(size)} is below the {format_bytes(minimum)} minimum for "
            f"{quality} ({runtime} min at {_rate(limit.minimum)} MB/min)"
        )
    if limit.maximum:
        maximum = _bytes_per_minute(limit.maximum) * runtime
        if size > maximum:
            return SizeVerdict(
                f"size {format_bytes(size)} is above the {format_bytes(maximum)} maximum for "
                f"{quality} ({runtime} min at {_rate(limit.maximum)} MB/min)"
            )
    return SizeVerdict()
