# STM32CubeMX MCP

[English](README.en.md) | 简体中文

`stm32cubemx-mcp` 是一个面向 STM32CubeMX 工作流的本地模型上下文协议（MCP）服务。
它适用于任何 MCP 客户端，包括 Codex、Claude、ZCode、Cursor 和自定义智能体。

这个服务是确定性的执行层。主机智能体负责分析数据手册和原理图。服务负责检查本地工具
和 IOC 文件。服务负责规划 IOC 修改、用 STM32CubeMX 验证修改、在备份后应用修改，并
生成新的 STM32CubeIDE 或 Keil MDK-ARM 工程。

服务不编译、不烧录、不调试固件。服务不修改 C 或 C++ 应用代码。

## 用 AI 智能体一键安装

把下面这段提示词复制给你的 AI 智能体。智能体会安装本服务，并配置它当前运行的 MCP 客户端。

提示词使用本机上已有的仓库。如果本机还没有仓库，智能体会把仓库克隆到当前工作目录下的 `stm32cubemx-mcp` 目录，并使用该目录的绝对路径。

```text
请在这台电脑上安装这个 STM32CubeMX MCP 服务，并在你当前运行的 MCP 客户端中配置它。

仓库地址：https://github.com/jameszx12/stm32cubemx-mcp.git
仓库路径：使用本机仓库的绝对路径。如果本机没有仓库，请从上面的仓库地址克隆到当前工作目录下的 stm32cubemx-mcp 目录，并使用该目录的绝对路径。

1. 检查 Python 3.11 或更高版本是否可用。创建虚拟环境或使用 pipx。在仓库根目录执行 `python -m pip install .` 或 `pipx install .` 安装本包。
2. 找到 STM32CubeMX 启动程序。Windows 使用 `STM32CubeMX.exe`。macOS 使用 `STM32CubeMX.app` 内的 `Contents/MacOS/STM32CubeMX`。自动发现失败时设置 `CUBEMX_MCP_CUBEMX_PATH`。
3. 找到 STM32 工程根目录。把 `CUBEMX_MCP_ALLOWED_ROOTS` 设置为该目录。多个根目录使用操作系统路径分隔符。
4. 如果安装了 Keil MDK，找到 `UV4.exe`。自动发现失败时设置 `CUBEMX_MCP_KEIL_PATH`。
5. 添加一个名为 `stm32cubemx` 的 MCP 服务配置。命令使用 `stm32cubemx-mcp` 的绝对路径。在服务环境变量中设置 `CUBEMX_MCP_ALLOWED_ROOTS`、`CUBEMX_MCP_CUBEMX_PATH`、`CUBEMX_MCP_KEIL_PATH` 和 `CUBEMX_MCP_CUBEMX_TIMEOUT_SECONDS=240`。
6. 重新加载或重启 MCP 客户端。调用 `cubemx_environment`。报告操作系统、CubeMX 路径和版本、Keil 路径和版本、允许的根目录以及诊断信息。
7. 在安装过程中不要修改任何 IOC 文件。
```

## 当前工具

