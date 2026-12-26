from __future__ import annotations

from enum import Enum
from pathlib import Path

import pytest

from stm32cubemx_mcp import debug
from stm32cubemx_mcp.models import (
    DebugBreakpointRequest,
    DebugConnectRequest,
    DebugControlRequest,
    DebugReadMemoryRequest,
    DebugRegistersRequest,
    DebugWriteMemoryRequest,
)
from stm32cubemx_mcp.settings import Settings


class _State(Enum):
    RUNNING = 1
    HALTED = 2
    SLEEPING = 4
    LOCKUP = 5


class _BreakpointType(Enum):
    HW = 1
    SW = 2
    AUTO = 3


class _FakeTarget:
    BreakpointType = _BreakpointType

    def __init__(self) -> None:
        self.state = _State.HALTED
        self.core: dict[str, int] = {"pc": 0x08000100, "sp": 0x20001000, "lr": 0x08000201}
        self.mem_base = 0x20000000
        self.mem = bytearray(64)
        self.mem[4:8] = bytes([1, 2, 3, 4])
        self.breakpoints: dict[int, object] = {}
        self.breakpoint_limit = True
        self.resume_calls = 0
        self.halt_after_gets = 0

    def get_state(self) -> _State:
        if self.halt_after_gets:
            self.halt_after_gets -= 1
            if self.halt_after_gets == 0:
                self.state = _State.HALTED
        return self.state

    def read_core_register(self, name: str) -> int:
        return self.core.get(name, 0)

    def read_core_registers_raw(self, names: list[str]) -> list[int]:
        return [self.core.get(name, 0) for name in names]

    def halt(self) -> None:
        self.state = _State.HALTED

    def resume(self) -> None:
        self.resume_calls += 1
        self.state = _State.RUNNING

    def reset(self) -> None:
        self.state = _State.RUNNING

    def reset_and_halt(self) -> None:
        self.state = _State.HALTED
        self.core["pc"] = 0x08000100

    def step(self) -> None:
        self.core["pc"] += 2

    def read_memory_block8(self, address: int, size: int) -> list[int]:
        offset = address - self.mem_base
        if offset < 0 or offset + size > len(self.mem):
            raise ValueError("out of range")
        return list(self.mem[offset : offset + size])

    def write_memory_block8(self, address: int, data: list[int]) -> None:
        offset = address - self.mem_base
        self.mem[offset : offset + len(data)] = bytes(data)

    def set_breakpoint(self, address: int, kind: object) -> bool:
        if not self.breakpoint_limit:
            return False
        self.breakpoints[address] = kind
        return True

    def remove_breakpoint(self, address: int) -> None:
        self.breakpoints.pop(address, None)


class _FakeProbe:
    description = "Fake ST-Link"
    unique_id = "1234"


