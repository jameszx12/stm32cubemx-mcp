from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

ToolchainName = Annotated[
    str,
    StringConstraints(
        min_length=1,
        max_length=40,
        pattern=r"^(?:STM32CubeIDE|CMake|Makefile|MDK-ARM(?: V?[0-9][0-9A-Za-z.]*)?)$",
    ),
]


class Diagnostic(BaseModel):
    severity: Literal["info", "warning", "error"]
    code: str
    message: str
    line: int | None = None


class ExecutableInfo(BaseModel):
    name: str
    available: bool
    path: str | None = None
    version: str | None = None
    invocation_prefix: list[str] = Field(default_factory=list)


class EnvironmentReport(BaseModel):
    operating_system: str
    architecture: str
    python_version: str
    python_executable: str
    cubemx: list[ExecutableInfo]
    cubeide: list[ExecutableInfo]
    keil: list[ExecutableInfo] = Field(default_factory=list)
    cmake: ExecutableInfo
    ninja: ExecutableInfo
    allowed_roots: list[str]
    diagnostics: list[Diagnostic] = Field(default_factory=list)


class IocPin(BaseModel):
    pin: str
    signal: str | None = None
    label: str | None = None
    locked: bool = False


class IocSummary(BaseModel):
    path: str
    source_sha256: str
    size_bytes: int
    mcu_name: str | None = None
    mcu_part_number: str | None = None
    mcu_family: str | None = None
    mcu_package: str | None = None
    board: str | None = None
    project_name: str | None = None
    toolchain: str | None = None
    cubemx_version: str | None = None
    database_version: str | None = None
    peripherals: list[str] = Field(default_factory=list)
    pins: list[IocPin] = Field(default_factory=list)
    clock_values_hz: dict[str, int] = Field(default_factory=dict)
    entry_count: int = 0


class IocInspection(BaseModel):
    summary: IocSummary
    diagnostics: list[Diagnostic] = Field(default_factory=list)


class IocFile(BaseModel):
    path: str
    size_bytes: int


class IocListResult(BaseModel):
    root: str
    files: list[IocFile]
    truncated: bool = False


class IocPinAssignment(BaseModel):
    pin: str = Field(description="Microcontroller unit pin name, such as PA2.")
    signal: str = Field(description="CubeMX signal name, such as USART2_TX.")
    label: str | None = Field(default=None, description="Optional GPIO label.")
    locked: bool = Field(default=True, description="Lock the pin assignment in CubeMX.")


class IocVirtualPinAssignment(BaseModel):
    pin: str = Field(
        min_length=1,
        max_length=100,
        description="CubeMX virtual pin name, such as VP_FREERTOS_VS_CMSIS_V1.",
    )
    mode: str = Field(
        min_length=1,
        max_length=100,
        description="CubeMX mode value for the virtual pin, such as CMSIS_V1.",
    )
    signal: str = Field(
        min_length=1,
        max_length=100,
        description="CubeMX signal value for the virtual pin, such as FREERTOS_VS_CMSIS_V1.",
    )
    locked: bool | None = Field(
        default=None,
        description="Optional lock state. Omit to leave the current lock state unchanged.",
    )


class IocPlanRequest(BaseModel):
    path: str
    pin_assignments: list[IocPinAssignment] = Field(default_factory=list)
    virtual_pins: list[IocVirtualPinAssignment] = Field(default_factory=list)
    enabled_peripherals: list[str] = Field(default_factory=list)
    parameter_updates: dict[str, str] = Field(default_factory=dict)
    project_name: str | None = None
    toolchain: ToolchainName | None = None
    allow_debug_pin_change: bool = False


class IocPlannedChange(BaseModel):
    key: str
    before: str | None = None
    after: str
    reason: str


class IocChangePlan(BaseModel):
    plan_id: str
    path: str
    source_sha256: str
    planned_sha256: str
    changes: list[IocPlannedChange]
    unified_diff: str
    validation_status: Literal["not_run"] = "not_run"
    diagnostics: list[Diagnostic] = Field(default_factory=list)


class IocApplyRequest(BaseModel):
    plan_request: IocPlanRequest
    expected_source_sha256: str = Field(
        min_length=64,
        max_length=64,
        description="Source hash from the approved IOC change plan.",
    )
    skip_cubemx_validation: bool = Field(
        default=False,
        description="Skip CubeMX validation. The server must permit this bypass.",
    )


class IocApplyResult(BaseModel):
    plan_id: str
    path: str
    backup_path: str | None = None
    source_sha256: str
    applied_sha256: str
    changed: bool
    cubemx_validated: bool
    changed_keys: list[str] = Field(default_factory=list)


