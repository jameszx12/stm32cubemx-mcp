import hashlib
import shutil
from pathlib import Path

from stm32cubemx_mcp.generation import (
    build_generation_script,
    generate_project,
    validate_generated_project,
)
from stm32cubemx_mcp.models import (
    CubeMXProcessResult,
    IocPlanRequest,
    IocValidationResult,
    ProjectGenerationRequest,
    RegenerationPlanRequest,
)
from stm32cubemx_mcp.planning import plan_ioc_changes
from stm32cubemx_mcp.regeneration import plan_project_regeneration
from stm32cubemx_mcp.settings import Settings

FIXTURE = Path(__file__).parent / "fixtures" / "nucleo_f401re.ioc"


def _valid_validator(source_path: Path, content: bytes, settings: Settings) -> IocValidationResult:
    del settings
    digest = hashlib.sha256(content).hexdigest()
    return IocValidationResult(
        path=str(source_path),
        valid=True,
        source_sha256=digest,
        roundtrip_sha256=digest,
        cubemx=CubeMXProcessResult(succeeded=True, exit_code=0, duration_seconds=0.01),
    )


def _mdk_ioc(tmp_path: Path, *, project_name: str = "app") -> Path:
    text = FIXTURE.read_text(encoding="utf-8")
    text = text.replace(
        "ProjectManager.TargetToolchain=STM32CubeIDE",
        "ProjectManager.TargetToolchain=MDK-ARM V5.32",
    ).replace(
        "ProjectManager.ToolChain=STM32CubeIDE",
        "ProjectManager.ToolChain=MDK-ARM V5.32",
    )
    text = text.replace(
        "ProjectManager.ProjectName=nucleo_f401re",
        f"ProjectManager.ProjectName={project_name}",
    )
    path = tmp_path / f"{project_name}.ioc"
    path.write_text(text, encoding="utf-8")
    return path


def _path_from_command(command: str) -> Path:
    return Path(command.split('"', maxsplit=2)[1])


def _mdk_generation_runner(
    commands: list[str], settings: Settings, work_directory: Path
) -> CubeMXProcessResult:
    del settings
    project_name = next(item for item in commands if item.startswith("project name ")).split()[-1]
    project_path = _path_from_command(
        next(item for item in commands if item.startswith("project path "))
    )
    assert project_path == work_directory
    toolchain_command = next(item for item in commands if item.startswith("project toolchain "))
    assert "MDK-ARM V5.32" in toolchain_command

    project_root = work_directory / project_name
    (project_root / "Core" / "Src").mkdir(parents=True)
    (project_root / "Core" / "Inc").mkdir(parents=True)
    (project_root / "Core" / "Src" / "main.c").write_text("int main(void) {}\n", encoding="utf-8")
    (project_root / "Core" / "Inc" / "main.h").write_text("#pragma once\n", encoding="utf-8")
    cmsis = project_root / "Drivers" / "CMSIS" / "Include"
    cmsis.mkdir(parents=True)
    (cmsis / "core_cm4.h").write_text("#pragma once\n", encoding="utf-8")
    hal = project_root / "Drivers" / "STM32F4xx_HAL_Driver" / "Src"
    hal.mkdir(parents=True)
    (hal / "stm32f4xx_hal.c").write_text("void HAL_Init(void) {}\n", encoding="utf-8")
    keil_dir = project_root / "MDK-ARM"
    keil_dir.mkdir()
    (keil_dir / f"{project_name}.uvprojx").write_text("<Project/>\n", encoding="utf-8")
    shutil.copy2(work_directory / f"{project_name}.ioc", project_root / f"{project_name}.ioc")
    return CubeMXProcessResult(
        succeeded=True,
        exit_code=0,
        duration_seconds=0.01,
        stdout="OK\nOK\n",
    )


def test_generation_script_quotes_mdk_arm_toolchain(tmp_path: Path) -> None:
    commands = build_generation_script(tmp_path / "app.ioc", tmp_path, "app", "MDK-ARM V5.32")
    assert 'project toolchain "MDK-ARM V5.32"' in commands


def test_generate_project_supports_mdk_arm_toolchain(tmp_path: Path) -> None:
    source = _mdk_ioc(tmp_path)
    destination = tmp_path / "generated"
    settings = Settings(allowed_roots=(tmp_path,))

    result = generate_project(
        ProjectGenerationRequest(
            ioc_path=str(source),
            output_directory=str(destination),
            project_name="mdk_app",
        ),
        settings,
        validator=_valid_validator,
        script_runner=_mdk_generation_runner,
    )

    assert result.succeeded, result.diagnostics
    assert result.toolchain == "MDK-ARM V5.32"
    assert result.project_path == str(destination / "mdk_app")
    assert (destination / "mdk_app" / "MDK-ARM" / "mdk_app.uvprojx").is_file()
    assert (destination / "mdk_app" / "mdk_app.ioc").is_file()
    assert not (destination / "mdk_app.ioc").exists()