工具 | 用途 | 文件影响
--- | --- | ---
`cubemx_environment` | 查找 STM32CubeMX、STM32CubeIDE、Keil MDK UV4、CMake 和 Ninja。 | 只读
`cubemx_inspect_ioc` | 读取 MCU、工程、外设、引脚、时钟和版本信息。 | 只读
`cubemx_plan_ioc_changes` | 预览引脚、虚拟引脚、外设、参数和工程修改。 | 只读
`cubemx_apply_ioc_changes` | 验证并应用已批准的 IOC 修改计划。 | 创建备份，然后替换一个 IOC 文件
`cubemx_validate_ioc` | 用 CubeMX 加载并保存一个 IOC 副本。 | 源文件不变
`cubemx_create_ioc` | 为开发板或 MCU 创建并验证一个 IOC 文件。 | 创建一个新目录
`cubemx_generate_project` | 生成新的 STM32CubeIDE 或 MDK-ARM 工程。 | 创建一个新输出目录
`cubemx_plan_regeneration` | 重新生成已有工程的临时副本。 | 源工程不变
`cubemx_apply_regeneration` | 应用已批准的重新生成计划。 | 备份并更新发生变化的工程文件
`cubemx_build_project` | 用本地 Keil UV4 命令行构建或重新构建一个 MDK-ARM 工程。 | 更新工程的构建输出
`cubemx_download_project` | 用 Keil UV4 把已编译的 MDK-ARM 工程下载到目标板。 | 写入目标板 Flash
`cubemx_debug_connect` | 用 pyOCD 连接调试器、目标芯片和工程符号文件。 | 打开一个调试会话
`cubemx_debug_disconnect` | 关闭当前调试会话。 | 关闭调试会话
`cubemx_debug_control` | 暂停、继续、单步、复位目标，或等待目标暂停。 | 改变目标运行状态
`cubemx_debug_registers` | 读取已暂停目标的核心寄存器。 | 只读
`cubemx_debug_read_memory` | 读取已暂停目标的内存，支持地址或符号名。 | 只读
`cubemx_debug_write_memory` | 向已暂停目标的内存写入十六进制字节。 | 写入目标内存
`cubemx_debug_set_breakpoint` | 在符号名或地址处设置断点。 | 写入目标断点资源
`cubemx_debug_clear_breakpoint` | 清除一个断点。 | 释放目标断点资源

## 复用与兼容性

在另一台电脑上使用本服务前，请检查以下项目。

项目 | 兼容性
--- | ---
Python | 需要 Python 3.11 或更高版本。软件包支持 Windows、macOS 和 Linux。
STM32CubeMX | 服务使用 CubeMX 命令行接口（CLI）。已在 Windows 上的 STM32CubeMX 6.18.0 中测试。其他 6.x 版本在支持 `config load`、`config saveas`、`project path`、`project toolchain`、`project generate`、`load` 和 `loadboard` 命令时可以工作。自动发现失败时设置 `CUBEMX_MCP_CUBEMX_PATH`。
固件包 | 在 CubeMX 中为目标 MCU 系列安装 STM32Cube 固件包。CubeMX 使用固件包生成 HAL 和中间件文件。
Keil MDK-ARM | 工程生成接受 `MDK-ARM` 或 `MDK-ARM V<版本>`，例如 `MDK-ARM V5.32` 或 `MDK-ARM V5.39`。生成的 `.uvprojx` 或 `.uvproj` 文件可在 Keil MDK 5 中打开。工程必须使用与目标 MCU 和 CubeMX 固件包匹配的设备包与编译器。服务可以用本地 Keil UV4 命令行编译和下载 MDK-ARM 工程。下载需要已连接的调试器和已配置的下载算法。
STM32CubeIDE | 工程生成和工程验证支持 STM32CubeIDE。服务不构建 CubeIDE 工程。
其他 Keil 版本 | 使用兼容设备包的 Keil MDK 5 版本可以打开生成的工程。在修改计划请求中填写已安装工具链的版本，或沿用源 IOC 文件中的工具链。
Windows 特性 | Keil 自动发现和已知 CubeMX 警告对话框的自动确认使用 Windows API。其他操作系统使用显式路径和标准超时机制。
macOS 和 Linux | 把 `CUBEMX_MCP_CUBEMX_PATH` 设置为 CubeMX 启动程序。Keil 安装在非标准目录时设置 `CUBEMX_MCP_KEIL_PATH`。

### CubeMX 版本与 FreeRTOS 说明

CubeMX 的 IOC 键和中间件参数可能随 CubeMX 版本变化。修改已有 IOC 文件前，请先调用
`cubemx_inspect_ioc`。不要在不同 CubeMX 版本之间直接复制原始中间件参数。复制前必须先
验证。

使用 `virtual_pins` 设置中间件和 RTOS 模式。服务把虚拟引脚加入 `Mcu.PinN`，写入
`<pin>.Mode` 和 `<pin>.Signal`，并更新 `Mcu.PinsNb`。不要在 `parameter_updates` 中写入
`FREERTOS.API`。CubeMX 在往返保存时会删除该键。由虚拟引脚选择 API。

