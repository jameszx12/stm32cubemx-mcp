from __future__ import annotations

import contextlib
import io
import re
import threading
import time
from pathlib import Path
from typing import Any

from stm32cubemx_mcp.generation import keil_project_files
from stm32cubemx_mcp.models import (
    DebugBreakpoint,
    DebugBreakpointRequest,
    DebugConnectRequest,
    DebugControlRequest,
    DebugDisconnectResult,
    DebugReadMemoryRequest,
    DebugRegistersRequest,
    DebugResult,
    DebugSessionState,
    DebugWriteMemoryRequest,
    Diagnostic,
)
from stm32cubemx_mcp.settings import Settings

_LOCK = threading.RLock()
_ACTIVE: _DebugSession | None = None

_DEVICE = re.compile(r"<Device>\s*([^<]+?)\s*</Device>")
_OUTPUT_NAME = re.compile(r"<OutputName>\s*([^<]+?)\s*</OutputName>")
_OUTPUT_DIR = re.compile(r"<OutputDirectory>\s*([^<]+?)\s*</OutputDirectory>")

_DEFAULT_CORE_REGISTERS = (
    "r0",
    "r1",
    "r2",
    "r3",
    "r4",
    "r5",
    "r6",
    "r7",
    "r8",
    "r9",
    "r10",
    "r11",
    "r12",
    "sp",
    "lr",
    "pc",
    "xpsr",
)
_KNOWN_STATES = {"running", "halted", "sleeping", "lockup"}
_WAIT_POLL_SECONDS = 0.05


class _DebugSession:
    def __init__(
        self,
        session: Any,
        target: Any,
        *,
        probe: str | None,
        unique_id: str | None,
        target_name: str | None,
        elf_path: Path | None,
        symbols: dict[str, int],
    ) -> None:
        self.session = session
        self.target = target
        self.probe = probe
        self.unique_id = unique_id
        self.target_name = target_name
        self.elf_path = elf_path
        self.symbols = symbols
        self.breakpoints: dict[int, DebugBreakpoint] = {}


def _load_pyocd() -> tuple[Any, Any, Any]:
    try:
        from pyocd.core.helpers import ConnectHelper
        from pyocd.core.target import Target
        from pyocd.target import TARGET
    except ImportError as exc:
        raise ValueError(
            "pyOCD is not installed in the MCP environment. "
            "Install the debug extra (uv pip install pyocd) and restart the MCP server."
        ) from exc
    return ConnectHelper, Target, TARGET


def _empty_state() -> DebugSessionState:
    return DebugSessionState(connected=False)


def _session_state(session: _DebugSession) -> DebugSessionState:
    state_name = _state_of(session.target)
    pc: int | None = None
    if state_name == "halted":
        with contextlib.suppress(Exception):
            pc = int(session.target.read_core_register("pc"))
    breakpoints = [session.breakpoints[address] for address in sorted(session.breakpoints)]
    return DebugSessionState(
        connected=True,
        probe=session.probe,
        unique_id=session.unique_id,
        target=session.target_name,
        state=state_name,
        pc=pc,
        elf_path=str(session.elf_path) if session.elf_path else None,
        symbols_loaded=len(session.symbols),
        breakpoints=breakpoints,
    )


def _state_of(target: Any) -> str:
    try:
        state = target.get_state()
    except Exception:
        return "unknown"
    name = str(getattr(state, "name", state)).lower()
    return name if name in _KNOWN_STATES else "unknown"


def _require_session() -> _DebugSession:
    if _ACTIVE is None:
        raise ValueError("No debug session is active. Call cubemx_debug_connect first.")
    return _ACTIVE


def _close_active_locked() -> None:
    global _ACTIVE
    if _ACTIVE is not None:
        with contextlib.suppress(Exception):
            _ACTIVE.session.close()
        _ACTIVE = None


def _first_match(pattern: re.Pattern[str], text: str) -> str | None:
    match = pattern.search(text)
    return match.group(1).strip() if match else None


def _find_elf(
    project_file: Path, output_directory: str | None, output_name: str | None
) -> Path | None:
    candidates: list[Path] = []
    project_root = project_file.parent
    if output_directory and output_name:
        base = project_root / output_directory.replace("\\", "/")
        for suffix in (".axf", ".elf"):
            candidate = base / f"{output_name}{suffix}"
            if candidate.is_file():
                return candidate
    for suffix in ("*.axf", "*.elf"):
        candidates.extend(path for path in project_root.rglob(suffix) if path.is_file())
    if not candidates:
        return None
    matching = [path for path in candidates if path.stem == project_file.stem]
    pool = matching or candidates
    return max(pool, key=lambda path: path.stat().st_mtime)


