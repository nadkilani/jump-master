"""Command-line interface for the opt-in Windows reflex test driver."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, TextIO

if __package__ in (None, ""):
    # Allow direct execution (`python scripts/reflex_windows/cli.py`) including under `python -I`.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.reflex_windows.driver import OPT_IN_ENV_VAR, ReflexDriver  # noqa: E402
from scripts.reflex_windows.models import (  # noqa: E402
    OptInRequiredError,
    PlatformUnsupportedError,
    ReflexDriverError,
)
from scripts.reflex_windows.scenarios import SCENARIOS, get_scenario  # noqa: E402
from scripts.reflex_windows.win32_backend import Win32Backend, WindowsBackend  # noqa: E402


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.reflex_windows",
        description=(
            "Opt-in stdlib Windows reflex test driver for disposable stock Windows apps "
            "(mstsc.exe /edit and odbcad32.exe). Emits JSONL events for a separate Jump Master "
            "runner and never clicks the expected target response button itself."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="List available stock Windows reflex scenarios (offline).")

    desc_p = sub.add_parser("describe", help="Show details of a single scenario (offline).")
    desc_p.add_argument("scenario", choices=sorted(SCENARIOS), help="Scenario name.")

    run_p = sub.add_parser("run", help="Run one opt-in disposable stock Windows reflex cycle.")
    run_p.add_argument("scenario", choices=sorted(SCENARIOS), help="Scenario name.")
    run_p.add_argument(
        "--opt-in-live-windows",
        action="store_true",
        help=f"Explicitly opt in to launching a disposable stock Windows app (or set {OPT_IN_ENV_VAR}=1).",
    )
    run_p.add_argument(
        "--arm-delay-s",
        type=float,
        default=0.0,
        help="Seconds to wait after instance_ready before triggering the harmless state transition (default: 0.0).",
    )
    run_p.add_argument(
        "--startup-timeout-s",
        type=float,
        default=10.0,
        help="Seconds to wait for the disposable app window and initial setup control (default: 10.0).",
    )
    run_p.add_argument(
        "--condition-timeout-s",
        type=float,
        default=5.0,
        help="Seconds to wait for the expected UI condition to arise after setup (default: 5.0).",
    )
    run_p.add_argument(
        "--response-timeout-s",
        type=float,
        default=20.0,
        help="Seconds to wait for a separate Jump Master runner to click the target button (default: 20.0).",
    )
    run_p.add_argument(
        "--poll-interval-s",
        type=float,
        default=0.05,
        help="Polling interval in seconds for owned window checks (default: 0.05).",
    )
    run_p.add_argument(
        "--ready-file",
        type=Path,
        default=None,
        help="Optional path where the condition_ready JSON payload is atomically written.",
    )
    run_p.add_argument(
        "--events-file",
        type=Path,
        default=None,
        help="Optional JSONL log path to mirror every emitted driver event.",
    )
    run_p.add_argument(
        "--setup-label",
        type=str,
        default=None,
        help="Optional localized override for the setup button label.",
    )
    run_p.add_argument(
        "--target-label",
        type=str,
        default=None,
        help="Optional localized override for the expected target button label.",
    )
    return parser


def main(
    argv: list[str] | None = None,
    *,
    backend: WindowsBackend | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    out = stdout if stdout is not None else sys.stdout
    err = stderr if stderr is not None else sys.stderr
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "list":
        payload = [get_scenario(name).metadata() for name in sorted(SCENARIOS)]
        out.write(json.dumps(payload, indent=2) + "\n")
        out.flush()
        return 0

    if args.command == "describe":
        payload = get_scenario(args.scenario).metadata()
        out.write(json.dumps(payload, indent=2) + "\n")
        out.flush()
        return 0

    # `run` subcommand
    opted_in = bool(args.opt_in_live_windows or os.environ.get(OPT_IN_ENV_VAR) == "1")
    events_handle: TextIO | None = None

    def sink(event: dict[str, Any]) -> None:
        line = json.dumps(event, sort_keys=True) + "\n"
        out.write(line)
        out.flush()
        if events_handle is not None:
            events_handle.write(line)
            events_handle.flush()

    try:
        if not opted_in:
            raise OptInRequiredError(
                f"Live Windows execution is opt-in only. Pass --opt-in-live-windows or set {OPT_IN_ENV_VAR}=1."
            )
        scenario = get_scenario(
            args.scenario,
            setup_button_label=args.setup_label,
            expected_target_label=args.target_label,
        )
        live_backend = backend if backend is not None else Win32Backend()
        if args.events_file is not None:
            args.events_file.parent.mkdir(parents=True, exist_ok=True)
            events_handle = args.events_file.open("a", encoding="utf-8")

        driver = ReflexDriver(live_backend, opt_in=True, event_sink=sink)
        result = driver.run(
            scenario,
            arm_delay_s=args.arm_delay_s,
            startup_timeout_s=args.startup_timeout_s,
            condition_timeout_s=args.condition_timeout_s,
            response_timeout_s=args.response_timeout_s,
            poll_interval_s=args.poll_interval_s,
            ready_file=args.ready_file,
        )
        sink({"event": "run_result", **result.to_dict()})
        return 0 if result.ok else 1
    except (OptInRequiredError, PlatformUnsupportedError) as exc:
        err.write(f"ERROR ({type(exc).__name__}): {exc}\n")
        err.flush()
        return 2
    except ReflexDriverError as exc:
        err.write(f"ERROR ({type(exc).__name__}): {exc}\n")
        err.flush()
        return 1
    finally:
        if events_handle is not None:
            events_handle.close()


if __name__ == "__main__":
    raise SystemExit(main())
