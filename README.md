# SolderRay · 光引智焊

#嘉立创EDA AI生态热身赛　参赛赛道：工具生态赛道 · [目标验收表](docs/acceptance.md)

SolderRay 面向手工 PCB 装配。希望操作者选定物料后，能直接在实板上看到下一处装配位置。项目采用嘉立创 EDA 专业版、PySide6 桌面客户端和自研双轴振镜控制器。

## 当前版本

桌面原型可以搜索元件、切换板面、查看坐标和旋转角度。启动时加载 7 个模拟元件。橙色表示选中项，绿色表示同一板面上显示值与封装相同的候选。候选仅供查找，仍需核对物料编码。

客户端通过本机嘉立创 EDA 命令行接口只读查询当前 PCB。在 170 个元件的真实工程上，实时读取与已保存文件的位号、参数、封装、坐标和角度一致，底面器件方向仍待真实双面板核对。编辑器实时读取与模拟数据只绘制封装原点。底面沿用设计视角。USB 相机页面可独立使用，尚未接入振镜或激光器。

## 在 Windows 上运行

使用 Python 3.12，在项目根目录打开 PowerShell。首次安装执行以下两条命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

启动桌面客户端。

```powershell
.\.venv\Scripts\python.exe -m solderray
```

## 复现测试案例

以下案例无需相机、振镜或控制板，按顺序在项目根目录执行。完整单元测试共 45 项。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

预期末尾输出 `Ran 45 tests` 和 `OK`。其中一项会故意传入错误文件，终端中出现 `Tool 'board_summary' failed` 属正常。

### 案例 1　解析嘉立创官方工程样例

