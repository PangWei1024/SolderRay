# SolderRay MCP 服务

#嘉立创EDA AI生态热身赛

SolderRay 通过 [Model Context Protocol](https://modelcontextprotocol.io) 向 AI Agent 提供嘉立创 EDA 工程与装配进度的只读查询。Agent 可以回答“这块板有多大、R3 在哪、下一组贴什么料”，并据此组织装配顺序。

## 边界

- 全部工具只读，声明了 `readOnlyHint`。不修改嘉立创 EDA 工程，不改写装配进度。标记完成仍由操作者在桌面端确认。
- 当前不驱动振镜或激光器。定位结果是设计坐标，取封装原点，未必是焊盘中心。
- 底面沿用设计视角，翻板后左右镜像。相同参数与封装只说明可能同料，物料编码、极性与不装项需人工核对。
- 服务在本机以 stdio 运行，工程数据不经 SolderRay 外发。所接 Agent 的模型可能在云端，请按该平台的数据政策决定是否使用。

## 数据来源

每个工具的 `source` 参数可以是：

| 写法 | 含义 |
| --- | --- |
| `.eprj3` 或 `.epcb2` 路径 | 已保存的文件夹工程，可用相对项目根目录的路径。多板工程用 `board` 指定 PCB 文件名 |
| `eda` | 正在运行的嘉立创 EDA 专业版当前 PCB 画布，通过 CLI `session list` 与 `invoke` 读取 |
| `eda:2` | 有多个编辑器窗口时按 `list_eda_sessions` 的序号选择 |

实时画布不提供板框和焊盘统计。在真实工程「PCB 案例 1」（170 个元件，单面）上，实时画布与已保存文件读出的位号、参数、封装、坐标和角度全部一致。

## 工具

| 工具 | 作用 |
| --- | --- |
| `list_eda_sessions` | 列出运行中的编辑器窗口及工程路径 |
| `list_boards` | 列出工程中的 PCB 文件 |
| `board_summary` | 板框尺寸、焊盘数、两面元件数与物料组数 |
| `find_components` | 按位号、参数或封装搜索，可限定板面 |
| `locate_component` | 位号的设计坐标、板内区域（三行三列）、最近元件、同料位号 |
| `plan_assembly` | 一面的按物料装配顺序，与桌面端装配队列一致 |
| `assembly_progress` | 读取桌面端保存的进度 JSON，汇总完成、暂缓和待装，工程不匹配时报错 |

## 接入

安装依赖后，项目根目录的 [.mcp.json](../.mcp.json) 已声明服务。用 Claude Code 打开项目根目录，首次会询问是否启用项目 MCP 服务。其他支持 stdio MCP 的宿主可使用同样的命令：

```text
命令    .venv/Scripts/python.exe
参数    -m solderray.mcp_server
工作目录 项目根目录
环境变量 QT_QPA_PLATFORM=offscreen
```

## 模型实测

先按 README 案例 1 下载官方样例。各厂商使用同一提示词：

```text
请只使用 solderray MCP 工具读取工程 local/official-example/eprj3-example.eprj3，回答：1) 板子尺寸、焊盘数和元件数；2) 顶面按物料的装配顺序；3) R3 在板上的区域、最近的两个元件和同料位号。只依据工具返回结果，用中文简洁回答。
```

预期回答包含以下事实：

1. 37.46 × 23.88 mm，25 个焊盘，12 个元件，全部在顶面。
2. 三组：10uH / IND-SMD_L8.5-W8.0_PCC-M0854M 的 L1–L3；180pF / C0402 的 C1–C3；4.7kΩ / R0201 的 R1–R6。
3. R3 位于上中区域，坐标约 (15.448, 19.738) mm。最近为 R4（4.74 mm）和 L2（8.78 mm）。同料位号为 R1、R2、R4、R5、R6。

Claude Code 命令行可直接生成带模型名称的 JSON 记录。请在已登录的终端中于项目根目录执行：

```powershell
New-Item -ItemType Directory -Force local\runs | Out-Null
claude -p "<上面的提示词>" --mcp-config .mcp.json --strict-mcp-config --allowedTools mcp__solderray --output-format json | Out-File -Encoding utf8 local\runs\anthropic.json
```

JSON 中 `modelUsage` 给出模型版本，`result` 为回答。核对无误后将结果登记到下表，并把记录文件复制到 `docs/runs/`。

| 厂商 | 宿主 | 模型与版本 | 日期 | 结果 | 记录 |
| --- | --- | --- | --- | --- | --- |
| Anthropic | Claude Code | Claude Opus 5.5（`claude-opus-5-5`） | 2026-12-22 | 通过 | [记录](runs/anthropic-claude.md) |

## 自动测试

```powershell
.\.venv\Scripts\python.exe -m unittest -v tests.test_mcp
```

预期 7 项通过。覆盖只读声明、搜索、定位、装配顺序、进度读取与不匹配拒绝、模拟的 EDA CLI 实时读取，以及经 stdio 协议的完整往返。
