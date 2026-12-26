# STM32CubeMX MCP

English | [简体中文](README.md)

`stm32cubemx-mcp` is a local Model Context Protocol (MCP) server for
STM32CubeMX workflows. It works with any MCP client, including Codex, Claude,
ZCode, Cursor, and custom agents.

The server is the deterministic execution layer. The host agent analyzes the
datasheet and schematic. The server inspects local tools and IOC files. It
plans IOC changes, validates them with STM32CubeMX, applies them with a backup,
and generates a new STM32CubeIDE or Keil MDK-ARM project.

The server does not compile, flash, or debug firmware. It does not edit C or
C++ application code.

## Quick install prompt for an AI agent

Copy this prompt into your AI agent. The prompt installs the server and
configures the MCP client that runs the agent.

The prompt uses the repository on this machine when it is available. If the
repository is not on the machine, the agent clones it into a new
`stm32cubemx-mcp` directory under the current working directory and uses the
absolute path of that directory.

```text
Install this STM32CubeMX MCP server on this machine and configure it in the MCP client that you are running in.

Repository: https://github.com/jameszx12/stm32cubemx-mcp.git
Repository path: Use the absolute path of the local repository. If the local repository is not available, clone the repository URL into a new stm32cubemx-mcp directory under the current working directory and use that absolute path.

1. Check that Python 3.11 or newer is available. Create a virtual environment or use pipx. Install the package from the repository root with `python -m pip install .` or `pipx install .`.
2. Find the STM32CubeMX launcher. On Windows, use `STM32CubeMX.exe`. On macOS, use `Contents/MacOS/STM32CubeMX` inside `STM32CubeMX.app`. Use `CUBEMX_MCP_CUBEMX_PATH` when automatic discovery fails.
3. Find the STM32 project root directory. Set `CUBEMX_MCP_ALLOWED_ROOTS` to that directory. Use the OS path separator between multiple roots.
4. Find Keil MDK UV4 (`UV4.exe`) when it is installed. Set `CUBEMX_MCP_KEIL_PATH` when automatic discovery fails.
5. Add one MCP server entry named `stm32cubemx`. Use the absolute path of `stm32cubemx-mcp` as the command. Set the server environment with `CUBEMX_MCP_ALLOWED_ROOTS`, `CUBEMX_MCP_CUBEMX_PATH`, `CUBEMX_MCP_KEIL_PATH`, and `CUBEMX_MCP_CUBEMX_TIMEOUT_SECONDS=240`.
6. Reload or restart the MCP client. Call `cubemx_environment`. Report the operating system, CubeMX path and version, Keil path and version, allowed roots, and diagnostics.
7. Do not change any IOC file during this installation step.
```

## Current tools

Tool | Purpose | File effect
--- | --- | ---
`cubemx_environment` | Find STM32CubeMX, STM32CubeIDE, Keil MDK UV4, CMake, and Ninja. | Read-only
`cubemx_inspect_ioc` | Read MCU, project, peripheral, pin, clock, and version data. | Read-only
`cubemx_plan_ioc_changes` | Preview pin, virtual pin, peripheral, parameter, and project changes. | Read-only
`cubemx_apply_ioc_changes` | Validate and apply an approved IOC plan. | Creates a backup, then replaces one IOC file
`cubemx_validate_ioc` | Load and save an IOC copy with CubeMX. | Source file remains unchanged
`cubemx_create_ioc` | Create and validate one IOC file for a board or MCU. | Creates one new directory
`cubemx_generate_project` | Generate a new STM32CubeIDE or MDK-ARM project. | Creates one new output directory
`cubemx_plan_regeneration` | Regenerate a temporary copy of an existing project. | Source project remains unchanged
`cubemx_apply_regeneration` | Apply an approved regeneration plan. | Backs up and updates changed project files
`cubemx_build_project` | Build or rebuild one MDK-ARM project with the local Keil UV4 command line. | Updates the project build output
`cubemx_download_project` | Download the compiled MDK-ARM project to the target board with Keil UV4. | Writes to the Flash of the target board
`cubemx_debug_connect` | Connect a debug probe, target, and project symbol file with pyOCD. | Opens a debug session
`cubemx_debug_disconnect` | Close the active debug session. | Closes the debug session
`cubemx_debug_control` | Halt, resume, step, or reset the target, or wait for a halt. | Changes the target state
`cubemx_debug_registers` | Read core registers from the halted target. | Read-only
`cubemx_debug_read_memory` | Read target memory with an address or symbol name. | Read-only
`cubemx_debug_write_memory` | Write hexadecimal bytes to target memory. | Writes target memory
`cubemx_debug_set_breakpoint` | Set a breakpoint at a symbol name or address. | Uses target breakpoint resources
`cubemx_debug_clear_breakpoint` | Clear one breakpoint. | Frees target breakpoint resources

