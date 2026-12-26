from __future__ import annotations

import contextlib
import contextvars
import hashlib
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping
from contextvars import Token
from pathlib import Path
from threading import Event

from stm32cubemx_mcp.discovery import discover_environment
from stm32cubemx_mcp.ioc import IocDocument, load_ioc_document
from stm32cubemx_mcp.models import (
    CubeMXProcessResult,
    Diagnostic,
    ExecutableInfo,
    IocValidationResult,
)
from stm32cubemx_mcp.settings import Settings

_PIN_INDEX_KEY = re.compile(r"^Mcu\.Pin\d+$")
_IP_INDEX_KEY = re.compile(r"^Mcu\.IP\d+$")
_CANCEL_EVENT: contextvars.ContextVar[Event | None] = contextvars.ContextVar(
    "stm32cubemx_cancel_event", default=None
)
_AUTO_CONFIRM_DIALOG_MARKERS = (("when rtos is used", "do you still want to generate code"),)
_AUTO_CONFIRM_DIALOG_TITLES = ("warning: code generation",)
_DIALOG_POLL_INTERVAL_SECONDS = 0.2
_DIALOG_RETRY_SECONDS = 0.8
_WM_KEYDOWN = 0x0100
_WM_KEYUP = 0x0101
_VK_RETURN = 0x0D
_RETURN_SCAN_CODE = 0x1C

ScriptRunner = Callable[[list[str], Settings, Path], CubeMXProcessResult]
_SUCCESS_OUTPUT_TAIL_CHARS = 1200


def set_cancel_event(event: Event) -> Token:
    """Set the cancellation event for the current execution context."""
    return _CANCEL_EVENT.set(event)


def reset_cancel_event(token: Token) -> None:
    """Restore the previous cancellation event."""
    _CANCEL_EVENT.reset(token)


def should_auto_confirm_dialog(texts: list[str]) -> bool:
    """Return true when dialog text matches a known safe confirmation prompt."""
    combined = " ".join(texts).lower()
    return any(
        all(marker in combined for marker in markers) for markers in _AUTO_CONFIRM_DIALOG_MARKERS
    )


def should_auto_confirm_dialog_title(title: str) -> bool:
    """Return true when a Java dialog title matches a known safe confirmation prompt."""
    normalized = " ".join(title.split()).lower()
    return any(marker in normalized for marker in _AUTO_CONFIRM_DIALOG_TITLES)


class _WindowsDialogConfirmer:
    """Confirm known STM32CubeMX dialogs owned by one child process."""

    _BM_CLICK = 0x00F5

    def __init__(self, process_id: int, enabled: bool) -> None:
        self.process_id = process_id
        self.enabled = enabled and sys.platform == "win32"
        self._handled_windows: set[int] = set()
        self._last_action: dict[int, float] = {}

    def poll(self) -> list[str]:
        if not self.enabled:
            return []
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        ]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.PostMessageW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]

        windows: list[int] = []

        def collect_windows(hwnd: int, _lparam: int) -> bool:
            process_id = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
            if process_id.value == self.process_id and user32.IsWindowVisible(hwnd):
                windows.append(int(hwnd))
            return True

        user32.EnumWindows(enum_proc_type(collect_windows), 0)
        handled: list[str] = []
        for hwnd in windows:
            title_buffer = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title_buffer, 512)
            title = title_buffer.value.strip()
            class_buffer = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(hwnd, class_buffer, 128)
            window_class = class_buffer.value.lower()
            if window_class in {"sunawtdialog", "sunawtframe"}:
                if not should_auto_confirm_dialog_title(title):
                    continue
                now = time.monotonic()
                if now - self._last_action.get(hwnd, 0.0) < _DIALOG_RETRY_SECONDS:
                    continue
                self._last_action[hwnd] = now
                user32.ShowWindow(hwnd, 5)
                user32.SetForegroundWindow(hwnd)
                key_down = 1 | (_RETURN_SCAN_CODE << 16)
                key_up = 1 | (_RETURN_SCAN_CODE << 16) | (1 << 30) | (1 << 31)
                user32.PostMessageW(hwnd, _WM_KEYDOWN, _VK_RETURN, key_down)
                user32.PostMessageW(hwnd, _WM_KEYUP, _VK_RETURN, key_up)
                if hwnd not in self._handled_windows:
                    self._handled_windows.add(hwnd)
                    handled.append(title)
                continue
            if hwnd in self._handled_windows:
                continue
            texts: list[str] = []
            buttons: list[tuple[int, str]] = []

            def collect_child(
                child: int, _lparam: int, button_list=buttons, text_list=texts
            ) -> bool:
                buffer = ctypes.create_unicode_buffer(1024)
                user32.GetWindowTextW(child, buffer, 1024)
                text = buffer.value.strip()
                if not text:
                    return True
                child_class = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(child, child_class, 64)
                if child_class.value.lower() == "button":
                    button_list.append((int(child), text))
                else:
                    text_list.append(text)
                return True

            user32.EnumChildWindows(hwnd, enum_proc_type(collect_child), 0)
            if not should_auto_confirm_dialog(texts):
                continue
            yes_button = next(
                (
                    child
                    for child, text in buttons
                    if text.replace("&", "").strip().lower() in {"yes", "确定", "是"}
                ),
                None,
            )
            if yes_button is None:
                continue
            user32.PostMessageW(yes_button, self._BM_CLICK, 0, 0)
            self._handled_windows.add(hwnd)
            summary = " ".join(texts) or title
            if len(summary) > 240:
                summary = summary[:237] + "..."
            handled.append(summary)
        return handled