def _resolve_project(
    settings: Settings,
    project_path: str,
) -> tuple[Path, Path | None, str | None]:
    path = settings.resolve_allowed_path(project_path)
    if path.is_file():
        suffix = path.suffix.lower()
        if suffix in {".axf", ".elf"}:
            project = _find_project_for_elf(path, settings)
            device = None
            if project is not None:
                text = project.read_text(encoding="utf-8", errors="replace")
                device = _first_match(_DEVICE, text)
            return project, path, device
        if suffix not in {".uvprojx", ".uvproj"}:
            raise ValueError(
                "The project path must point to a Keil MDK-ARM project file, "
                f"an .axf or .elf file, or a directory. Received: {path}"
            )
        project_file = path
    elif path.is_dir():
        projects = keil_project_files(path)
        if not projects:
            raise ValueError(
                "The directory does not contain a Keil MDK-ARM project file "
                f"(.uvprojx or .uvproj): {path}"
            )
        if len(projects) > 1:
            names = ", ".join(str(item) for item in projects[:5])
            raise ValueError(
                "The directory contains more than one Keil MDK-ARM project file. "
                f"Specify one file. Files: {names}"
            )
        project_file = projects[0]
    else:
        raise ValueError(f"The project path does not exist: {path}")

    text = project_file.read_text(encoding="utf-8", errors="replace")
    device = _first_match(_DEVICE, text)
    output_directory = _first_match(_OUTPUT_DIR, text)
    output_name = _first_match(_OUTPUT_NAME, text)
    elf_path = _find_elf(project_file, output_directory, output_name)
    return project_file, elf_path, device


def _find_project_for_elf(elf_path: Path, settings: Settings) -> Path | None:
    del settings
    for parent in elf_path.parents:
        projects = keil_project_files(parent)
        if project := next((item for item in projects if item.stem == elf_path.stem), None):
            return project
        if projects:
            return projects[0]
        if (parent / ".git").exists() or parent == parent.parent:
            return None
    return None


def _load_symbols(elf_path: Path) -> dict[str, int]:
    from elftools.elf.elffile import ELFFile

    symbols: dict[str, int] = {}
    with elf_path.open("rb") as stream:
        elf = ELFFile(stream)
        symtab = elf.get_section_by_name(".symtab")
        if symtab is None:
            return symbols
        for symbol in symtab.iter_symbols():
            name = symbol.name
            if not name:
                continue
            info = symbol["st_info"]
            address = symbol["st_value"]
            if not address:
                continue
            if info["type"] == "STT_FUNC":
                symbols.setdefault(name, address & ~1)
            elif info["type"] == "STT_OBJECT":
                symbols.setdefault(name, address)
    return symbols


def _resolve_address(session: _DebugSession, expression: str) -> int:
    text = expression.strip()
    if re.fullmatch(r"0[xX][0-9a-fA-F]+", text):
        return int(text, 16)
    if re.fullmatch(r"[0-9]+", text):
        return int(text, 10)
    if text in session.symbols:
        return session.symbols[text]
    location = str(session.elf_path) if session.elf_path else "the project ELF file"
    raise ValueError(f"Symbol was not found in {location}: {text}")


def _require_halted(session: _DebugSession, action: str) -> None:
    if _state_of(session.target) == "halted":
        return
    raise ValueError(
        f"The target is not halted. Halt the target before you {action}."
    )


def _parse_hex_bytes(data: str) -> bytes:
    text = data.replace("0x", "").replace("0X", "")
    text = re.sub(r"[\s,_]", "", text)
    if not text or len(text) % 2 != 0 or not re.fullmatch(r"[0-9a-fA-F]+", text):
        raise ValueError(
            "The data value must contain an even number of hexadecimal digits, "
            f"such as '01 02 0A'. Received: {data}"
        )
    return bytes.fromhex(text)