## Reuse and compatibility

Check these items before you use the server on another machine.

Item | Compatibility
--- | ---
Python | Python 3.11 or newer. Windows, macOS, and Linux are supported by the package.
STM32CubeMX | The server uses the CubeMX command-line interface (CLI). It is tested with STM32CubeMX 6.18.0 on Windows. Other 6.x versions work when they support the commands `config load`, `config saveas`, `project path`, `project toolchain`, `project generate`, `load`, and `loadboard`. Set `CUBEMX_MCP_CUBEMX_PATH` when automatic discovery fails.
Firmware packages | Install the STM32Cube firmware package for the target MCU family in CubeMX. CubeMX uses this package to generate the HAL and middleware files.
Keil MDK-ARM | Project generation accepts `MDK-ARM` or `MDK-ARM V<version>`, such as `MDK-ARM V5.32` or `MDK-ARM V5.39`. The generated `.uvprojx` or `.uvproj` file opens in Keil MDK 5. The project must use a device pack and compiler that match the target MCU and the CubeMX firmware package. The server can compile and download MDK-ARM projects with the local Keil UV4 command line. A download requires a connected debug probe and a configured flash algorithm.
STM32CubeIDE | Project generation and project validation support STM32CubeIDE. The server does not build CubeIDE projects.
Other Keil versions | Keil MDK 5 versions with a compatible device pack can open the generated project. Select the installed toolchain version in the plan request, or use the toolchain from the source IOC file.
Windows features | Keil discovery and automatic confirmation of the known CubeMX warning dialog use Windows APIs. Other operating systems use explicit paths and the standard timeout.
macOS and Linux | Set `CUBEMX_MCP_CUBEMX_PATH` to the CubeMX launcher. Set `CUBEMX_MCP_KEIL_PATH` when Keil is installed in a nonstandard directory.

### CubeMX version and FreeRTOS notes

CubeMX IOC keys and middleware parameters can change between CubeMX versions.
Use `cubemx_inspect_ioc` before you edit an existing IOC file. Do not copy raw
middleware parameters between different CubeMX versions without validation.

Use `virtual_pins` for middleware and RTOS mode selection. The server adds the
virtual pin to `Mcu.PinN`, sets `<pin>.Mode` and `<pin>.Signal`, and updates
`Mcu.PinsNb`. Do not put `FREERTOS.API` in `parameter_updates`. CubeMX removes
that key during a round-trip save. The virtual pin selects the API.

Tested FreeRTOS example for STM32F103C8T6 with CMSIS_V1:

```json
{
  "enabled_peripherals": ["FREERTOS"],
  "virtual_pins": [
    {
      "pin": "VP_FREERTOS_VS_CMSIS_V1",
      "mode": "CMSIS_V1",
      "signal": "FREERTOS_VS_CMSIS_V1"
    }
  ],
  "parameter_updates": {
    "FREERTOS.FootprintOK": "true",
    "FREERTOS.IPParameters": "Tasks01,FootprintOK",
    "FREERTOS.Tasks01": "LED,0,128,StartLed,Default,NULL,Dynamic,NULL,NULL"
  }
}
```

For CMSIS_V2, use `VP_FREERTOS_VS_CMSIS_V2`, mode `CMSIS_V2`, and signal
`FREERTOS_VS_CMSIS_V2`. The `FREERTOS.Tasks01` field order is:

```text
name,priority,stack_words,entry_function,code_generation,parameters,allocation,buffer,control_block
```

The priority value is numeric. It is API-dependent:

API | Priority values
--- | ---
CMSIS_V1 | `-3` Idle, `-2` Low, `-1` BelowNormal, `0` Normal, `1` AboveNormal, `2` High, `3` Realtime
CMSIS_V2 | `1` Idle, `8` Low, `16` BelowNormal, `24` Normal, `32` AboveNormal, `40` High, `48` Realtime

Some CubeMX and firmware-pack combinations generate an empty `SysTick_Handler`
for FreeRTOS projects. One observed pair is CubeMX 6.18.0 with
STM32Cube FW_F1 V1.8.7. The server checks the generated code after generation.
It reports `generation.freertos_tick_handler_missing` and does not publish the
output directory. Use a newer CubeMX or firmware pack, or correct the generated
`SysTick_Handler` in the project after generation. The handler must call the
FreeRTOS tick function, such as `osSystickHandler()`. When SysTick is also the
HAL time base, call `HAL_IncTick()` too.

## Install for any MCP client

Requirements:

- Python 3.11 or newer.
- STM32CubeMX with the target MCU firmware package installed.
- An MCP client that can start a stdio server.
- Keil MDK 5 or STM32CubeIDE only when you open or build generated projects.

Install from the repository root:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install .
```

Or install the command with pipx:

```powershell
py -m pip install --user pipx
py -m pipx ensurepath
py -m pipx install .
```

Confirm the executable:

```powershell
Get-Command stm32cubemx-mcp
```

On macOS or Linux:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install .
which stm32cubemx-mcp
```

Add one server entry to your MCP client configuration. The JSON shape below is
common for MCP clients. Some clients use a different file location or key name.
Use the format of your client.

```json
{
  "mcpServers": {
    "stm32cubemx": {
      "command": "C:\\Users\\you\\AppData\\Roaming\\Python\\Python311\\Scripts\\stm32cubemx-mcp.exe",
      "args": [],
      "env": {
        "CUBEMX_MCP_ALLOWED_ROOTS": "D:\\stm32-projects",
        "CUBEMX_MCP_CUBEMX_PATH": "D:\\STM32CubeMX\\STM32CubeMX.exe",
        "CUBEMX_MCP_KEIL_PATH": "E:\\Keil_v5\\UV4\\UV4.exe",
        "CUBEMX_MCP_CUBEMX_TIMEOUT_SECONDS": "240"
      }
    }
  }
}
```

Use an absolute path for `command`. On macOS or Linux, set `command` to the
absolute path from `which stm32cubemx-mcp`. Set `CUBEMX_MCP_ALLOWED_ROOTS` to
the STM32 project directory. The server permits only paths below an allowed
root. The server does not write to stdout except for MCP protocol messages.

Reload or restart the MCP client after you change the configuration. Call
`cubemx_environment` and confirm the reported paths, versions, and allowed
roots.

## Configuration

Environment variable | Purpose
--- | ---
`CUBEMX_MCP_ALLOWED_ROOTS` | OS-path-separated project roots the server can read or change. Defaults to the server working directory.
`CUBEMX_MCP_CUBEMX_PATH` | Explicit STM32CubeMX launcher path.
`CUBEMX_MCP_KEIL_PATH` | Explicit Keil MDK UV4 path, such as `E:\Keil_v5\UV4\UV4.exe`.
`CUBEMX_MCP_MAX_IOC_BYTES` | Maximum IOC file size. Defaults to 5 MiB.
`CUBEMX_MCP_MAX_PROJECT_FILES` | Maximum project file count for regeneration checks. Defaults to 20000.
`CUBEMX_MCP_MAX_PROJECT_BYTES` | Maximum project size for regeneration checks. Defaults to 500 MiB.
`CUBEMX_MCP_CUBEMX_TIMEOUT_SECONDS` | Maximum time for one CubeMX operation. Defaults to 120 seconds.
`CUBEMX_MCP_ALLOW_UNVALIDATED_APPLY` | Permit an explicit IOC validation bypass. Defaults to false.
`CUBEMX_MCP_AUTO_CONFIRM_DIALOGS` | Confirm known safe CubeMX warning dialogs on Windows. Defaults to true.