def _terminate_process_tree(process: subprocess.Popen[str]) -> None:
    if process.poll() is None:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                process.kill()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=5)


def _script_path(path: Path) -> str:
    value = str(path)
    if '"' in value or "\n" in value or "\r" in value:
        raise ValueError(f"CubeMX script path has invalid characters: {path}")
    return f'"{value}"'


def build_validation_script(input_path: Path, output_path: Path) -> list[str]:
    """Build the CubeMX commands for an IOC load and save test."""
    return [
        f"config load {_script_path(input_path)}",
        f"project path {_script_path(output_path.parent)}",
        f"config saveas {_script_path(output_path)}",
        "exit",
    ]


def build_cubemx_command(executable: ExecutableInfo, script_path: Path) -> list[str]:
    """Build a quiet CubeMX command without a command shell."""
    if not executable.available or not executable.invocation_prefix:
        raise FileNotFoundError("STM32CubeMX is not available")
    return [*executable.invocation_prefix, "-q", str(script_path)]


def _limit_output(text: str | None, limit: int) -> str:
    value = text or ""
    if len(value) <= limit:
        return value
    removed = len(value) - limit
    head_size = limit // 4
    tail_size = limit - head_size
    return (
        f"{value[:head_size]}\n[Output truncated. Removed {removed} characters.]\n"
        f"{value[-tail_size:]}"
    )


def compact_process_result(process: CubeMXProcessResult) -> CubeMXProcessResult:
    """Keep a short output tail after a successful CubeMX process."""
    if not process.succeeded:
        return process

    def tail(value: str) -> str:
        if len(value) <= _SUCCESS_OUTPUT_TAIL_CHARS:
            return value
        removed = len(value) - _SUCCESS_OUTPUT_TAIL_CHARS
        return (
            f"[Earlier successful output removed: {removed} characters.]\n"
            f"{value[-_SUCCESS_OUTPUT_TAIL_CHARS:]}"
        )

    return process.model_copy(
        update={"stdout": tail(process.stdout), "stderr": tail(process.stderr)}
    )


