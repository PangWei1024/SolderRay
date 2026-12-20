# SolderRay · 光引智焊

SolderRay 面向手工 PCB 装配。希望操作者选定物料后，能直接在实板上看到下一处装配位置。项目采用嘉立创 EDA 专业版、PySide6 桌面客户端和自研双轴振镜控制器。

## 当前版本

桌面原型可以搜索元件、切换板面、查看坐标和旋转角度。启动时加载 7 个模拟元件。橙色表示选中项，绿色表示同一板面上显示值与封装相同的候选。候选仅供查找，仍需核对物料编码。

客户端通过本机嘉立创 EDA 命令行接口只读查询当前 PCB。已检查会话枚举和空画布错误处理，真实工程的字段与方向仍待联调。当前只绘制封装原点，底面未镜像。尚未接入相机、振镜或激光器。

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

## 读取 PCB

1. 在嘉立创 EDA 专业版桌面端打开工程，切换至目标 PCB 画布。
2. 在 SolderRay 点击「读取嘉立创 EDA」。有多个可见窗口时选择对应窗口。
3. 搜索位号、参数或封装，点击列表查看位置。更改工程后再次读取。读取失败时保留原视图，请留意顶部数据来源。

程序优先使用环境变量 `SOLDERRAY_EDA`，再查找 PATH 和常见安装位置。若找不到客户端，可在同一个 PowerShell 会话中指定路径后启动。

```powershell
$env:SOLDERRAY_EDA = 'D:\Program Files\lceda-pro\lceda-pro.exe'
.\.venv\Scripts\python.exe -m solderray
```

## 研发资料

[技术方案](docs/design.md) · [EDA 只读接口](solderray/eda/jlc.py) · [桌面界面](solderray/desktop.py) · [元件模型](solderray/model.py)

本地工程、照片和标定数据放在 `local/`，生成文件放在 `build/`。这两个目录均由 Git 忽略。

## 开源许可

Copyright 2026 PangWei1024

- 本项目原创软件、固件及通用文档采用 [Apache-2.0](LICENSE)。
- 原创硬件设计（原理图、PCB 和机械结构，含对应设计源文件和专用说明）采用 [CERN-OHL-W-2.0](LICENSES/CERN-OHL-W-2.0.txt)。设计源文件发布地址为 [SolderRay 仓库](https://github.com/PangWei1024/SolderRay)。当前版本尚未包含硬件设计文件。
- PySide6 等第三方依赖及用户导入的工程保留各自的许可。