## Typical workflow

1. Call `cubemx_environment` and confirm CubeMX, Keil, and allowed roots.
2. Call `cubemx_inspect_ioc` for an existing IOC file, or `cubemx_create_ioc`
   for a new IOC file.
3. Call `cubemx_plan_ioc_changes`. Review the changed keys, text difference,
   diagnostics, and source SHA-256 hash.
4. After approval, call `cubemx_apply_ioc_changes` with the same request and
   the source hash. The server validates the staged IOC with CubeMX, creates a
   backup, and replaces the source file.
5. Call `cubemx_generate_project` with a new output directory and the target
   toolchain. Use `STM32CubeIDE` or your Keil version, such as `MDK-ARM V5.32`.
6. For an MDK-ARM project, call `cubemx_build_project` to compile it, then call
   `cubemx_download_project` to download it. Confirm that a debug probe such as
   ST-Link is connected before the download. For a STM32CubeIDE project, build and
   flash it in STM32CubeIDE.

### Plan example with GPIO and virtual pin

```json
{
  "request": {
    "path": "D:\\stm32-projects\\app\\app.ioc",
    "pin_assignments": [
      {
        "pin": "PC13-TAMPER-RTC",
        "signal": "GPIO_Output",
        "label": "LED_PC13",
        "locked": true
      }
    ],
    "virtual_pins": [
      {
        "pin": "VP_FREERTOS_VS_CMSIS_V1",
        "mode": "CMSIS_V1",
        "signal": "FREERTOS_VS_CMSIS_V1"
      }
    ],
    "enabled_peripherals": ["FREERTOS"],
    "parameter_updates": {
      "FREERTOS.FootprintOK": "true",
      "FREERTOS.IPParameters": "Tasks01,FootprintOK",
      "FREERTOS.Tasks01": "LED,0,128,StartLed,Default,NULL,Dynamic,NULL,NULL"
    }
  }
}
```

Use the exact pin name from `cubemx_inspect_ioc`. Some CubeMX versions use
canonical pin names such as `PC13-TAMPER-RTC` instead of `PC13`. Use
`allow_debug_pin_change: true` only when a signal must use a Serial Wire Debug
pin.

### Generate a Keil MDK-ARM project

```json
{
  "request": {
    "ioc_path": "D:\\stm32-projects\\app\\app.ioc",
    "output_directory": "D:\\stm32-projects\\app\\generated",
    "project_name": "app",
    "toolchain": "MDK-ARM V5.32"
  }
}
```

The tool validates the IOC with CubeMX, generates into a temporary directory,
and checks the generated project files. For MDK-ARM, it finds the `.uvprojx`
or `.uvproj` file and validates required source files. It publishes the output
directory only after these checks pass. Set `toolchain` to the Keil MDK version
that you use, for example `MDK-ARM V5.39`. When `toolchain` is omitted, the
server uses the toolchain value from the IOC file.

The generated project can be nested below the output directory. Use the
`project_path` field from the result to locate the project root.

### Regeneration

Use `cubemx_plan_regeneration` to preview changes for an existing project. It
does not change the source project. Review the result, then call
`cubemx_apply_regeneration` with the same plan request, `plan_id`,
`source_manifest_sha256`, and `planned_manifest_sha256`.

The apply tool creates a backup below `.cubemx-mcp-regeneration/backup-*`.
Close editors and stop builds before you apply a plan. If the result contains
`recovery_required=true`, review the backup before another apply. Do not delete
the backup to clear a stale lock.

### Debug a Keil MDK-ARM project

The debug tools need pyOCD. Install the debug dependency (`uv pip install pyocd`
or `pip install "stm32cubemx-mcp[debug]"`) and restart the MCP server. Connect an
ST-Link or another probe that pyOCD supports.

Typical flow:

1. Call `cubemx_debug_connect` with `project_path` set to the Keil project file. The
   tool reads `<Device>` and the output path, and it loads symbols from the `.axf`
   or `.elf` file. When the device name is not in the pyOCD target list, the tool
   uses the generic `cortex_m` target and returns a `debug.generic_target`
   diagnostic. Set `target` to select a target type, such as `stm32f103rc`.
2. Call `cubemx_debug_set_breakpoint` with `location` set to a function name (such
   as `main`) or an address.
3. Call `cubemx_debug_control` with `action` set to `resume`, then to `wait_halt`.
4. After the target halts, call `cubemx_debug_registers` or `cubemx_debug_read_memory`,
   or use the symbol name as the address to read a variable. Call
   `cubemx_debug_control` with `step` to execute one instruction.
5. Call `cubemx_debug_disconnect` when the session ends.

Register reads, memory access, and stepping need a halted target. The debug tools
do not replace the source-level debug interface of Keil.

## Diagnostics and safety

- Plan and apply use SHA-256 checks. Apply stops when the source file changed
  after the plan.
- Failed tool calls return the original error text, such as a missing path,
  invalid IOC key, or CubeMX validation message.
- The server stops the CubeMX process when the MCP client cancels a call or
  when the timeout expires. It removes the temporary staging directory.
- On Windows, the server confirms the known `Warning: Code Generation` dialog
  about the HAL time base and SysTick. It reports a
  `cubemx.dialog_auto_confirmed` warning. Set
  `CUBEMX_MCP_AUTO_CONFIRM_DIALOGS=false` to disable this behavior.
- The server checks generated FreeRTOS projects. It reports
  `generation.freertos_tick_handler_missing`,
  `generation.freertos_task_function_missing`,
  `generation.freertos_task_creation_missing`, or
  `generation.freertos_kernel_start_missing` as an error. It reports a missing
  `HAL_IncTick()` call as `generation.hal_tick_handler_missing` warning.
- The server rejects `Mcu.PinN`, `Mcu.IPN`, pin `.Signal`, `.GPIO_Label`, and
  `.Locked` keys in `parameter_updates`. Use `pin_assignments`, `virtual_pins`,
  or `enabled_peripherals` for these changes.
- By default, the server validates every IOC change with CubeMX. Do not enable
  `CUBEMX_MCP_ALLOW_UNVALIDATED_APPLY` for normal work.

## Troubleshooting

Problem | Action
--- | ---
`cubemx.not_found` | Set `CUBEMX_MCP_CUBEMX_PATH` to `STM32CubeMX.exe` on Windows or to `Contents/MacOS/STM32CubeMX` on macOS.
`keil.not_found` | Set `CUBEMX_MCP_KEIL_PATH` to `UV4.exe`. Project generation does not require Keil.
Path is outside allowed roots | Add the project root to `CUBEMX_MCP_ALLOWED_ROOTS`. Use `;` on Windows and `:` on macOS and Linux.
CubeMX operation times out | Increase `CUBEMX_MCP_CUBEMX_TIMEOUT_SECONDS`. Check for an open CubeMX dialog or a large firmware package.
`ioc.roundtrip_mismatch` | The CubeMX version did not preserve a key. Use structured fields, check the key name with `cubemx_inspect_ioc`, and test the change on a copy.
`generation.freertos_tick_handler_missing` | Use a newer CubeMX or firmware pack. You can also add the FreeRTOS tick call and `HAL_IncTick()` to `SysTick_Handler` in the generated project.
Generated project opens with missing device or source files | Install the matching STM32Cube firmware package in CubeMX and the matching device pack in Keil or STM32CubeIDE.

## Development

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
ruff check src tests
ruff format --check src tests
pytest -m "not integration"
```

The integration test requires a local STM32CubeMX installation:

```powershell
pytest -m integration
```

Run the stdio server manually:

```powershell
stm32cubemx-mcp
```

The server waits for MCP messages on standard input. Use `Ctrl+C` to stop it.
Do not use a manual server start as the MCP connection test.

## License

MIT. See [LICENSE](LICENSE).