def _choose_target(
    requested: str | None,
    device: str | None,
    target_table: Any,
) -> tuple[str | None, list[Diagnostic]]:
    diagnostics: list[Diagnostic] = []
    if requested:
        key = requested.strip().lower().replace("-", "_")
        if key not in target_table:
            raise ValueError(
                f"pyOCD target type was not found: {requested}. "
                "Run 'pyocd list --targets' to see available target types."
            )
        return key, diagnostics
    if device:
        key = device.strip().lower().replace("-", "_")
        if key in target_table:
            return key, diagnostics
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="debug.generic_target",
                message=(
                    f"Device {device} is not in the pyOCD target list. "
                    "The session uses the generic cortex_m target. "
                    "Pass the target field to select a specific target type."
                ),
            )
        )
        return None, diagnostics
    diagnostics.append(
        Diagnostic(
            severity="info",
            code="debug.generic_target",
            message="No target type was given. The session uses the generic cortex_m target.",
        )
    )
    return None, diagnostics


def connect_debug(request: DebugConnectRequest, settings: Settings) -> DebugResult:
    """Open one pyOCD debug session with an optional Keil project and symbol file."""
    global _ACTIVE
    ConnectHelper, Target, TARGET = _load_pyocd()
    del Target
    project_file: Path | None = None
    elf_file: Path | None = None
    device: str | None = None
    diagnostics: list[Diagnostic] = []

    if request.project_path:
        project_file, elf_file, device = _resolve_project(settings, request.project_path)
    if request.elf_path:
        elf_file = settings.resolve_allowed_path(request.elf_path)
        if elf_file.suffix.lower() not in {".axf", ".elf"}:
            raise ValueError(f"The symbol file must use the .axf or .elf extension: {elf_file}")

    target_name, target_diagnostics = _choose_target(request.target, device, TARGET)
    diagnostics.extend(target_diagnostics)

    symbols: dict[str, int] = {}
    if elf_file is not None and elf_file.is_file():
        try:
            symbols = _load_symbols(elf_file)
        except Exception as exc:
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    code="debug.symbols_unavailable",
                    message=f"Could not load symbols from {elf_file}: {exc}",
                )
            )
    elif project_file is not None:
        diagnostics.append(
            Diagnostic(
                severity="warning",
                code="debug.no_symbols",
                message=(
                    "No .axf or .elf output file was found near the project. "
                    "Symbol names are not available. Build the project first."
                ),
            )
        )

    options: dict[str, Any] = {
        "frequency": request.frequency_hz,
        "connect_mode": request.connect_mode,
    }
    if target_name:
        options["target_override"] = target_name

    with _LOCK:
        _close_active_locked()
        # pyOCD prints probe messages to stdout. Keep the stdio transport clean.
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            session = ConnectHelper.session_with_chosen_probe(
                blocking=False,
                return_first=True,
                options=options,
            )
            if session is None:
                raise ValueError(
                    "No debug probe was found. Connect an ST-Link or another supported probe "
                    "and try again."
                )
            try:
                session.open()
            except Exception as exc:
                with contextlib.suppress(Exception):
                    session.close()
                raise ValueError(f"pyOCD could not connect to the target: {exc}") from exc

        target = session.target
        probe = getattr(session, "probe", None)
        effective_target = None
        with contextlib.suppress(Exception):
            effective_target = session.options.get("target_override")
        active = _DebugSession(
            session,
            target,
            probe=getattr(probe, "description", None),
            unique_id=getattr(probe, "unique_id", None),
            target_name=effective_target,
            elf_path=elf_file,
            symbols=symbols,
        )
        _ACTIVE = active
        return DebugResult(
            message="Debug session connected.",
            session=_session_state(active),
            diagnostics=diagnostics,
        )


def disconnect_debug() -> DebugDisconnectResult:
    """Close the active pyOCD debug session."""
    with _LOCK:
        if _ACTIVE is None:
            return DebugDisconnectResult(
                succeeded=True,
                message="No debug session is active.",
                session=_empty_state(),
            )
        _close_active_locked()
        return DebugDisconnectResult(
            succeeded=True,
            message="Debug session disconnected.",
            session=_empty_state(),
        )