class _FakeSession:
    def __init__(self) -> None:
        self.target = _FakeTarget()
        self.probe = _FakeProbe()
        self.options: dict[str, object] = {}
        self.closed = False

    def open(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class _FakeConnectHelper:
    def __init__(self, session: _FakeSession | None) -> None:
        self.session = session
        self.recorded_options: dict[str, object] = {}

    def session_with_chosen_probe(self, **kwargs: object) -> _FakeSession | None:
        self.recorded_options = dict(kwargs.get("options", {}))  # type: ignore[arg-type]
        if self.session is not None:
            self.session.options = dict(self.recorded_options)
        return self.session


_FAKE_TARGETS = {"stm32f103rc": object(), "cortex_m": object()}


def _install_fake_pyocd(
    monkeypatch: pytest.MonkeyPatch, session: _FakeSession | None
) -> _FakeConnectHelper:
    helper = _FakeConnectHelper(session)
    monkeypatch.setattr(debug, "_load_pyocd", lambda: (helper, _FakeTarget, _FAKE_TARGETS))
    return helper


def _project(tmp_path: Path, *, device: str = "STM32F103RC") -> Path:
    mdk = tmp_path / "MDK-ARM"
    output = mdk / "app"
    output.mkdir(parents=True)
    (output / "app.axf").write_bytes(b"")
    project = mdk / "app.uvprojx"
    project.write_text(
        "<Project><Target><Device>" + device + "</Device>"
        "<OutputDirectory>app\\</OutputDirectory><OutputName>app</OutputName></Target></Project>",
        encoding="utf-8",
    )
    return project


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(allowed_roots=(tmp_path.resolve(),))


@pytest.fixture(autouse=True)
def reset_debug_session() -> None:
    yield
    with debug._LOCK:
        debug._close_active_locked()


def _connect(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    tmp_path: Path,
    *,
    device: str = "STM32F103RC",
    symbols: dict[str, int] | None = None,
) -> tuple[_FakeSession | None, Path]:
    session = _FakeSession()
    _install_fake_pyocd(monkeypatch, session)
    monkeypatch.setattr(
        debug, "_load_symbols", lambda path: dict(symbols or {"main": 0x08000101})
    )
    project = _project(tmp_path, device=device)
    debug.connect_debug(DebugConnectRequest(project_path=str(project)), settings)
    return session, project


def test_connect_selects_project_device_and_loads_symbols(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, tmp_path: Path
) -> None:
    session = _FakeSession()
    helper = _install_fake_pyocd(monkeypatch, session)
    monkeypatch.setattr(debug, "_load_symbols", lambda path: {"main": 0x08000101})
    project = _project(tmp_path)

    result = debug.connect_debug(DebugConnectRequest(project_path=str(project)), settings)

    assert result.succeeded is True
    assert result.session.connected is True
    assert result.session.target == "stm32f103rc"
    assert result.session.probe == "Fake ST-Link"
    assert result.session.unique_id == "1234"
    assert result.session.state == "halted"
    assert result.session.pc == 0x08000100
    assert result.session.symbols_loaded == 1
    assert result.session.elf_path == str(tmp_path / "MDK-ARM" / "app" / "app.axf")
    assert helper.recorded_options["target_override"] == "stm32f103rc"
    assert helper.recorded_options["connect_mode"] == "halt"


def test_connect_without_probe_reports_a_clear_error(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, tmp_path: Path
) -> None:
    _install_fake_pyocd(monkeypatch, None)

    with pytest.raises(ValueError, match="No debug probe was found"):
        debug.connect_debug(DebugConnectRequest(), settings)


def test_connect_unknown_device_uses_generic_target(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, tmp_path: Path
) -> None:
    session = _FakeSession()
    helper = _install_fake_pyocd(monkeypatch, session)
    monkeypatch.setattr(debug, "_load_symbols", lambda path: {})
    project = _project(tmp_path, device="STM32F103C8")

    result = debug.connect_debug(DebugConnectRequest(project_path=str(project)), settings)

    assert "target_override" not in helper.recorded_options
    codes = [item.code for item in result.diagnostics]
    assert "debug.generic_target" in codes


def test_control_resume_halt_and_step(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, tmp_path: Path
) -> None:
    session, _ = _connect(monkeypatch, settings, tmp_path)
    assert session is not None

    running = debug.control_target(DebugControlRequest(action="resume"))
    assert running.session.state == "running"
    assert running.session.pc is None

    with pytest.raises(ValueError, match="not halted"):
        debug.control_target(DebugControlRequest(action="step"))

    halted = debug.control_target(DebugControlRequest(action="halt"))
    assert halted.session.state == "halted"
    assert halted.session.pc == 0x08000100

    stepped = debug.control_target(DebugControlRequest(action="step"))
    assert stepped.session.pc == 0x08000102


def test_reset_actions_and_wait_halt(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, tmp_path: Path
) -> None:
    session, _ = _connect(monkeypatch, settings, tmp_path)
    assert session is not None

    reset_running = debug.control_target(DebugControlRequest(action="reset_run"))
    assert reset_running.session.state == "running"

    reset_halted = debug.control_target(DebugControlRequest(action="reset_halt"))
    assert reset_halted.session.state == "halted"

    session.target.state = _State.RUNNING
    session.target.halt_after_gets = 2
    waited = debug.control_target(DebugControlRequest(action="wait_halt", timeout_seconds=1))
    assert waited.succeeded is True
    assert waited.session.state == "halted"

    session.target.state = _State.RUNNING
    timed_out = debug.control_target(DebugControlRequest(action="wait_halt", timeout_seconds=0.05))
    assert timed_out.succeeded is False
    assert timed_out.diagnostics[0].code == "debug.wait_timeout"


def test_read_registers_requires_halted_target(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, tmp_path: Path
) -> None:
    session, _ = _connect(monkeypatch, settings, tmp_path)
    assert session is not None

    result = debug.read_registers(DebugRegistersRequest())
    assert result.registers["pc"] == 0x08000100
    assert len(result.registers) == 17

    selected = debug.read_registers(DebugRegistersRequest(names=["pc", "lr"]))
    assert selected.registers == {"pc": 0x08000100, "lr": 0x08000201}

    session.target.state = _State.RUNNING
    with pytest.raises(ValueError, match="not halted"):
        debug.read_registers(DebugRegistersRequest())


def test_read_memory_bytes_words_and_symbols(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, tmp_path: Path
) -> None:
    _, _ = _connect(monkeypatch, settings, tmp_path, symbols={"g_counter": 0x20000004})

    as_bytes = debug.read_memory(
        DebugReadMemoryRequest(address="0x20000004", length=4, width=8)
    )
    assert as_bytes.memory == "01020304"
    assert as_bytes.values == [1, 2, 3, 4]

    as_words = debug.read_memory(
        DebugReadMemoryRequest(address="g_counter", length=4, width=32)
    )
    assert as_words.memory_address == 0x20000004
    assert as_words.values == [0x04030201]

    with pytest.raises(ValueError, match="Symbol was not found"):
        debug.read_memory(DebugReadMemoryRequest(address="missing_symbol"))


def test_write_memory_updates_target(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, tmp_path: Path
) -> None:
    session, _ = _connect(monkeypatch, settings, tmp_path, symbols={"g_counter": 0x20000004})
    assert session is not None

    result = debug.write_memory(
        DebugWriteMemoryRequest(address="g_counter", data="0x0A 0B,0C")
    )

    assert result.memory == "0A0B0C"
    assert bytes(session.target.mem[4:7]) == b"\x0a\x0b\x0c"

    with pytest.raises(ValueError, match="even number"):
        debug.write_memory(DebugWriteMemoryRequest(address="0x20000000", data="ABC"))


def test_breakpoints_use_symbols_and_mask_the_thumb_bit(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, tmp_path: Path
) -> None:
    session, _ = _connect(monkeypatch, settings, tmp_path)
    assert session is not None

    result = debug.set_breakpoint(DebugBreakpointRequest(location="main"))
    assert result.session.breakpoints[0].address == 0x08000100
    assert result.session.breakpoints[0].symbol == "main"
    assert session.target.breakpoints == {0x08000100: _BreakpointType.AUTO}

    duplicate = debug.set_breakpoint(DebugBreakpointRequest(location="0x08000101"))
    assert len(duplicate.session.breakpoints) == 1

    cleared = debug.clear_breakpoint(DebugBreakpointRequest(location="main"))
    assert cleared.session.breakpoints == []
    assert session.target.breakpoints == {}

    with pytest.raises(ValueError, match="No breakpoint is set"):
        debug.clear_breakpoint(DebugBreakpointRequest(location="main"))

    session.target.breakpoint_limit = False
    with pytest.raises(ValueError, match="could not set a breakpoint"):
        debug.set_breakpoint(
            DebugBreakpointRequest(location="0x08000200", type="hardware")
        )


def test_disconnect_closes_the_session(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, tmp_path: Path
) -> None:
    session, _ = _connect(monkeypatch, settings, tmp_path)
    assert session is not None

    result = debug.disconnect_debug()

    assert result.succeeded is True
    assert result.session.connected is False
    assert session.closed is True

    with pytest.raises(ValueError, match="No debug session is active"):
        debug.control_target(DebugControlRequest(action="halt"))