class CubeMXProcessResult(BaseModel):
    succeeded: bool
    exit_code: int | None = None
    timed_out: bool = False
    cancelled: bool = False
    duration_seconds: float
    stdout: str = ""
    stderr: str = ""
    handled_dialogs: list[str] = Field(default_factory=list)


class IocValidationResult(BaseModel):
    path: str
    valid: bool
    source_sha256: str
    roundtrip_sha256: str | None = None
    cubemx: CubeMXProcessResult
    diagnostics: list[Diagnostic] = Field(default_factory=list)


class IocCreateRequest(BaseModel):
    target_kind: Literal["board", "mcu"]
    target: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="CubeMX board or microcontroller unit identifier.",
    )
    output_directory: str
    project_name: str = Field(
        min_length=1,
        max_length=80,
        pattern=r"^[A-Za-z0-9_.-]+$",
    )
    board_mode: Literal["allmodes", "nomode"] = "allmodes"
    toolchain: ToolchainName = "STM32CubeIDE"


class IocCreateResult(BaseModel):
    succeeded: bool
    ioc_path: str
    project_path: str
    project_name: str
    target_kind: Literal["board", "mcu"]
    target: str
    board_mode: Literal["allmodes", "nomode"] | None = None
    toolchain: ToolchainName
    source_sha256: str | None = None
    validation: IocValidationResult | None = None
    cubemx: CubeMXProcessResult
    diagnostics: list[Diagnostic] = Field(default_factory=list)


class ProjectGenerationRequest(BaseModel):
    ioc_path: str
    output_directory: str
    project_name: str = Field(
        min_length=1,
        max_length=80,
        pattern=r"^[A-Za-z0-9_.-]+$",
    )
    toolchain: ToolchainName | None = Field(
        default=None,
        description=(
            "Toolchain to select. When omitted, use the IOC toolchain value. "
            "Supported generation toolchains are STM32CubeIDE and MDK-ARM variants."
        ),
    )


class ProjectGenerationResult(BaseModel):
    succeeded: bool
    output_directory: str
    project_path: str
    project_name: str
    toolchain: ToolchainName
    source_sha256: str
    validation: IocValidationResult
    cubemx: CubeMXProcessResult | None = None
    generated_files: list[str] = Field(default_factory=list)
    diagnostics: list[Diagnostic] = Field(default_factory=list)


class RegenerationPlanRequest(BaseModel):
    project_directory: str
    ioc_path: str | None = None


class ProjectFileChange(BaseModel):
    path: str
    change: Literal["added", "modified", "deleted"]
    before_sha256: str | None = None
    after_sha256: str | None = None
    before_size: int | None = None
    after_size: int | None = None
    unified_diff: str | None = None


class RegenerationPlanResult(BaseModel):
    succeeded: bool
    plan_id: str | None = None
    project_path: str
    ioc_path: str
    source_manifest_sha256: str
    planned_manifest_sha256: str | None = None
    changes: list[ProjectFileChange]
    validation: IocValidationResult | None = None
    cubemx: CubeMXProcessResult | None = None
    diagnostics: list[Diagnostic] = Field(default_factory=list)


class RegenerationApplyRequest(BaseModel):
    plan_request: RegenerationPlanRequest
    expected_plan_id: str = Field(pattern=r"^[0-9a-f]{20}$")
    expected_source_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_planned_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class RegenerationApplyResult(BaseModel):
    succeeded: bool
    changed: bool = False
    project_path: str
    plan_id: str | None = None
    source_manifest_sha256: str
    applied_manifest_sha256: str | None = None
    backup_path: str | None = None
    rolled_back: bool = False
    recovery_required: bool = False
    changes: list[ProjectFileChange] = Field(default_factory=list)
    validation: IocValidationResult | None = None
    cubemx: CubeMXProcessResult | None = None
    diagnostics: list[Diagnostic] = Field(default_factory=list)


class KeilBuildRequest(BaseModel):
    project_path: str = Field(
        description=(
            "Path to a Keil MDK-ARM project file (.uvprojx or .uvproj), "
            "or to a directory that contains one."
        )
    )
    target: str | None = Field(
        default=None,
        description="Keil target name. Omit this field to use the active target.",
    )
    rebuild: bool = Field(
        default=False,
        description="Rebuild all files when true. Build changed files when false.",
    )
    timeout_seconds: float = Field(
        default=600.0,
        gt=0,
        le=3600,
        description="Maximum time for the Keil command in seconds.",
    )