在 STM32F103C8T6 和 CMSIS_V1 上测试过的 FreeRTOS 示例：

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

CMSIS_V2 使用 `VP_FREERTOS_VS_CMSIS_V2`、模式 `CMSIS_V2` 和信号
`FREERTOS_VS_CMSIS_V2`。`FREERTOS.Tasks01` 的字段顺序是：

```text
name,priority,stack_words,entry_function,code_generation,parameters,allocation,buffer,control_block
```

优先级使用数值，并取决于 API：

API | 优先级数值
--- | ---
CMSIS_V1 | `-3` Idle，`-2` Low，`-1` BelowNormal，`0` Normal，`1` AboveNormal，`2` High，`3` Realtime
CMSIS_V2 | `1` Idle，`8` Low，`16` BelowNormal，`24` Normal，`32` AboveNormal，`40` High，`48` Realtime

某些 CubeMX 和固件包组合会为 FreeRTOS 工程生成空的 `SysTick_Handler`。已观察到的一个组合
是 CubeMX 6.18.0 与 STM32Cube FW_F1 V1.8.7。服务在生成后检查生成的代码。服务报告
`generation.freertos_tick_handler_missing`，并且不发布输出目录。请使用更新的 CubeMX
或固件包，或者在生成后修正工程的 `SysTick_Handler`。该中断处理函数必须调用 FreeRTOS
节拍函数，例如 `osSystickHandler()`。当 SysTick 同时作为 HAL 时基时，还必须调用
`HAL_IncTick()`。

## 为任意 MCP 客户端安装

前置条件：

- Python 3.11 或更高版本。
- 已安装 STM32CubeMX，并已安装目标 MCU 的固件包。
- 支持启动标准输入输出（stdio）服务的 MCP 客户端。
- 仅在打开或构建生成的工程时，需要 Keil MDK 5 或 STM32CubeIDE。

在仓库根目录执行安装命令：

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install .
```

也可以使用 pipx 安装命令：

```powershell
py -m pip install --user pipx
py -m pipx ensurepath
py -m pipx install .
```

确认可执行文件：

```powershell
Get-Command stm32cubemx-mcp
```

在 macOS 或 Linux 上：

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install .
which stm32cubemx-mcp
```

在 MCP 客户端配置中添加一个服务条目。下面的 JSON 结构是多数 MCP 客户端常用的格式。
有些客户端使用不同的文件位置或键名。请使用你所在客户端的格式。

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

`command` 使用绝对路径。在 macOS 或 Linux 上，把 `command` 设置为 `which stm32cubemx-mcp`
输出的绝对路径。把 `CUBEMX_MCP_ALLOWED_ROOTS` 设置为 STM32 工程目录。服务只允许访问根目录
下的路径。除了 MCP 协议消息，服务不向标准输出写入其他内容。

修改配置后，请重新加载或重启 MCP 客户端。调用 `cubemx_environment`，确认返回的路径、
版本和允许的根目录。

## 配置

环境变量 | 用途
--- | ---
`CUBEMX_MCP_ALLOWED_ROOTS` | 服务可读取或修改的工程根目录，多个目录使用操作系统路径分隔符。默认值为服务工作目录。
`CUBEMX_MCP_CUBEMX_PATH` | 显式指定 STM32CubeMX 启动程序路径。
`CUBEMX_MCP_KEIL_PATH` | 显式指定 Keil MDK UV4 路径，例如 `E:\Keil_v5\UV4\UV4.exe`。
`CUBEMX_MCP_MAX_IOC_BYTES` | IOC 文件最大大小。默认值为 5 MiB。
`CUBEMX_MCP_MAX_PROJECT_FILES` | 重新生成检查的最大工程文件数。默认值为 20000。
`CUBEMX_MCP_MAX_PROJECT_BYTES` | 重新生成检查的最大工程大小。默认值为 500 MiB。
`CUBEMX_MCP_CUBEMX_TIMEOUT_SECONDS` | 单次 CubeMX 操作的最大时间。默认值为 120 秒。
`CUBEMX_MCP_ALLOW_UNVALIDATED_APPLY` | 允许显式跳过 IOC 验证。默认值为 false。
`CUBEMX_MCP_AUTO_CONFIRM_DIALOGS` | 在 Windows 上确认已知的安全 CubeMX 警告对话框。默认值为 true。

