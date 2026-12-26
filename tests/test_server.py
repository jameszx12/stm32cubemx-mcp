from pathlib import Path

import pytest
from mcp import Client

from stm32cubemx_mcp.server import mcp

FIXTURE = Path(__file__).parent / "fixtures" / "nucleo_f401re.ioc"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_environment_tool_returns_structured_output() -> None:
    async with Client(mcp, raise_exceptions=True) as client:
        tool_list = await client.list_tools()
        result = await client.call_tool("cubemx_environment", {})

    tool_names = {tool.name for tool in tool_list.tools}
    assert "cubemx_environment" in tool_names
    assert "cubemx_list_ioc" not in tool_names
    assert len(tool_names) == 19
    assert "cubemx_inspect_ioc" in tool_names
    assert "cubemx_plan_ioc_changes" in tool_names
    assert "cubemx_apply_ioc_changes" in tool_names
    assert "cubemx_validate_ioc" in tool_names
    assert "cubemx_create_ioc" in tool_names
    assert "cubemx_generate_project" in tool_names
    assert "cubemx_plan_regeneration" in tool_names
    assert "cubemx_apply_regeneration" in tool_names
    assert "cubemx_build_project" in tool_names
    assert "cubemx_download_project" in tool_names
    assert "cubemx_debug_connect" in tool_names
    assert "cubemx_debug_disconnect" in tool_names
    assert "cubemx_debug_control" in tool_names
    assert "cubemx_debug_registers" in tool_names
    assert "cubemx_debug_read_memory" in tool_names
    assert "cubemx_debug_write_memory" in tool_names
    assert "cubemx_debug_set_breakpoint" in tool_names
    assert "cubemx_debug_clear_breakpoint" in tool_names
    assert not result.is_error
    assert result.structured_content is not None
    assert "operating_system" in result.structured_content
    assert "allowed_roots" in result.structured_content


@pytest.mark.anyio
async def test_tool_failure_returns_the_original_error_message() -> None:
    async with Client(mcp) as client:
        result = await client.call_tool(
            "cubemx_plan_ioc_changes",
            {
                "request": {
                    "path": str(FIXTURE),
                    "parameter_updates": {"Mcu.Pin0": "PB0"},
                }
            },
        )

    assert result.is_error
    text = "".join(getattr(item, "text", "") for item in result.content)
    assert "ValueError" in text
    assert "structured pin or peripheral" in text
    assert "Mcu.Pin0" in text
