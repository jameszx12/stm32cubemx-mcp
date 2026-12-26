import plistlib
from pathlib import Path

from stm32cubemx_mcp.discovery import (
    _cubemx_candidates,
    _deduplicate,
    _keil_candidates,
    discover_environment,
)
from stm32cubemx_mcp.settings import Settings


def test_explicit_cubemx_path_is_discovered(tmp_path: Path) -> None:
    launcher = tmp_path / "STM32CubeMX.exe"
    launcher.touch()
    java = tmp_path / "jre" / "bin" / "java.exe"
    java.parent.mkdir(parents=True)
    java.touch()
    settings = Settings(allowed_roots=(tmp_path,), cubemx_path=launcher)

    report = discover_environment(settings, system_name="Windows", architecture="AMD64")

    match = next(item for item in report.cubemx if item.path == str(launcher))
    assert match.available
    assert match.invocation_prefix == [str(java), "-jar", str(launcher)]


def test_environment_reports_configured_roots(tmp_path: Path) -> None:
    settings = Settings(allowed_roots=(tmp_path,))

    report = discover_environment(settings, system_name="TestOS", architecture="test-arch")

    assert report.operating_system == "TestOS"
    assert report.architecture == "test-arch"
    assert report.allowed_roots == [str(tmp_path)]


def test_discovery_deduplicates_canonical_paths(tmp_path: Path) -> None:
    launcher = tmp_path / "STM32CubeMX"
    equivalent = tmp_path / "nested" / ".." / "STM32CubeMX"

    assert _deduplicate([launcher, equivalent]) == [launcher]


def test_macos_candidates_include_stmicroelectronics_application_path(tmp_path: Path) -> None:
    settings = Settings(allowed_roots=(tmp_path,))

    candidates = _cubemx_candidates(settings, "Darwin")

    assert (
        Path("/Applications/STMicroelectronics/STM32CubeMX.app")
        / "Contents"
        / "MacOS"
        / "STM32CubeMX"
    ) in candidates


def test_macos_bundle_reports_version_and_native_launcher(tmp_path: Path) -> None:
    app_root = tmp_path / "STM32CubeMX.app"
    launcher = app_root / "Contents" / "MacOS" / "STM32CubeMX"
    launcher.parent.mkdir(parents=True)
    launcher.touch()
    with (app_root / "Contents" / "Info.plist").open("wb") as info_file:
        plistlib.dump({"CFBundleShortVersionString": "6.18"}, info_file)
    settings = Settings(allowed_roots=(tmp_path,), cubemx_path=launcher)

    report = discover_environment(settings, system_name="Darwin", architecture="arm64")

    match = next(item for item in report.cubemx if item.path == str(launcher))
    assert match.version == "6.18"
    assert match.invocation_prefix == [str(launcher)]
    assert sum(item.path == str(launcher) for item in report.cubemx) == 1


def test_cubemx_version_comes_from_installation_metadata(tmp_path: Path) -> None:
    launcher = tmp_path / "STM32CubeMX.exe"
    launcher.touch()
    metadata = tmp_path / ".installationinformation"
    metadata.write_bytes(b"example SetupSTM32CubeMX-6.18.0.exe data")
    settings = Settings(allowed_roots=(tmp_path,), cubemx_path=launcher)

    report = discover_environment(settings, system_name="Windows", architecture="AMD64")

    match = next(item for item in report.cubemx if item.path == str(launcher))
    assert match.version == "6.18.0"


def test_keil_discovery_reads_uv4_path_and_tools_ini_version(tmp_path: Path) -> None:
    install_root = tmp_path / "Keil_v5"
    uv4 = install_root / "UV4" / "UV4.exe"
    uv4.parent.mkdir(parents=True)
    uv4.touch()
    (install_root / "TOOLS.INI").write_text(
        "[UV2]\nPATH=UV4\n\n[ARM]\nPATH=ARM\\\nVERSION=5.39\n\n[OTHER]\nVERSION=1.0\n",
        encoding="utf-8",
    )
    settings = Settings(allowed_roots=(tmp_path,), keil_path=uv4)

    report = discover_environment(settings, system_name="Windows", architecture="AMD64")

    match = next(item for item in report.keil if item.path == str(uv4))
    assert match.name == "Keil MDK UV4"
    assert match.version == "5.39"
    assert match.invocation_prefix == [str(uv4)]


def test_windows_keil_candidates_include_common_install_paths(tmp_path: Path) -> None:
    settings = Settings(allowed_roots=(tmp_path,))

    candidates = _keil_candidates(settings, "Windows")

    assert Path("C:/Keil_v5/UV4/UV4.exe") in candidates
    assert Path("D:/Keil_v5/UV4/UV4.exe") in candidates
