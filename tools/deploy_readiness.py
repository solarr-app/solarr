"""Bounded authenticated startup checks; upload this stdlib script with a release.

SOLARR_API_KEY is read from the remote environment, never a command argument.
Each request runs in a child so its deadline includes DNS, headers and body.
"""

from __future__ import annotations

import argparse
import http.client
import json
import math
import os
import subprocess
import sys
from time import monotonic, sleep
from urllib.parse import urlsplit

ENDPOINTS = ("health", "overview", "diagnostics/status")


def probe(base_url: str, endpoint: str, timeout: float) -> int:
    """Read a complete JSON response, without following redirects or printing data."""

    url = urlsplit(base_url)
    if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
        raise ValueError("expected an HTTP(S) base URL without credentials")
    if url.query or url.fragment:
        raise ValueError("base URL must not contain a query or fragment")
    connection_type = (
        http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    )
    connection = connection_type(url.hostname, url.port, timeout=timeout)
    try:
        connection.request(
            "GET",
            url.path.rstrip("/") + "/api/v1/" + endpoint,
            headers={"X-Api-Key": os.environ["SOLARR_API_KEY"]},
        )
        response = connection.getresponse()
        if response.status != 200:
            print(f"HTTP {response.status}", flush=True)
            return 2 if response.status in {401, 403} else 1
        body = response.read(1024 * 1024 + 1)
        if len(body) > 1024 * 1024 or not isinstance(json.loads(body), dict):
            print("invalid JSON object response", flush=True)
            return 1
        return 0
    except (OSError, ValueError, http.client.HTTPException) as error:
        print(type(error).__name__, flush=True)
        return 1
    finally:
        connection.close()


def wait_for_readiness(
    base_url: str, *, budget: float = 60, request_timeout: float = 15, interval: float = 2
) -> bool:
    """Require one complete passing sweep within a single total startup budget."""

    deadline = monotonic() + budget
    attempt = 0
    while monotonic() < deadline:
        attempt += 1
        for endpoint in ENDPOINTS:
            remaining = deadline - monotonic()
            if remaining <= 0:
                print(f"readiness FAILED: budget exhausted before {endpoint}", flush=True)
                return False
            limit = min(request_timeout, remaining)
            started = monotonic()
            print(f"readiness attempt={attempt} endpoint={endpoint} starting", flush=True)
            try:
                result = subprocess.run(
                    [
                        sys.executable,
                        os.path.abspath(__file__),
                        "--base-url",
                        base_url,
                        "--probe",
                        endpoint,
                        "--request-timeout",
                        str(limit),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=limit,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                code, detail = 1, "deadline exceeded"
            else:
                code, detail = result.returncode, result.stdout.strip() or "probe failed"
            elapsed = monotonic() - started
            print(
                f"readiness endpoint={endpoint} elapsed={elapsed:.2f}s "
                + ("PASS" if code == 0 else f"FAIL {detail}"),
                flush=True,
            )
            if code == 2:
                print("readiness FAILED: authentication refused", flush=True)
                return False
            if code != 0 or monotonic() >= deadline:
                break
        else:
            print("readiness PASS: health, overview, diagnostics/status", flush=True)
            return True
        sleep(min(interval, max(0, deadline - monotonic())))
    print("readiness FAILED: startup budget exhausted", flush=True)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:18989")
    parser.add_argument("--budget", type=float, default=60)
    parser.add_argument("--request-timeout", type=float, default=15)
    parser.add_argument("--interval", type=float, default=2)
    parser.add_argument("--probe", choices=ENDPOINTS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    limits = (args.budget, args.request_timeout, args.interval)
    if any(not math.isfinite(value) or value <= 0 for value in limits):
        parser.error("timeouts and interval must be finite and positive")
    if not os.environ.get("SOLARR_API_KEY"):
        parser.error("SOLARR_API_KEY must be set in the remote environment")
    if args.probe:
        return probe(args.base_url, args.probe, args.request_timeout)
    return (
        0
        if wait_for_readiness(
            args.base_url,
            budget=args.budget,
            request_timeout=args.request_timeout,
            interval=args.interval,
        )
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