## 典型流程

1. 调用 `cubemx_environment`，确认 CubeMX、Keil 和允许的根目录。
2. 对已有 IOC 文件调用 `cubemx_inspect_ioc`，或为新 IOC 文件调用 `cubemx_create_ioc`。
3. 调用 `cubemx_plan_ioc_changes`。检查修改的键、文本差异、诊断信息和源文件 SHA-256 哈希。
4. 获得批准后，使用相同的请求和源文件哈希调用 `cubemx_apply_ioc_changes`。服务用
   CubeMX 验证暂存 IOC，创建备份，然后替换源文件。
5. 使用新的输出目录和目标工具链调用 `cubemx_generate_project`。使用 `STM32CubeIDE`
   或你的 Keil 版本，例如 `MDK-ARM V5.32`。
6. 对 Keil MDK-ARM 工程调用 `cubemx_build_project` 编译，再调用 `cubemx_download_project`
   下载。下载前确认 ST-Link 等调试器已连接。对 STM32CubeIDE 工程，在 STM32CubeIDE 中
   构建并烧录工程。

### GPIO 与虚拟引脚的计划示例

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

请使用 `cubemx_inspect_ioc` 返回的准确引脚名。某些 CubeMX 版本使用
`PC13-TAMPER-RTC` 这样的规范引脚名，而不是 `PC13`。只有在信号必须使用串行线调试
（SWD）引脚时，才设置 `allow_debug_pin_change: true`。

### 生成 Keil MDK-ARM 工程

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

工具用 CubeMX 验证 IOC，在临时目录中生成工程，并检查生成的工程文件。对于 MDK-ARM，
工具查找 `.uvprojx` 或 `.uvproj` 文件，并验证必需的源文件。只有在这些检查通过后，工具
才发布输出目录。把 `toolchain` 设置为你使用的 Keil MDK 版本，例如 `MDK-ARM V5.39`。
省略 `toolchain` 时，服务使用 IOC 文件中的工具链值。

生成的工程可能位于输出目录下的子目录中。请使用返回结果里的 `project_path` 定位工程根目录。

### 重新生成

使用 `cubemx_plan_regeneration` 预览已有工程的修改。该工具不修改源工程。检查结果后，
使用相同的计划请求、`plan_id`、`source_manifest_sha256` 和 `planned_manifest_sha256`
调用 `cubemx_apply_regeneration`。

应用工具在 `.cubemx-mcp-regeneration/backup-*` 下创建备份。应用计划前，请关闭编辑器并停止
构建。如果结果包含 `recovery_required=true`，请在再次应用前检查备份。不要通过删除备份来
清除残留锁。

### 调试 Keil MDK-ARM 工程

调试工具需要 pyOCD。安装调试依赖（`uv pip install pyocd` 或 `pip install
"stm32cubemx-mcp[debug]"`）并重启 MCP 服务。连接一个 ST-Link 或其他 pyOCD 支持的调试器。

典型流程：

1. 调用 `cubemx_debug_connect`，把 `project_path` 设置为 Keil 工程文件。工具读取
   `<Device>` 和目标路径，并加载 `.axf` 或 `.elf` 中的符号。芯片名不在 pyOCD 目标列表时，
   工具使用通用 `cortex_m` 目标，并返回 `debug.generic_target` 诊断。可以用 `target`
   指定目标类型，例如 `stm32f103rc`。
