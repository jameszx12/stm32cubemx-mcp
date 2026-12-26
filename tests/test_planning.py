from pathlib import Path

import pytest

from stm32cubemx_mcp.models import (
    IocPinAssignment,
    IocPlanRequest,
    IocVirtualPinAssignment,
)
from stm32cubemx_mcp.planning import plan_ioc_changes
from stm32cubemx_mcp.settings import Settings

FIXTURE = Path(__file__).parent / "fixtures" / "nucleo_f401re.ioc"
CURRENT_FIXTURE = Path(__file__).parent / "fixtures" / "nucleo_f401re_cubemx_6_15.ioc"


def test_plan_adds_a_pin_peripheral_and_cmake_settings() -> None:
    settings = Settings(allowed_roots=(FIXTURE.parent.parent.resolve(),))
    request = IocPlanRequest(
        path=str(FIXTURE),
        pin_assignments=[IocPinAssignment(pin="PC10", signal="USART3_TX", label="CONSOLE_TX")],
        enabled_peripherals=["USART3"],
        parameter_updates={"USART3.BaudRate": "115200"},
        project_name="f401_console",
        toolchain="CMake",
    )
    source_before = FIXTURE.read_bytes()

    plan = plan_ioc_changes(request, settings)

    changes = {change.key: change.after for change in plan.changes}
    assert changes["Mcu.IP4"] == "USART3"
    assert changes["Mcu.IPNb"] == "5"
    assert changes["Mcu.Pin6"] == "PC10"
    assert changes["Mcu.PinsNb"] == "7"
    assert changes["PC10.Signal"] == "USART3_TX"
    assert changes["PC10.GPIO_Label"] == "CONSOLE_TX"
    assert changes["PC10.Locked"] == "true"
    assert changes["USART3.BaudRate"] == "115200"
    assert changes["ProjectManager.ToolChain"] == "CMake"
    assert "+PC10.Signal=USART3_TX" in plan.unified_diff
    assert plan.validation_status == "not_run"
    assert len(plan.plan_id) == 20
    assert FIXTURE.read_bytes() == source_before


def test_plan_changes_an_existing_pin_without_new_pin_index() -> None:
    settings = Settings(allowed_roots=(FIXTURE.parent.parent.resolve(),))
    request = IocPlanRequest(
        path=str(FIXTURE),
        pin_assignments=[IocPinAssignment(pin="PA5", signal="GPIO_Output", label="STATUS")],
    )

    plan = plan_ioc_changes(request, settings)

    changed_keys = {change.key for change in plan.changes}
    assert "PA5.GPIO_Label" in changed_keys
    assert not any(key.startswith("Mcu.Pin") for key in changed_keys)


def test_plan_protects_swd_pins_by_default() -> None:
    settings = Settings(allowed_roots=(FIXTURE.parent.parent.resolve(),))
    request = IocPlanRequest(
        path=str(FIXTURE),
        pin_assignments=[IocPinAssignment(pin="PA13", signal="GPIO_Output")],
    )

    with pytest.raises(ValueError, match="protected SWD pin PA13"):
        plan_ioc_changes(request, settings)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("Mcu.Pin0", "PB0"),
        ("PA13.Signal", "GPIO_Output"),
        ("PA13.GPIO_Label", "DEBUG_DATA"),
        ("PA13.Locked", "false"),
    ],
)
def test_parameter_updates_cannot_change_structural_pin_keys(key: str, value: str) -> None:
    settings = Settings(allowed_roots=(FIXTURE.parent.parent.resolve(),))
    request = IocPlanRequest(
        path=str(FIXTURE),
        parameter_updates={key: value},
    )

    with pytest.raises(ValueError, match="structured pin or peripheral"):
        plan_ioc_changes(request, settings)


def test_plan_updates_current_target_toolchain_key() -> None:
    settings = Settings(allowed_roots=(CURRENT_FIXTURE.parent.parent.resolve(),))
    request = IocPlanRequest(path=str(CURRENT_FIXTURE), toolchain="CMake")

    plan = plan_ioc_changes(request, settings)

    changes = {change.key: change.after for change in plan.changes}
    assert changes["ProjectManager.TargetToolchain"] == "CMake"
    assert "ProjectManager.ToolChain" not in changes


def test_plan_adds_virtual_pin_for_middleware_mode() -> None:
    settings = Settings(allowed_roots=(FIXTURE.parent.parent.resolve(),))
    request = IocPlanRequest(
        path=str(FIXTURE),
        enabled_peripherals=["FREERTOS"],
        virtual_pins=[
            IocVirtualPinAssignment(
                pin="VP_FREERTOS_VS_CMSIS_V1",
                mode="CMSIS_V1",
                signal="FREERTOS_VS_CMSIS_V1",
                locked=True,
            )
        ],
        parameter_updates={
            "FREERTOS.FootprintOK": "true",
            "FREERTOS.IPParameters": "Tasks01,FootprintOK",
            "FREERTOS.Tasks01": ("LED_PC13,0,128,StartLedPC13,Default,NULL,Dynamic,NULL,NULL"),
        },
    )

    plan = plan_ioc_changes(request, settings)

    changes = {change.key: change.after for change in plan.changes}
    planned_peripherals = {
        value for key, value in changes.items() if key.startswith("Mcu.IP") and key != "Mcu.IPNb"
    }
    existing_peripherals = {
        value
        for line in FIXTURE.read_text(encoding="utf-8").splitlines()
        if line.startswith("Mcu.IP") and "=" in line and not line.startswith("Mcu.IPNb")
        for value in [line.split("=", 1)[1]]
    }
    assert "FREERTOS" in planned_peripherals | existing_peripherals
    assert "VP_FREERTOS_VS_CMSIS_V1" in {
        value for key, value in changes.items() if key.startswith("Mcu.Pin")
    }
    assert changes["VP_FREERTOS_VS_CMSIS_V1.Mode"] == "CMSIS_V1"
    assert changes["VP_FREERTOS_VS_CMSIS_V1.Signal"] == "FREERTOS_VS_CMSIS_V1"
    assert changes["VP_FREERTOS_VS_CMSIS_V1.Locked"] == "true"
    assert changes["FREERTOS.Tasks01"].startswith("LED_PC13,0,128,StartLedPC13")
    pin_count = int(changes["Mcu.PinsNb"])
    original_pins = [
        line
        for line in FIXTURE.read_text(encoding="utf-8").splitlines()
        if line.startswith("Mcu.Pin") and line.split("=", 1)[0].removeprefix("Mcu.Pin").isdigit()
    ]
    assert pin_count == len(original_pins) + 1


def test_plan_rejects_virtual_pin_without_vp_prefix() -> None:
    settings = Settings(allowed_roots=(FIXTURE.parent.parent.resolve(),))
    request = IocPlanRequest(
        path=str(FIXTURE),
        virtual_pins=[
            IocVirtualPinAssignment(
                pin="FREERTOS_VS_CMSIS_V1",
                mode="CMSIS_V1",
                signal="FREERTOS_VS_CMSIS_V1",
            )
        ],
    )

    with pytest.raises(ValueError, match="must start with VP_"):
        plan_ioc_changes(request, settings)