class KeilDownloadRequest(BaseModel):
    project_path: str = Field(
        description=(
            "Path to a Keil MDK-ARM project file (.uvprojx or .uvproj), "
            "or to a directory that contains one."
        )
    )
    target: str | None = Field(
        default=None,
        description="Keil target name. Omit this field to use the active target.",
    )
    timeout_seconds: float = Field(
        default=60.0,
        gt=0,
        le=600,
        description="Maximum time for the Keil command in seconds.",
    )


class KeilActionResult(BaseModel):
    succeeded: bool
    action: Literal["build", "rebuild", "download"]
    project_path: str
    target: str | None = None
    exit_code: int | None = None
    timed_out: bool = False
    duration_seconds: float
    errors: int | None = None
    warnings: int | None = None
    output: str = ""
    diagnostics: list[Diagnostic] = Field(default_factory=list)


class DebugConnectRequest(BaseModel):
    project_path: str | None = Field(
        default=None,
        description=(
            "Path to a Keil MDK-ARM project file (.uvprojx or .uvproj), its directory, "
            "or an output .axf or .elf file. The server reads the device name and "
            "symbol file from this path."
        ),
    )
    elf_path: str | None = Field(
        default=None,
        description="Optional path to an .axf or .elf file for symbol lookup.",
    )
    target: str | None = Field(
        default=None,
        description=(
            "Optional pyOCD target name, such as stm32f103rc or cortex_m. "
            "Omit this field to use the project device name when pyOCD supports it."
        ),
    )
    frequency_hz: int = Field(
        default=1_000_000,
        gt=0,
        le=50_000_000,
        description="SWD or JTAG clock frequency in Hz.",
    )
    connect_mode: Literal["halt", "under-reset", "attach", "pre-reset"] = Field(
        default="halt",
        description="How the debugger connects to the target.",
    )


class DebugControlRequest(BaseModel):
    action: Literal["halt", "resume", "step", "reset_halt", "reset_run", "wait_halt"]
    timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        le=60.0,
        description="Maximum wait time in seconds for the wait_halt action.",
    )


class DebugRegistersRequest(BaseModel):
    names: list[str] = Field(
        default_factory=list,
        description=(
            "Core register names such as pc, lr, sp, r0, and xpsr. "
            "An empty list reads the standard Cortex-M core registers."
        ),
    )


class DebugReadMemoryRequest(BaseModel):
    address: str = Field(
        description=(
            "Memory address in hexadecimal or decimal form, such as 0x20000000, "
            "or a symbol name from the project ELF file."
        )
    )
    length: int = Field(
        default=16,
        gt=0,
        le=4096,
        description="Number of bytes to read.",
    )
    width: Literal[8, 16, 32] = Field(
        default=8,
        description="Size in bits of each value in the values list.",
    )


class DebugWriteMemoryRequest(BaseModel):
    address: str = Field(
        description=(
            "Memory address in hexadecimal or decimal form, such as 0x20000000, "
            "or a symbol name from the project ELF file."
        )
    )
    data: str = Field(
        description=(
            "Data to write as hexadecimal bytes, such as '01 02 0A' or '0x01020A'. "
            "The function writes the bytes in order."
        )
    )


class DebugBreakpointRequest(BaseModel):
    location: str = Field(
        description=(
            "Function or object name from the project ELF file, or an address "
            "such as 0x08000100."
        )
    )
    type: Literal["auto", "hardware", "software"] = Field(
        default="auto",
        description="Breakpoint type. Auto selects the best available type.",
    )


class DebugBreakpoint(BaseModel):
    location: str
    address: int
    symbol: str | None = None


class DebugSessionState(BaseModel):
    connected: bool
    probe: str | None = None
    unique_id: str | None = None
    target: str | None = None
    state: Literal["running", "halted", "sleeping", "lockup", "unknown"] | None = None
    pc: int | None = None
    elf_path: str | None = None
    symbols_loaded: int = 0
    breakpoints: list[DebugBreakpoint] = Field(default_factory=list)


class DebugResult(BaseModel):
    succeeded: bool = True
    message: str = ""
    session: DebugSessionState
    registers: dict[str, int] = Field(default_factory=dict)
    memory_address: int | None = None
    memory: str = ""
    values: list[int] = Field(default_factory=list)
    diagnostics: list[Diagnostic] = Field(default_factory=list)


class DebugDisconnectResult(BaseModel):
    succeeded: bool = True
    message: str = ""
    session: DebugSessionState