def test_validate_generated_project_checks_mdk_arm_metadata(tmp_path: Path) -> None:
    project_root = tmp_path / "app"
    (project_root / "MDK-ARM").mkdir(parents=True)
    (project_root / "Core" / "Src").mkdir(parents=True)
    (project_root / "Core" / "Inc").mkdir(parents=True)
    (project_root / "Core" / "Src" / "main.c").write_text("", encoding="utf-8")
    (project_root / "Core" / "Inc" / "main.h").write_text("", encoding="utf-8")
    cmsis = project_root / "Drivers" / "CMSIS" / "Include"
    cmsis.mkdir(parents=True)
    (cmsis / "core_cm4.h").write_text("", encoding="utf-8")
    hal = project_root / "Drivers" / "STM32F4xx_HAL_Driver" / "Src"
    hal.mkdir(parents=True)
    (hal / "stm32f4xx_hal.c").write_text("", encoding="utf-8")
    ioc_text = (
        "ProjectManager.ProjectName=app\n"
        "ProjectManager.ProjectFileName=app.ioc\n"
        "Mcu.Name=STM32F401RE\n"
    )
    (project_root / "app.ioc").write_text(ioc_text, encoding="utf-8")
    keil_file = project_root / "MDK-ARM" / "app.uvprojx"
    keil_file.write_text("<Project/>\n", encoding="utf-8")

    diagnostics = validate_generated_project(project_root, project_root, "app", "MDK-ARM V5.32")
    assert not [item for item in diagnostics if item.severity == "error"]

    keil_file.unlink()
    diagnostics = validate_generated_project(project_root, project_root, "app", "MDK-ARM V5.32")
    assert "generation.project_metadata_missing" in {item.code for item in diagnostics}


def test_mdk_arm_regeneration_preview_reports_changes(tmp_path: Path) -> None:
    project = tmp_path / "project"
    (project / "Core" / "Src").mkdir(parents=True)
    (project / "Core" / "Src" / "main.c").write_text("int main(void) {}\n", encoding="utf-8")
    (project / "MDK-ARM").mkdir()
    keil_file = project / "MDK-ARM" / "project.uvprojx"
    keil_file.write_text("<Project/>\n", encoding="utf-8")
    shutil.copy2(_mdk_ioc(tmp_path, project_name="project"), project / "project.ioc")
    settings = Settings(allowed_roots=(tmp_path,))

    def runner(
        commands: list[str], settings: Settings, work_directory: Path
    ) -> CubeMXProcessResult:
        del settings
        project_name = next(item for item in commands if item.startswith("project name ")).split()[
            -1
        ]
        root = work_directory / project_name
        main = root / "Core" / "Src" / "main.c"
        main.write_text(main.read_text(encoding="utf-8") + "// regenerated\n", encoding="utf-8")
        (root / "MDK-ARM" / "project.uvprojx").write_text(
            "<Project><TargetName>project</TargetName></Project>\n", encoding="utf-8"
        )
        return CubeMXProcessResult(
            succeeded=True, exit_code=0, duration_seconds=0.01, stdout="OK\n"
        )

    plan = plan_project_regeneration(
        RegenerationPlanRequest(project_directory=str(project)),
        settings,
        validator=_valid_validator,
        script_runner=runner,
    )

    assert plan.succeeded, plan.diagnostics
    changes = {item.path: item for item in plan.changes}
    assert changes["Core/Src/main.c"].change == "modified"
    assert changes["MDK-ARM/project.uvprojx"].change == "modified"


def test_plan_gpio_label_adds_gpio_parameters(tmp_path: Path) -> None:
    source = tmp_path / "app.ioc"
    shutil.copy2(FIXTURE, source)
    settings = Settings(allowed_roots=(tmp_path,))

    plan = plan_ioc_changes(
        IocPlanRequest(
            path=str(source),
            pin_assignments=[
                {
                    "pin": "PA5",
                    "signal": "GPIO_Output",
                    "label": "STATUS",
                }
            ],
        ),
        settings,
    )

    changes = {change.key: change.after for change in plan.changes}
    assert changes["PA5.GPIO_Label"] == "STATUS"
    assert "GPIO_Label" in changes["PA5.GPIOParameters"].split(",")
