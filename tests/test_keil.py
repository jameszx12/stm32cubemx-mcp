from __future__ import annotations

from pathlib import Path

import pytest

from stm32cubemx_mcp import keil
from stm32cubemx_mcp.models import (
    EnvironmentReport,
    ExecutableInfo,
    KeilBuildRequest,
    KeilDownloadRequest,
)
from stm32cubemx_mcp.settings import Settings


def _settings(tmp_path: Path) -> Settings:
    uv4 = tmp_path / "UV4.exe"
    uv4.write_text("", encoding="utf-8")
    return Settings(allowed_roots=(tmp_path.resolve(),), keil_path=uv4.resolve())


def _project(tmp_path: Path, name: str = "app") -> Path:
    mdk = tmp_path / "MDK-ARM"
    mdk.mkdir(parents=True, exist_ok=True)
    project = mdk / f"{name}.uvprojx"
    project.write_text("<Project/>\n", encoding="utf-8")
    return project


def _fake_runner(
    commands: list[list[str]],
    log_text: str = "",
    exit_code: int | None = 0,
    timed_out: bool = False,
    duration: float = 0.5,
):
    def run(command: list[str], timeout_seconds: float):
        del timeout_seconds
        commands.append(command)
        log_path = Path(command[command.index("-o") + 1])
        log_path.write_text(log_text, encoding="utf-8")
        return exit_code, timed_out, duration, ""

    return run


def test_build_uses_build_flag_and_parses_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    project = _project(tmp_path)
    commands: list[list[str]] = []
    log = '".\\app\\app.axf" - 0 Error(s), 2 Warning(s).\nBuild Time Elapsed:  00:00:01\n'
    monkeypatch.setattr(keil, "_run_uv4", _fake_runner(commands, log_text=log))

    result = keil.build_project(KeilBuildRequest(project_path=str(project)), settings)

    assert result.succeeded is True
    assert result.action == "build"
    assert result.exit_code == 0
    assert result.errors == 0
    assert result.warnings == 2
    assert commands[0][:3] == [str(settings.keil_path), "-b", str(project)]
    assert commands[0][-3:-1] == ["-j0", "-o"]
    assert result.output == log


def test_rebuild_passes_target_and_rebuild_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    project = _project(tmp_path)
    commands: list[list[str]] = []
    monkeypatch.setattr(keil, "_run_uv4", _fake_runner(commands))

    result = keil.build_project(
        KeilBuildRequest(project_path=str(project), target="Release", rebuild=True),
        settings,
    )

    assert result.succeeded is True
    assert result.action == "rebuild"
    assert commands[0][1] == "-r"
    assert commands[0][3:5] == ["-t", "Release"]


def test_build_accepts_the_directory_that_contains_the_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    project = _project(tmp_path)
    monkeypatch.setattr(keil, "_run_uv4", _fake_runner([]))

    result = keil.build_project(KeilBuildRequest(project_path=str(project.parent)), settings)

    assert result.succeeded is True
    assert result.project_path == str(project)


def test_build_rejects_a_directory_with_two_projects(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    _project(tmp_path, "one")
    _project(tmp_path, "two")

    with pytest.raises(ValueError, match="more than one"):
        keil.build_project(KeilBuildRequest(project_path=str(tmp_path / "MDK-ARM")), settings)


def test_build_rejects_a_path_outside_allowed_roots(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    _project(outside)
    settings = Settings(allowed_roots=(tmp_path / "allowed",), keil_path=Path("C:/UV4.exe"))

    with pytest.raises(PermissionError, match="outside configured allowed roots"):
        keil.build_project(KeilBuildRequest(project_path=str(outside)), settings)


def test_download_failure_reports_the_log_and_diagnostic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    project = _project(tmp_path)
    commands: list[list[str]] = []
    log = "No ST-LINK detected\nError: Flash Download failed\n"
    monkeypatch.setattr(
        keil, "_run_uv4", _fake_runner(commands, log_text=log, exit_code=2)
    )

    result = keil.download_project(KeilDownloadRequest(project_path=str(project)), settings)

    assert result.succeeded is False
    assert result.action == "download"
    assert result.exit_code == 2
    assert commands[0][1] == "-f"
    assert "No ST-LINK detected" in result.output
    assert result.diagnostics[0].code == "keil.command_failed"


def test_build_timeout_returns_a_timeout_diagnostic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    project = _project(tmp_path)
    monkeypatch.setattr(
        keil,
        "_run_uv4",
        _fake_runner([], log_text="", exit_code=None, timed_out=True),
    )

    result = keil.build_project(
        KeilBuildRequest(project_path=str(project), timeout_seconds=5), settings
    )

    assert result.succeeded is False
    assert result.timed_out is True
    assert result.diagnostics[0].code == "keil.timeout"


def test_build_reports_missing_keil(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path)
    settings = Settings(allowed_roots=(tmp_path.resolve(),))
    empty = EnvironmentReport(
        operating_system="Windows",
        architecture="AMD64",
        python_version="3.12.0",
        python_executable="python.exe",
        cubemx=[],
        cubeide=[],
        keil=[],
        cmake=ExecutableInfo(name="CMake", available=False),
        ninja=ExecutableInfo(name="Ninja", available=False),
        allowed_roots=[str(tmp_path.resolve())],
    )
    monkeypatch.setattr(keil, "discover_environment", lambda settings: empty)

    with pytest.raises(ValueError, match="CUBEMX_MCP_KEIL_PATH"):
        keil.build_project(KeilBuildRequest(project_path=str(project)), settings)
