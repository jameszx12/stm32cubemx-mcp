from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from stm32cubemx_mcp.discovery import discover_environment
from stm32cubemx_mcp.generation import keil_project_files
from stm32cubemx_mcp.models import (
    Diagnostic,
    KeilActionResult,
    KeilBuildRequest,
    KeilDownloadRequest,
)
from stm32cubemx_mcp.settings import Settings

_BUILD_SUMMARY = re.compile(r"(\d+)\s+Error\(s\),\s+(\d+)\s+Warning\(s\)")
_FLAG_BY_ACTION = {"build": "-b", "rebuild": "-r", "download": "-f"}
_SUCCESS_EXIT_CODES = {0, 1}


def _keil_executable(settings: Settings) -> str:
    for item in discover_environment(settings).keil:
        if item.available and item.invocation_prefix:
            return item.invocation_prefix[0]
    raise ValueError(
        "Keil MDK UV4 was not found. Install Keil MDK or set CUBEMX_MCP_KEIL_PATH."
    )


def _resolve_project_file(settings: Settings, raw_path: str) -> Path:
    path = settings.resolve_allowed_path(raw_path)
    if path.is_file():
        if path.suffix.lower() not in {".uvprojx", ".uvproj"}:
            raise ValueError(
                f"The project file must use the .uvprojx or .uvproj extension: {path}"
            )
        return path
    files = keil_project_files(path)
    if not files:
        raise ValueError(
            "The directory does not contain a Keil MDK-ARM project file "
            f"(.uvprojx or .uvproj): {path}"
        )
    if len(files) > 1:
        names = ", ".join(str(item) for item in files[:5])
        raise ValueError(
            "The directory contains more than one Keil MDK-ARM project file. "
            f"Specify one file. Files: {names}"
        )
    return files[0]


def _limit_output(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    removed = len(value) - limit
    head_size = limit // 4
    tail_size = limit - head_size
    return (
        f"{value[:head_size]}\n[Output truncated. Removed {removed} characters.]\n"
        f"{value[-tail_size:]}"
    )


def _build_command(
    uv4: str,
    action: str,
    project_file: Path,
    target: str | None,
    log_path: Path,
) -> list[str]:
    command = [uv4, _FLAG_BY_ACTION[action], str(project_file)]
    if target:
        command.extend(["-t", target])
    command.extend(["-j0", "-o", str(log_path)])
    return command


def _run_uv4(
    command: list[str], timeout_seconds: float
) -> tuple[int | None, bool, float, str]:
    options: dict[str, object] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
    }
    if sys.platform == "win32":
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    started = time.monotonic()
    timed_out = False
    exit_code: int | None = None
    captured = ""
    try:
        completed = subprocess.run(
            command,
            timeout=timeout_seconds,
            check=False,
            **options,
        )
        exit_code = completed.returncode
        captured = _decode(completed.stdout) + _decode(completed.stderr)
    except subprocess.TimeoutExpired:
        timed_out = True
    duration = time.monotonic() - started
    return exit_code, timed_out, duration, captured


def _decode(value: bytes | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


def _read_log(log_path: Path, fallback: str) -> str:
    if log_path.is_file():
        try:
            return log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    return fallback


def _run_action(
    action: str,
    project_path: str,
    target: str | None,
    timeout_seconds: float,
    settings: Settings,
) -> KeilActionResult:
    project_file = _resolve_project_file(settings, project_path)
    uv4 = _keil_executable(settings)

    with tempfile.TemporaryDirectory(prefix="stm32cubemx-keil-") as temp_dir:
        log_path = Path(temp_dir) / "uv4.log"
        command = _build_command(uv4, action, project_file, target, log_path)
        exit_code, timed_out, duration, captured = _run_uv4(command, timeout_seconds)
        log_text = _read_log(log_path, captured)

    output = _limit_output(log_text, settings.max_process_output_chars)
    diagnostics: list[Diagnostic] = []
    errors: int | None = None
    warnings: int | None = None

    if action != "download":
        matches = _BUILD_SUMMARY.findall(log_text)
        if matches:
            errors = int(matches[-1][0])
            warnings = int(matches[-1][1])

    succeeded = not timed_out and exit_code in _SUCCESS_EXIT_CODES
    if timed_out:
        diagnostics.append(
            Diagnostic(
                severity="error",
                code="keil.timeout",
                message=(
                    f"Keil did not finish in {timeout_seconds:g} seconds. "
                    f"Keil {action} timed out. Read the output field for the last messages."
                ),
            )
        )
    elif not succeeded:
        code = "unknown" if exit_code is None else str(exit_code)
        diagnostics.append(
            Diagnostic(
                severity="error",
                code="keil.command_failed",
                message=(
                    f"Keil {action} failed with exit code {code}. "
                    "Read the output field for the cause."
                ),
            )
        )
    elif errors:
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="keil.reported_errors",
                message=(
                    f"The Keil log reports {errors} error(s) with exit code {exit_code}. "
                    "Read the output field."
                ),
            )
        )

    return KeilActionResult(
        succeeded=succeeded,
        action=action,
        project_path=str(project_file),
        target=target,
        exit_code=exit_code,
        timed_out=timed_out,
        duration_seconds=round(duration, 3),
        errors=errors,
        warnings=warnings,
        output=output,
        diagnostics=diagnostics,
    )


def build_project(request: KeilBuildRequest, settings: Settings) -> KeilActionResult:
    """Build or rebuild one Keil MDK-ARM project with the UV4 command line."""
    action = "rebuild" if request.rebuild else "build"
    return _run_action(
        action,
        request.project_path,
        request.target,
        request.timeout_seconds,
        settings,
    )


def download_project(request: KeilDownloadRequest, settings: Settings) -> KeilActionResult:
    """Download the compiled application of one Keil MDK-ARM project to the target."""
    return _run_action(
        "download",
        request.project_path,
        request.target,
        request.timeout_seconds,
        settings,
    )
