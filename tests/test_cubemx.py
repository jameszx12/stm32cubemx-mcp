import shutil
import sys
import threading
from pathlib import Path

from stm32cubemx_mcp.cubemx import (
    build_cubemx_command,
    build_validation_script,
    compact_process_result,
    reset_cancel_event,
    run_cubemx_script,
    set_cancel_event,
    should_auto_confirm_dialog,
    should_auto_confirm_dialog_title,
    successful_process_diagnostics,
    validate_ioc_content,
)
from stm32cubemx_mcp.models import (
    CubeMXProcessResult,
    EnvironmentReport,
    ExecutableInfo,
)
from stm32cubemx_mcp.settings import Settings

FIXTURE = Path(__file__).parent / "fixtures" / "nucleo_f401re.ioc"


def _path_from_script_command(command: str) -> Path:
    return Path(command.split('"', maxsplit=2)[1])


def _copy_runner(
    commands: list[str], settings: Settings, work_directory: Path
) -> CubeMXProcessResult:
    del settings, work_directory
    shutil.copy2(_path_from_script_command(commands[0]), _path_from_script_command(commands[2]))
    return CubeMXProcessResult(
        succeeded=True,
        exit_code=0,
        duration_seconds=0.01,
        stdout="OK\nOK\n",
    )


def _mismatch_runner(
    commands: list[str], settings: Settings, work_directory: Path
) -> CubeMXProcessResult:
    del settings, work_directory
    source = _path_from_script_command(commands[0]).read_text(encoding="utf-8")
    output = source.replace("PA5.Signal=GPIO_Output", "PA5.Signal=GPIO_Input")
    _path_from_script_command(commands[2]).write_text(output, encoding="utf-8")
    return CubeMXProcessResult(
        succeeded=True,
        exit_code=0,
        duration_seconds=0.01,
        stdout="OK\nOK\n",
    )


def _saveas_identity_runner(
    commands: list[str], settings: Settings, work_directory: Path
) -> CubeMXProcessResult:
    del settings, work_directory
    source = _path_from_script_command(commands[0]).read_text(encoding="utf-8")
    output = source.replace(
        "ProjectManager.ProjectFileName=nucleo_f401re.ioc",
        "ProjectManager.ProjectFileName=roundtrip.ioc",
    ).replace(
        "ProjectManager.ProjectName=nucleo_f401re",
        "ProjectManager.ProjectName=roundtrip",
    )
    _path_from_script_command(commands[2]).write_text(output, encoding="utf-8")
    return CubeMXProcessResult(
        succeeded=True,
        exit_code=0,
        duration_seconds=0.01,
        stdout="OK\nOK\n",
    )


def test_build_cubemx_command_uses_quiet_script_mode(tmp_path: Path) -> None:
    executable = ExecutableInfo(
        name="STM32CubeMX",
        available=True,
        path="C:/STM32CubeMX/STM32CubeMX.exe",
        invocation_prefix=["C:/STM32CubeMX/jre/bin/java.exe", "-jar", "STM32CubeMX.exe"],
    )
    script = tmp_path / "commands.mxscript"

    command = build_cubemx_command(executable, script)

    assert command[-2:] == ["-q", str(script)]


def test_build_validation_script_quotes_paths(tmp_path: Path) -> None:
    input_path = tmp_path / "input file.ioc"
    output_path = tmp_path / "output file.ioc"

    commands = build_validation_script(input_path, output_path)

    assert commands == [
        f'config load "{input_path}"',
        f'project path "{tmp_path}"',
        f'config saveas "{output_path}"',
        "exit",
    ]


def test_compact_process_result_keeps_a_short_successful_output_tail() -> None:
    process = CubeMXProcessResult(
        succeeded=True,
        exit_code=0,
        duration_seconds=0.01,
        stdout="start-" + ("x" * 3000) + "-end",
    )

    compact = compact_process_result(process)

    assert len(compact.stdout) < 1400
    assert compact.stdout.endswith("-end")
    assert "Earlier successful output removed" in compact.stdout


def test_successful_process_diagnostics_maps_java_preferences_warning() -> None:
    process = CubeMXProcessResult(
        succeeded=True,
        exit_code=0,
        duration_seconds=0.01,
        stderr="java.util.prefs.WindowsPreferences WARNING: Access was denied.",
    )

    diagnostics = successful_process_diagnostics(process)

    assert [item.code for item in diagnostics] == ["cubemx.java_preferences_warning"]
    assert diagnostics[0].severity == "warning"


def test_validate_ioc_content_accepts_preserved_settings(tmp_path: Path) -> None:
    source_path = tmp_path / FIXTURE.name
    shutil.copy2(FIXTURE, source_path)
    content = source_path.read_bytes()
    settings = Settings(allowed_roots=(tmp_path,))

    result = validate_ioc_content(
        source_path,
        content,
        settings,
        script_runner=_copy_runner,
    )

    assert result.valid
    assert result.roundtrip_sha256 == result.source_sha256


def test_validate_ioc_content_accepts_saveas_identity_changes(tmp_path: Path) -> None:
    source_path = tmp_path / FIXTURE.name
    shutil.copy2(FIXTURE, source_path)
    settings = Settings(allowed_roots=(tmp_path,))

    result = validate_ioc_content(
        source_path,
        source_path.read_bytes(),
        settings,
        script_runner=_saveas_identity_runner,
    )

    assert result.valid
    assert not [item for item in result.diagnostics if item.code == "ioc.roundtrip_mismatch"]


