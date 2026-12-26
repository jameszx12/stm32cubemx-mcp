from __future__ import annotations

from collections.abc import Callable
from functools import partial
from threading import Event
from typing import TypeVar

import anyio.to_thread
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from stm32cubemx_mcp.apply import apply_ioc_changes
from stm32cubemx_mcp.creation import create_ioc
from stm32cubemx_mcp.cubemx import (
    reset_cancel_event,
    set_cancel_event,
    validate_ioc_file,
)
from stm32cubemx_mcp.debug import (
    clear_breakpoint,
    connect_debug,
    control_target,
    disconnect_debug,
    read_memory,
    read_registers,
    set_breakpoint,
    write_memory,
)
from stm32cubemx_mcp.discovery import discover_environment
from stm32cubemx_mcp.generation import generate_project
from stm32cubemx_mcp.ioc import inspect_ioc
from stm32cubemx_mcp.keil import build_project, download_project
from stm32cubemx_mcp.models import (
    DebugBreakpointRequest,
    DebugConnectRequest,
    DebugControlRequest,
    DebugDisconnectResult,
    DebugReadMemoryRequest,
    DebugRegistersRequest,
    DebugResult,
    DebugWriteMemoryRequest,
    EnvironmentReport,
    IocApplyRequest,
    IocApplyResult,
    IocChangePlan,
    IocCreateRequest,
    IocCreateResult,
    IocInspection,
    IocPlanRequest,
    IocValidationResult,
    KeilActionResult,
    KeilBuildRequest,
    KeilDownloadRequest,
    ProjectGenerationRequest,
    ProjectGenerationResult,
    RegenerationApplyRequest,
    RegenerationApplyResult,
    RegenerationPlanRequest,
    RegenerationPlanResult,
)
from stm32cubemx_mcp.planning import plan_ioc_changes
from stm32cubemx_mcp.regeneration import plan_project_regeneration
from stm32cubemx_mcp.regeneration_apply import apply_project_regeneration
from stm32cubemx_mcp.settings import Settings

_T = TypeVar("_T")

mcp = MCPServer(
    "stm32cubemx",
    instructions=(
        "Use this server as the deterministic STM32CubeMX execution layer. "
        "Analyze the datasheet and schematic in the host agent. "
        "Call cubemx_environment first. "
        "Inspect the IOC state before you plan a change. "
        "Plan IOC changes before you apply them. "
        "Use virtual_pins for middleware and RTOS pins. "
        "Read each tool error and diagnostic before you retry. "
        "Do not report build or flash success from generation results. "
        "Use cubemx_build_project to compile an MDK-ARM project. "
        "Use cubemx_download_project to download a compiled MDK-ARM project. "
        "Confirm that a debug probe is connected before you call cubemx_download_project. "
        "Report download success only when the tool result succeeded field is true. "
        "Use cubemx_debug_connect to open a pyOCD debug session. "
        "Call cubemx_debug_control before you read registers or memory. "
        "Call cubemx_debug_disconnect when the debug session ends."
    ),
)


def _settings() -> Settings:
    return Settings.from_env()


async def _run_tool(function: Callable[..., _T], *args: object) -> _T:
    """Run one blocking tool in a worker thread and report expected failures."""
    cancel_event = Event()
    token = set_cancel_event(cancel_event)
    try:
        try:
            return await anyio.to_thread.run_sync(
                partial(function, *args),
                abandon_on_cancel=True,
            )
        except ToolError:
            raise
        except Exception as exc:
            message = str(exc) or type(exc).__name__
            raise ToolError(f"{type(exc).__name__}: {message}") from exc
        except BaseException:
            cancel_event.set()
            raise
    finally:
        reset_cancel_event(token)


@mcp.tool()
async def cubemx_environment() -> EnvironmentReport:
    """Discover local STM32CubeMX, STM32CubeIDE, CMake, and related runtime state."""
    return await _run_tool(discover_environment, _settings())


@mcp.tool()
async def cubemx_inspect_ioc(path: str) -> IocInspection:
    """Inspect one IOC file and return project, microcontroller, pin, and clock data."""
    return await _run_tool(inspect_ioc, path, _settings())