样例来自[嘉立创官方 eprj3 格式仓库](https://github.com/easyeda/easyeda-eprj3-format/tree/main/example/eprj3-example)。该仓库未声明许可，因此本项目不附带副本，请下载到 Git 忽略的 local 目录。

```powershell
$base = 'https://raw.githubusercontent.com/easyeda/easyeda-eprj3-format/main/example/eprj3-example'
New-Item -ItemType Directory -Force local\official-example\pcb | Out-Null
Invoke-WebRequest "$base/eprj3-example.eprj3" -OutFile local\official-example\eprj3-example.eprj3
Invoke-WebRequest "$base/pcb/PCB1.epcb2" -OutFile local\official-example\pcb\PCB1.epcb2
```

```powershell
.\.venv\Scripts\python.exe -m solderray.info local\official-example\eprj3-example.eprj3
```

预期首行为 `PCB PCB1.epcb2 · 37.46 × 23.88 mm · 25 个焊盘 · 12 个元件（顶面 12，底面 0）`，随后按位号列出 C1–C3、L1–L3、R1–R6。其中 C1 为 `X 7.338  Y 6.802  90°  180pF  C0402`。附加 `--json` 输出结构化结果。同一文件可用 `.\.venv\Scripts\python.exe -m solderray local\official-example\eprj3-example.eprj3` 在桌面端查看板图。若官方样例后续更新，数值可能变化。

### 案例 2　异常输入

```powershell
.\.venv\Scripts\python.exe -m solderray.info README.md
.\.venv\Scripts\python.exe -m solderray.info local\official-example\eprj3-example.eprj3 --board PCB9
```

两条命令均以退出码 1 结束，分别提示 `读取失败：请选择 .eprj3 或 .epcb2 文件` 和 `读取失败：工程中没有名为 PCB9 的 PCB`。损坏记录、多板和修订合并由 `tests.test_project` 覆盖。

### 案例 3　装配进度与工程变更校验

```powershell
.\.venv\Scripts\python.exe -m unittest -v tests.test_assembly.QueueTests
```

预期 4 项通过。覆盖同面推进、暂缓与撤销、保存失败时保留旧文件，以及元件坐标变化后拒绝载入旧进度。

### 案例 4　相机配准与虚拟振镜仿真

```powershell
.\.venv\Scripts\python.exe -m unittest -v tests.test_vision tests.test_galvo
```

预期 9 项通过。覆盖棋盘格标定、四角配准、设计坐标到像素的投影，以及虚拟振镜在 36 个独立检查点上的误差。仿真结果不代表硬件精度。

### 案例 5　AI Agent 通过 MCP 查询工程

```powershell
.\.venv\Scripts\python.exe -m unittest -v tests.test_mcp
```

预期 7 项通过，其中一项经 stdio 协议启动服务并完成调用。在 Claude Code 等 Agent 中的接入方式、统一提示词与预期回答见 [MCP 说明](docs/mcp.md)。

## AI Agent 接入（MCP）

`python -m solderray.mcp_server` 以 stdio 方式提供 7 个只读工具：读取已保存工程或运行中的嘉立创 EDA 画布，搜索与定位位号，生成按物料的装配顺序，读取桌面端保存的装配进度。项目根目录的 `.mcp.json` 供 Claude Code 自动发现。工具不修改工程或进度，也不驱动振镜。详见 [docs/mcp.md](docs/mcp.md)。

## USB 相机与离线预览

已有环境升级后请先重新运行安装依赖的命令。进入「USB 相机」页时不会自动打开摄像头。

- **离线演示**　直接点击「启动预览」，使用带帧序号的模拟 PCB 图测试画面。演示帧率仅表示本机生成速度。
- **本地回放**　点击「打开视频」，选择本地 MP4、AVI、MKV 或 MOV 文件。按文件帧率循环回放，只取图像，不播放声音。
- **USB 摄像头**　连接设备后点「刷新设备」，确认设备名称、编号和分辨率，再点「启动预览」。默认请求 1920 × 1080、30 FPS。界面显示实际收到的帧尺寸和采集速率。切换设备或分辨率前先停止预览。
- **预览与拍照**　滚轮围绕指针缩放 1–8 倍，按住左键平移，「复位」恢复全图。定格保留显示帧，恢复后直接显示最新一帧。「拍照」保存当前显示帧的全尺寸 PNG，不带镜像、网格、十字线和缩放。照片放在项目根目录下 Git 忽略的 local/captures，文件名前缀区分 usb、video 和 demo。
- **驱动设置**　实际 USB 视频流启动后可请求打开 Windows 驱动面板。可用控件由驱动决定。调完请关闭面板。切回 PCB 页或退出程序会请求停止采集。

实机短测在设置分辨率和帧率后请求 MJPG，1920 × 1080 下 10 秒采集 300 帧。不同驱动可能回退到其他格式，实际速率见预览状态。长期稳定性、热插拔和画面延迟仍待验证。若打开失败，请关闭其他占用相机的软件，检查 Windows 相机访问权限，或停止预览后尝试较低分辨率。

## 读取 PCB

### 打开已保存的工程

点击「打开工程」，选择文件夹工程的 .eprj3 清单或单个 .epcb2 文件。清单与 pcb 子目录应在同一目录内。多块 PCB 时可选择板卡。仅加载已保存的磁盘版本，修改后需重新打开。暂不支持压缩包或数据库工程。

已在[嘉立创官方工程样例](https://github.com/easyeda/easyeda-eprj3-format/tree/main/example/eprj3-example)上读取 PCB1 的 12 个元件。本地文件视图可单独切换板框、焊盘、丝印与元件轮廓。滚轮缩放，拖动平移，点击元件联动左侧列表。可在启动命令末尾附加工程路径。未识别板框时退回原点视图。暂未筛除不装配项，丝印文字用系统字体近似，复杂封装及底面方向仍需核对。

### 从运行中的编辑器读取

1. 在嘉立创 EDA 专业版桌面端打开工程，切换至目标 PCB 画布。
2. 在 SolderRay 点击「读取嘉立创 EDA」。有多个可见窗口时选择对应窗口。
3. 搜索位号、参数或封装，点击列表查看位置。更改工程后再次读取。读取失败时保留原视图，请留意顶部数据来源。

程序优先使用环境变量 `SOLDERRAY_EDA`，再查找 PATH 和常见安装位置。若找不到客户端，可在同一个 PowerShell 会话中指定路径后启动。

```powershell
$env:SOLDERRAY_EDA = 'D:\Program Files\lceda-pro\lceda-pro.exe'
.\.venv\Scripts\python.exe -m solderray
```

## 离线标定与 PCB 配准

**无需设备体验**　打开一个带板框的本地工程，在「相机标定」点「模拟标定」。等待识别完 12 张合成标定板，再到「PCB 配准」点「模拟板图」。可关闭「镜头校正」后重新点击「识别绿板」作对比。未加载工程时演示使用简化元件图。模拟参数仅适用于模拟板图。

**默认实物板 AprilGrid**　使用已有的 12 × 12 的 36h11 标签阵列，黑框边长 8 mm，中心距 10 mm，编号 0–143 逐行排列。按标签对角线交点建立对应，部分标签出画时仍可使用。这个预设无需打印棋盘格。

1. 「USB 相机」刷新设备，选择外接相机和工作分辨率，启动预览。固定焦距、变焦与分辨率，在中心和边缘以不同位置和倾角摆放标定板，稳定后点「采集标定板」。保存的是不含叠加的原图，至少需要 6 枚有效标签，横纵各覆盖至少 3 列或行。本次预览重复姿态不保存。
2. 建议拍 12–20 张。在「相机标定」选择 AprilGrid，点「选择照片并标定」，仅选本次同一相机的 grid_*.png。至少需要 5 张不同有效视图。预览标记中心与编号，检查误差和覆盖后另存 JSON。更换相机、焦距或裁剪后重标。请勿复用旧设备参数。相机内参不包含实物振镜映射。
3. 离线可直接点「模拟标定」，按所选板型生成 12 张模拟图。合成参数仅用于模拟配准。

**备用棋盘格**　先切换到「棋盘格」。按 100% 比例打印[棋盘格](examples/checkerboard.svg)，检查整块黑白区域为 100 × 70 mm，量取实际格宽。图案横向 10 格、纵向 7 格，对应 9 × 6 个内角点。固定相机分辨率、变焦和焦距，在中心和边缘拍摄不同倾角的完整棋盘格，保留白边。建议 12–20 张，程序至少需要 5 张有效图。选择照片并标定，检查角点覆盖与各图误差，保存 JSON。重启后可载入；即使分辨率相同，更换镜头、对焦或裁剪设置后也请重新标定。

**实拍配准**　选择目标板面，打开同一版本 PCB 的完整矩形板照片。底面需预先镜像至设计视角。核对校正状态，绿色板可先尝试自动识别。也可以按设计图左上、右上、右下、左下的顺序点击照片中相应的物理角点。滚轮放大，拖动平移。「轮换起点」用于修正旋转方向。请对照不对称元件确认板卡方向和型号，自动检测仅按绿色外形提出候选。

切换位号可查看目标位置。用「检查锚点」点击照片中独立可辨认的封装原点，查看偏差。封装原点未必是焊盘中心。导出 PNG 保留全尺寸叠加效果。更换板面、照片、工程或校正参数会清除配准结果。真实照片不提供自动精度保证。当前没有实时跟踪或设备控制。

## F407 控制板查询

右下角「查询 F407」按需连接旧控制板 192.168.1.40 的 TCP 5000 端口。仅发送一条 INFO，核对板卡标识和传输类型后释放连接，不执行初始化、扫描或固件下载。旧固件只支持一个客户端，请勿与其他控制程序同时连接。查询结果仅反映查询时的状态。命令行入口为 `.\.venv\Scripts\python.exe -m solderray.controller`。

## 虚拟振镜投影

加载带封装图形的工程，完成「相机标定 → 模拟标定」，进入「虚拟振镜」点击「模拟板图」。如果已在「PCB 配准」中选好板角，可直接进入「虚拟振镜」点击「7 × 7 标定」。未加载工程时，内置演示只显示中心点。

- 选元件轮廓、焊盘边界或中心点。青色虚线表示目标，绿色表示模拟落点。取消「应用补偿」对比偏移。
- 打开「标定网格」查看 49 个蓝色拟合点和 36 个黄色独立检查点。直接点击板面可反查 PCB 坐标，选择位号返回元件模式。
- 侧栏的 UV 是无量纲虚拟坐标。单点毫米偏差由当前配准反算，全板锚点误差仅在有合成真值时提供。换板或重新配准后需重新标定。
- 模块只绘制静态仿真结果，不生成设备指令。误差仅反映当前数学模型，不能作为硬件精度指标。

## 装配队列

打开工程或直接使用模拟数据，进入「装配队列」。选择板面后，按显示值、封装和位号排列。橙色标出当前目标，绿色只提示同面、同参数、同封装的待装候选。请核对物料编码、极性和不装项。底面沿用设计视角。

- 点击「完成并继续」或「暂缓」移至本面下一待装件。暂缓不计入完成数，点选暂缓项可继续处理。支持撤销和改回待装。切换板面需手动操作。
- 「模拟投影」带当前位号进入虚拟振镜。同面沿用已有配准。另一板面的照片存在时会保留原照片并提示先切换。尚未配准时可点击「模拟板图」。预览不改变装配进度。
- 「保存进度」将两个板面的状态和当前位号存为本地 JSON。每块实物板请用独立文件。重新打开工程后点「载入进度」。程序比对元件清单、坐标、角度和板面，无法区分同版实物板或仅改变走线的版本。撤销记录只在当前会话有效。

## 研发资料

[技术方案](docs/design.md) · [需求与流程](docs/requirements.md) · [目标验收表](docs/acceptance.md) · [无界面摘要](solderray/info.py) · [MCP 服务](solderray/mcp_server.py) · [本地工程解析](solderray/eda/project.py) · [EDA 只读接口](solderray/eda/jlc.py) · [桌面界面](solderray/desktop.py) · [元件模型](solderray/model.py)

本地工程、照片和标定数据放在 `local/`，生成文件放在 `build/`。这两个目录均由 Git 忽略。

## 开源许可

Copyright 2026 PangWei1024

- 本项目原创软件、固件及通用文档采用 [Apache-2.0](LICENSE)。
- 原创硬件设计（原理图、PCB 和机械结构，含对应设计源文件和专用说明）采用 [CERN-OHL-W-2.0](LICENSES/CERN-OHL-W-2.0.txt)。设计源文件发布地址为 [SolderRay 仓库](https://github.com/PangWei1024/SolderRay)。当前版本尚未包含硬件设计文件。
- PySide6 等第三方依赖及用户导入的工程保留各自的许可。