def successful_process_diagnostics(process: CubeMXProcessResult) -> list[Diagnostic]:
    """Convert process output and handled dialogs to structured diagnostics."""
    diagnostics: list[Diagnostic] = []
    for dialog in process.handled_dialogs:
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="cubemx.dialog_auto_confirmed",
                message=(
                    "STM32CubeMX requested confirmation. "
                    f"The server confirmed the dialog and continued: {dialog}"
                ),
            )
        )
    if process.cancelled:
        diagnostics.append(
            Diagnostic(
                severity="error",
                code="cubemx.cancelled",
                message=("STM32CubeMX operation was cancelled. The server terminated the process."),
            )
        )
    if process.timed_out:
        diagnostics.append(
            Diagnostic(
                severity="error",
                code="cubemx.timed_out",
                message=(
                    "STM32CubeMX did not finish before the timeout. "
                    "Increase CUBEMX_MCP_CUBEMX_TIMEOUT_SECONDS when needed. "
                    "A modal dialog or a large project can also cause a timeout."
                ),
            )
        )
    if not process.succeeded or not process.stderr.strip():
        return diagnostics
    normalized = process.stderr.lower()
    if "java.util.prefs" in normalized or "preferences warning" in normalized:
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="cubemx.java_preferences_warning",
                message="Java reported a nonfatal preferences warning.",
            )
        )
        return diagnostics
    output = process.stderr.strip()
    if len(output) > 500:
        output = "[Earlier output removed.] " + output[-500:]
    diagnostics.append(
        Diagnostic(
            severity="warning",
            code="cubemx.nonfatal_stderr",
            message=f"STM32CubeMX reported nonfatal process output: {output}",
        )
    )
    return diagnostics


def run_cubemx_script(
    commands: list[str],
    settings: Settings,
    work_directory: Path,
) -> CubeMXProcessResult:
    """Run typed CubeMX script commands in quiet mode."""
    if not commands or commands[-1].strip().lower() != "exit":
        raise ValueError("A CubeMX script must end with the exit command")
    if any("\n" in command or "\r" in command for command in commands):
        raise ValueError("A CubeMX script command cannot contain a line break")

    report = discover_environment(settings)
    if not report.cubemx:
        raise FileNotFoundError("STM32CubeMX was not found")
    executable = report.cubemx[0]
    script_path = work_directory / "commands.mxscript"
    script_path.write_text("\n".join(commands) + "\n", encoding="utf-8")
    command = build_cubemx_command(executable, script_path)
    start = time.monotonic()
    popen_kwargs: dict[str, object] = {
        "cwd": work_directory,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "shell": False,
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        popen_kwargs["start_new_session"] = True

    process = subprocess.Popen(command, **popen_kwargs)
    confirmer = _WindowsDialogConfirmer(process.pid, settings.auto_confirm_dialogs)
    handled_dialogs: list[str] = []
    timed_out = False
    cancelled = False
    stdout = ""
    stderr = ""
    deadline = start + settings.cubemx_timeout_seconds
    try:
        while True:
            handled_dialogs.extend(confirmer.poll())
            cancel_event = _CANCEL_EVENT.get()
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                _terminate_process_tree(process)
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                _terminate_process_tree(process)
                break
            try:
                stdout, stderr = process.communicate(
                    timeout=min(_DIALOG_POLL_INTERVAL_SECONDS, remaining)
                )
                break
            except subprocess.TimeoutExpired:
                continue
        if timed_out or cancelled:
            try:
                extra_stdout, extra_stderr = process.communicate(timeout=5)
            except (subprocess.TimeoutExpired, ValueError, OSError):
                if process.poll() is None:
                    process.kill()
                try:
                    extra_stdout, extra_stderr = process.communicate(timeout=5)
                except (subprocess.TimeoutExpired, ValueError, OSError):
                    extra_stdout, extra_stderr = "", ""
            stdout = (stdout or "") + (extra_stdout or "")
            stderr = (stderr or "") + (extra_stderr or "")
    finally:
        script_path.unlink(missing_ok=True)
        if process.poll() is None:
            _terminate_process_tree(process)

    return CubeMXProcessResult(
        succeeded=not timed_out and not cancelled and process.returncode == 0,
        exit_code=process.returncode,
        timed_out=timed_out,
        cancelled=cancelled,
        duration_seconds=time.monotonic() - start,
        stdout=_limit_output(stdout, settings.max_process_output_chars),
        stderr=_limit_output(stderr, settings.max_process_output_chars),
        handled_dialogs=handled_dialogs,
    )


def _default_required_entries(document: IocDocument) -> dict[str, str]:
    # CubeMX can set the project name and filename from the save-as target.
    # Generation validates the requested identity in the generated IOC file.
    required: dict[str, str] = {}
    for key, value in document.entries.items():
        is_required = (
            key
            in {
                "Mcu.CPN",
                "Mcu.Name",
                "ProjectManager.TargetToolchain",
                "ProjectManager.ToolChain",
                "ProjectManager.UnderRoot",
            }
            or _PIN_INDEX_KEY.fullmatch(key)
            or _IP_INDEX_KEY.fullmatch(key)
            or key.endswith((".Signal", ".GPIO_Label", ".Locked"))
        )
        if is_required:
            required[key] = value
    return required


def _compare_required_entries(
    required: Mapping[str, str], roundtrip: IocDocument
) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    roundtrip_pins = {
        value for key, value in roundtrip.entries.items() if _PIN_INDEX_KEY.fullmatch(key)
    }
    roundtrip_peripherals = {
        value for key, value in roundtrip.entries.items() if _IP_INDEX_KEY.fullmatch(key)
    }

    for key, expected in required.items():
        if _PIN_INDEX_KEY.fullmatch(key):
            actual_matches = expected in roundtrip_pins
        elif _IP_INDEX_KEY.fullmatch(key):
            actual_matches = expected in roundtrip_peripherals
        elif key in {"Mcu.PinsNb", "Mcu.IPNb"}:
            continue
        else:
            actual_matches = roundtrip.entries.get(key) == expected
        if not actual_matches:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="ioc.roundtrip_mismatch",
                    message=f"CubeMX did not preserve the required IOC setting: {key}",
                )
            )
    return diagnostics