@mcp.tool()
async def cubemx_plan_ioc_changes(request: IocPlanRequest) -> IocChangePlan:
    """Plan pin, virtual pin, peripheral, parameter, and project changes. No file changes."""
    return await _run_tool(plan_ioc_changes, request, _settings())


@mcp.tool()
async def cubemx_apply_ioc_changes(request: IocApplyRequest) -> IocApplyResult:
    """Apply an approved IOC plan. Create a backup and replace the source file."""
    return await _run_tool(apply_ioc_changes, request, _settings())


@mcp.tool()
async def cubemx_validate_ioc(path: str) -> IocValidationResult:
    """Load and save an IOC copy with STM32CubeMX. Do not change the source file."""
    return await _run_tool(validate_ioc_file, path, _settings())


@mcp.tool()
async def cubemx_create_ioc(request: IocCreateRequest) -> IocCreateResult:
    """Create and validate one IOC file for a board or microcontroller in a new directory."""
    return await _run_tool(create_ioc, request, _settings())


@mcp.tool()
async def cubemx_generate_project(request: ProjectGenerationRequest) -> ProjectGenerationResult:
    """Generate one new STM32CubeIDE or MDK-ARM project in a new output directory."""
    return await _run_tool(generate_project, request, _settings())


@mcp.tool()
async def cubemx_plan_regeneration(
    request: RegenerationPlanRequest,
) -> RegenerationPlanResult:
    """Regenerate a temporary project copy. Return a read-only file change plan."""
    return await _run_tool(plan_project_regeneration, request, _settings())


@mcp.tool()
async def cubemx_apply_regeneration(request: RegenerationApplyRequest) -> RegenerationApplyResult:
    """Apply an approved regeneration plan to an existing project with file backups."""
    return await _run_tool(apply_project_regeneration, request, _settings())


@mcp.tool()
async def cubemx_build_project(request: KeilBuildRequest) -> KeilActionResult:
    """Build or rebuild one Keil MDK-ARM project with the local UV4 command line."""
    return await _run_tool(build_project, request, _settings())


@mcp.tool()
async def cubemx_download_project(request: KeilDownloadRequest) -> KeilActionResult:
    """Download the compiled application of one Keil MDK-ARM project to the target."""
    return await _run_tool(download_project, request, _settings())


@mcp.tool()
async def cubemx_debug_connect(request: DebugConnectRequest) -> DebugResult:
    """Open a pyOCD debug session with an optional Keil project and symbol file."""
    return await _run_tool(connect_debug, request, _settings())


@mcp.tool()
async def cubemx_debug_disconnect() -> DebugDisconnectResult:
    """Close the active pyOCD debug session."""
    return await _run_tool(disconnect_debug)


@mcp.tool()
async def cubemx_debug_control(request: DebugControlRequest) -> DebugResult:
    """Halt, resume, step, reset, or wait for a halt on the debug target."""
    return await _run_tool(control_target, request)


@mcp.tool()
async def cubemx_debug_registers(request: DebugRegistersRequest) -> DebugResult:
    """Read core registers from the halted debug target."""
    return await _run_tool(read_registers, request)


@mcp.tool()
async def cubemx_debug_read_memory(request: DebugReadMemoryRequest) -> DebugResult:
    """Read bytes from the memory of the halted debug target."""
    return await _run_tool(read_memory, request)


@mcp.tool()
async def cubemx_debug_write_memory(request: DebugWriteMemoryRequest) -> DebugResult:
    """Write hexadecimal bytes to the memory of the halted debug target."""
    return await _run_tool(write_memory, request)


@mcp.tool()
async def cubemx_debug_set_breakpoint(request: DebugBreakpointRequest) -> DebugResult:
    """Set one breakpoint at a symbol name or address on the debug target."""
    return await _run_tool(set_breakpoint, request)


@mcp.tool()
async def cubemx_debug_clear_breakpoint(request: DebugBreakpointRequest) -> DebugResult:
    """Clear one breakpoint at a symbol name or address on the debug target."""
    return await _run_tool(clear_breakpoint, request)


def main() -> None:
    """Run the local stdio MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