def test_validate_ioc_content_rejects_changed_required_setting(tmp_path: Path) -> None:
    source_path = tmp_path / FIXTURE.name
    shutil.copy2(FIXTURE, source_path)
    content = source_path.read_bytes()
    settings = Settings(allowed_roots=(tmp_path,))

    result = validate_ioc_content(
        source_path,
        content,
        settings,
        required_entries={"PA5.Signal": "GPIO_Output"},
        script_runner=_mismatch_runner,
    )

    assert not result.valid
    assert any(item.code == "ioc.roundtrip_mismatch" for item in result.diagnostics)


def test_validate_ioc_content_uses_a_directory_outside_the_source_project(
    tmp_path: Path,
) -> None:
    source_project = tmp_path / "project"
    source_project.mkdir()
    source_path = source_project / FIXTURE.name
    shutil.copy2(FIXTURE, source_path)
    before = {path.name for path in source_project.iterdir()}
    settings = Settings(allowed_roots=(tmp_path,))

    def isolated_runner(
        commands: list[str], active_settings: Settings, work_directory: Path
    ) -> CubeMXProcessResult:
        del active_settings
        staged_source = _path_from_script_command(commands[0])
        assert work_directory == staged_source.parent
        assert work_directory.parent != source_project
        shutil.copy2(staged_source, _path_from_script_command(commands[2]))
        return CubeMXProcessResult(
            succeeded=True,
            exit_code=0,
            duration_seconds=0.01,
            stdout="OK\nOK\n",
        )

    result = validate_ioc_content(
        source_path,
        source_path.read_bytes(),
        settings,
        script_runner=isolated_runner,
    )

    assert result.valid
    assert {path.name for path in source_project.iterdir()} == before


def test_should_auto_confirm_dialog_only_matches_known_rtos_warning() -> None:
    rtos_warning = [
        "WARNING:",
        "When RTOS is used, it is strongly recommended to use a HAL timebase "
        "source other than the Systick.",
        "Do you still want to generate code ?",
    ]

    assert should_auto_confirm_dialog(rtos_warning)
    assert not should_auto_confirm_dialog(["Do you want to overwrite the file?"])
    assert should_auto_confirm_dialog_title("Warning: Code Generation")
    assert not should_auto_confirm_dialog_title("Save Changes")


def test_successful_process_diagnostics_reports_handled_dialogs_and_cancellation() -> None:
    process = CubeMXProcessResult(
        succeeded=False,
        cancelled=True,
        duration_seconds=0.01,
        handled_dialogs=["When RTOS is used ... Do you still want to generate code?"],
    )

    diagnostics = successful_process_diagnostics(process)

    assert [item.code for item in diagnostics] == [
        "cubemx.dialog_auto_confirmed",
        "cubemx.cancelled",
    ]
    assert diagnostics[0].severity == "warning"
    assert diagnostics[1].severity == "error"


def test_successful_process_diagnostics_reports_timeout() -> None:
    process = CubeMXProcessResult(
        succeeded=False,
        timed_out=True,
        duration_seconds=0.01,
    )

    diagnostics = successful_process_diagnostics(process)

    assert [item.code for item in diagnostics] == ["cubemx.timed_out"]
    assert diagnostics[0].severity == "error"


def _fake_environment_runner(monkeypatch, tmp_path: Path, script: str) -> Settings:
    executable = ExecutableInfo(
        name="STM32CubeMX",
        available=True,
        path=sys.executable,
        invocation_prefix=[sys.executable, "-u", "-c", script],
    )
    report = EnvironmentReport(
        operating_system=sys.platform,
        architecture="x86_64",
        python_version="3",
        python_executable=sys.executable,
        cubemx=[executable],
        cubeide=[],
        cmake=ExecutableInfo(name="CMake", available=False),
        ninja=ExecutableInfo(name="Ninja", available=False),
        allowed_roots=[str(tmp_path)],
    )
    monkeypatch.setattr("stm32cubemx_mcp.cubemx.discover_environment", lambda settings: report)
    return Settings(allowed_roots=(tmp_path,))


def test_run_cubemx_script_terminates_process_after_cancellation(
    tmp_path: Path, monkeypatch
) -> None:
    settings = _fake_environment_runner(
        monkeypatch,
        tmp_path,
        "import time; print('started', flush=True); time.sleep(30)",
    )
    settings = Settings(
        allowed_roots=settings.allowed_roots,
        cubemx_timeout_seconds=10,
    )
    cancel_event = threading.Event()
    timer = threading.Timer(0.3, cancel_event.set)
    timer.start()
    token = set_cancel_event(cancel_event)
    try:
        result = run_cubemx_script(["exit"], settings, tmp_path)
    finally:
        reset_cancel_event(token)
        timer.cancel()

    assert result.cancelled
    assert not result.succeeded
    assert not result.timed_out
    assert result.duration_seconds < 5
    assert "started" in result.stdout
    assert not (tmp_path / "commands.mxscript").exists()


def test_run_cubemx_script_terminates_process_after_timeout(tmp_path: Path, monkeypatch) -> None:
    settings = _fake_environment_runner(
        monkeypatch,
        tmp_path,
        "import time; time.sleep(30)",
    )
    settings = Settings(allowed_roots=settings.allowed_roots, cubemx_timeout_seconds=0.4)

    result = run_cubemx_script(["exit"], settings, tmp_path)

    assert result.timed_out
    assert not result.succeeded
    assert result.duration_seconds < 5