def validate_ioc_content(
    source_path: Path,
    content: bytes,
    settings: Settings,
    *,
    required_entries: Mapping[str, str] | None = None,
    script_runner: ScriptRunner = run_cubemx_script,
) -> IocValidationResult:
    """Validate IOC content with a CubeMX load and save test."""
    source_sha256 = hashlib.sha256(content).hexdigest()
    source_document = IocDocument.parse(content.decode("utf-8-sig"))
    requirements = dict(required_entries or _default_required_entries(source_document))
    diagnostics = list(source_document.diagnostics)

    with tempfile.TemporaryDirectory(prefix=f"{source_path.stem}-cubemx-") as temporary_name:
        stage = Path(temporary_name)
        staged_input = stage / source_path.name
        roundtrip_path = stage / "roundtrip.ioc"
        staged_input.write_bytes(content)
        commands = build_validation_script(staged_input, roundtrip_path)
        process = script_runner(commands, settings, stage)
        process_diagnostics = successful_process_diagnostics(process)
        compact_process = compact_process_result(process)
        diagnostics.extend(process_diagnostics)

        if not process.succeeded:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="cubemx.process_failed",
                    message="STM32CubeMX did not complete the IOC validation script.",
                )
            )
            return IocValidationResult(
                path=str(source_path),
                valid=False,
                source_sha256=source_sha256,
                cubemx=compact_process,
                diagnostics=diagnostics,
            )
        ok_responses = len(re.findall(r"(?m)^\s*OK\s*$", process.stdout))
        if ok_responses < 2:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="cubemx.script_response_missing",
                    message="STM32CubeMX did not confirm both validation commands.",
                )
            )
            return IocValidationResult(
                path=str(source_path),
                valid=False,
                source_sha256=source_sha256,
                cubemx=compact_process,
                diagnostics=diagnostics,
            )
        if not roundtrip_path.is_file():
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    code="cubemx.roundtrip_missing",
                    message="STM32CubeMX did not create the round-trip IOC file.",
                )
            )
            return IocValidationResult(
                path=str(source_path),
                valid=False,
                source_sha256=source_sha256,
                cubemx=compact_process,
                diagnostics=diagnostics,
            )

        roundtrip_content = roundtrip_path.read_bytes()
        roundtrip = IocDocument.parse(roundtrip_content.decode("utf-8-sig"))
        diagnostics.extend(roundtrip.diagnostics)
        diagnostics.extend(_compare_required_entries(requirements, roundtrip))
        valid = not any(item.severity == "error" for item in diagnostics)
        return IocValidationResult(
            path=str(source_path),
            valid=valid,
            source_sha256=source_sha256,
            roundtrip_sha256=hashlib.sha256(roundtrip_content).hexdigest(),
            cubemx=compact_process,
            diagnostics=diagnostics,
        )


def validate_ioc_file(raw_path: str | Path, settings: Settings) -> IocValidationResult:
    """Validate an allowed IOC file without a source-file change."""
    path, content, _ = load_ioc_document(raw_path, settings)
    return validate_ioc_content(path, content, settings)