2. 调用 `cubemx_debug_set_breakpoint`，把 `location` 设置为函数名（例如 `main`）或地址。
3. 调用 `cubemx_debug_control`，把 `action` 设置为 `resume`，再设置为 `wait_halt`。
4. 目标暂停后，调用 `cubemx_debug_registers`、`cubemx_debug_read_memory` 或设置符号名
   读取变量。调用 `cubemx_debug_control` 的 `step` 执行单步。
5. 完成后调用 `cubemx_debug_disconnect`。

读取寄存器、读写内存和单步需要目标暂停。调试工具不替代 Keil 的源码级调试界面。

## 诊断与安全

- 计划和用 SHA-256 校验。如果源文件在计划后发生变化，应用工具会停止。
- 失败的工具调用返回原始错误文本，例如路径缺失、IOC 键无效或 CubeMX 验证消息。
- 当 MCP 客户端取消调用或超时到期时，服务终止 CubeMX 进程。服务删除临时暂存目录。
- 在 Windows 上，服务确认已知的 `Warning: Code Generation` 对话框，该对话框提示 HAL
  时基与 SysTick。服务报告 `cubemx.dialog_auto_confirmed` 警告。设置
  `CUBEMX_MCP_AUTO_CONFIRM_DIALOGS=false` 可以关闭该行为。
- 服务检查生成的 FreeRTOS 工程。如果发现
  `generation.freertos_tick_handler_missing`、
  `generation.freertos_task_function_missing`、
  `generation.freertos_task_creation_missing` 或
  `generation.freertos_kernel_start_missing`，服务报告错误。如果缺少 `HAL_IncTick()`
  调用，服务报告 `generation.hal_tick_handler_missing` 警告。
- 服务拒绝在 `parameter_updates` 中修改 `Mcu.PinN`、`Mcu.IPN`、引脚的 `.Signal`、
  `.GPIO_Label` 和 `.Locked` 键。请使用 `pin_assignments`、`virtual_pins` 或
  `enabled_peripherals` 完成这些修改。
- 默认情况下，服务用 CubeMX 验证每次 IOC 修改。正常工作时不要启用
  `CUBEMX_MCP_ALLOW_UNVALIDATED_APPLY`。

## 故障排查

问题 | 处理方法
--- | ---
`cubemx.not_found` | 把 `CUBEMX_MCP_CUBEMX_PATH` 设置为 Windows 的 `STM32CubeMX.exe` 或 macOS 的 `Contents/MacOS/STM32CubeMX`。
`keil.not_found` | 把 `CUBEMX_MCP_KEIL_PATH` 设置为 `UV4.exe`。工程生成不要求安装 Keil。
路径在允许的根目录之外 | 把工程根目录加入 `CUBEMX_MCP_ALLOWED_ROOTS`。Windows 使用 `;`，macOS 和 Linux 使用 `:`。
CubeMX 操作超时 | 增大 `CUBEMX_MCP_CUBEMX_TIMEOUT_SECONDS`。检查是否有未关闭的 CubeMX 对话框，或固件包是否过大。
`ioc.roundtrip_mismatch` | 当前 CubeMX 版本没有保留某个键。使用结构化字段，通过 `cubemx_inspect_ioc` 检查键名，并在副本上测试修改。
`generation.freertos_tick_handler_missing` | 使用更新的 CubeMX 或固件包。也可以在生成的工程中向 `SysTick_Handler` 添加 FreeRTOS 节拍调用和 `HAL_IncTick()`。
生成的工程缺少设备或源文件 | 在 CubeMX 中安装匹配的 STM32Cube 固件包，在 Keil 或 STM32CubeIDE 中安装匹配的设备包。

## 开发

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
ruff check src tests
ruff format --check src tests
pytest -m "not integration"
```

集成测试需要本机安装 STM32CubeMX：

```powershell
pytest -m integration
```

手动运行标准输入输出服务：

```powershell
stm32cubemx-mcp
```

服务在标准输入上等待 MCP 消息。按 `Ctrl+C` 停止服务。不要把手动启动服务当作 MCP 连接测试。

## 许可证

MIT。参见 [LICENSE](LICENSE)。