def control_target(request: DebugControlRequest) -> DebugResult:
    """Halt, resume, step, or reset the target, or wait for a halt."""
    with _LOCK:
        session = _require_session()
        target = session.target
        action = request.action

        if action == "halt":
            target.halt()
        elif action == "resume":
            target.resume()
        elif action == "step":
            _require_halted(session, "step")
            target.step()
        elif action == "reset_halt":
            target.reset_and_halt()
        elif action == "reset_run":
            target.reset()
        elif action == "wait_halt":
            deadline = time.monotonic() + request.timeout_seconds
            while _state_of(target) != "halted" and time.monotonic() < deadline:
                time.sleep(_WAIT_POLL_SECONDS)
            if _state_of(target) != "halted":
                diagnostics = [
                    Diagnostic(
                        severity="error",
                        code="debug.wait_timeout",
                        message=(
                            f"The target did not halt in {request.timeout_seconds:g} seconds. "
                            "The target is still running. Check the program flow or the timeout."
                        ),
                    )
                ]
                return DebugResult(
                    succeeded=False,
                    message="The target did not halt before the timeout.",
                    session=_session_state(session),
                    diagnostics=diagnostics,
                )

        return DebugResult(message=f"Action completed: {action}.", session=_session_state(session))


def read_registers(request: DebugRegistersRequest) -> DebugResult:
    """Read Cortex-M core registers from the halted target."""
    names = list(request.names) if request.names else list(_DEFAULT_CORE_REGISTERS)
    with _LOCK:
        session = _require_session()
        _require_halted(session, "read registers")
        raw = session.target.read_core_registers_raw(names)
        registers = {name: int(value) for name, value in zip(names, raw, strict=False)}
        return DebugResult(
            message=f"Read {len(registers)} core register(s).",
            session=_session_state(session),
            registers=registers,
        )


def read_memory(request: DebugReadMemoryRequest) -> DebugResult:
    """Read bytes from target memory at an address or symbol."""
    with _LOCK:
        session = _require_session()
        _require_halted(session, "read memory")
        address = _resolve_address(session, request.address)
        data = bytes(session.target.read_memory_block8(address, request.length))
        values: list[int] = []
        if request.width == 8:
            values = list(data)
        else:
            size = request.width // 8
            for index in range(0, len(data) - (len(data) % size), size):
                values.append(int.from_bytes(data[index : index + size], "little"))
        return DebugResult(
            message=f"Read {len(data)} byte(s) at 0x{address:08X}.",
            session=_session_state(session),
            memory_address=address,
            memory=data.hex().upper(),
            values=values,
        )


def write_memory(request: DebugWriteMemoryRequest) -> DebugResult:
    """Write hexadecimal bytes to target memory at an address or symbol."""
    data = _parse_hex_bytes(request.data)
    if len(data) > 4096:
        raise ValueError("The write length must be 4096 bytes or less.")
    with _LOCK:
        session = _require_session()
        _require_halted(session, "write memory")
        address = _resolve_address(session, request.address)
        session.target.write_memory_block8(address, list(data))
        return DebugResult(
            message=f"Wrote {len(data)} byte(s) at 0x{address:08X}.",
            session=_session_state(session),
            memory_address=address,
            memory=data.hex().upper(),
        )


def set_breakpoint(request: DebugBreakpointRequest) -> DebugResult:
    """Set one breakpoint at a symbol name or address."""
    _, Target, _ = _load_pyocd()
    kinds = {
        "auto": Target.BreakpointType.AUTO,
        "hardware": Target.BreakpointType.HW,
        "software": Target.BreakpointType.SW,
    }
    with _LOCK:
        session = _require_session()
        address = _resolve_address(session, request.location) & ~1
        if address not in session.breakpoints:
            installed = session.target.set_breakpoint(address, kinds[request.type])
            if installed is False:
                raise ValueError(
                    f"pyOCD could not set a breakpoint at 0x{address:08X}. "
                    "All hardware breakpoints may be in use."
                )
            symbol = request.location.strip()
            if re.fullmatch(r"0[xX][0-9a-fA-F]+|[0-9]+", symbol):
                symbol = None
            session.breakpoints[address] = DebugBreakpoint(
                location=request.location.strip(),
                address=address,
                symbol=symbol,
            )
        return DebugResult(
            message=f"Breakpoint set at 0x{address:08X}.",
            session=_session_state(session),
        )


def clear_breakpoint(request: DebugBreakpointRequest) -> DebugResult:
    """Clear one breakpoint at a symbol name or address."""
    with _LOCK:
        session = _require_session()
        address = _resolve_address(session, request.location) & ~1
        if address not in session.breakpoints:
            raise ValueError(f"No breakpoint is set at 0x{address:08X}.")
        session.target.remove_breakpoint(address)
        del session.breakpoints[address]
        return DebugResult(
            message=f"Breakpoint cleared at 0x{address:08X}.",
            session=_session_state(session),
        )
