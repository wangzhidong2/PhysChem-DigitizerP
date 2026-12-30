# PhysChem-DigitizerP

## 基于 Arduino/ESP32与Python开发的低成本理化实验数字化采集系统
![logo](https://gitcode.com/wangzhidong2/PhysChem-DigitizerP/blob/main/docs/images/icon.svg)

## **项目logo**
[![AtomGitStars](https://www.gitcode.com/wangzhidong2/PhysChem-DigitizerP/star/new_badge.svg)](https://www.gitcode.com/wangzhidong2/PhysChem-DigitizerP/)

[![License: GPL v3](https://img.shields.io/badge/License-GPL_v3-blue.svg)](LICENSE)
[![GitHub](https://img.shields.io/badge/GitHub-Repository-blue?logo=github)](https://github.com/wangzhidong2/PhysChem-DigitizerP)
[![Gitee](https://img.shields.io/badge/Gitee-Repository-red?logo=gitee)](https://gitee.com/wangzhidong2/PhysChem-DigitizerP/)
[![GitCode](https://img.shields.io/badge/GitCode-Repository-orange?logo=gitcode)](https://gitcode.com/wangzhidong2/PhysChem-DigitizerP)


[![点击加入 QQ 交流群（群号 594232082）](docs/images/qq-group-badge.svg)](https://qun.qq.com/universal-share/share?ac=1&authKey=W3UYA8Yg0FZSETkgFNg0Hb7fBObSX5wzeBhEayqdJKZ%2BiJsoaIWEMKOppOefA6ZX&busi_data=eyJncm91cENvZGUiOiI1OTQyMzIwODIiLCJ0b2tlbiI6IjJBdDRTNFJ2YWE5cVUzMzhKL0dWSWR4b3EvaUt5NFhzVkcvTGJtTHNmSk5yMzN2STJFZ0dhSnM0blJmUUhJbmciLCJ1aW4iOiIzOTYxMzEzNDg1In0%3D&data=iFx39SO9DQYYORram8aG2Wubsu19mSpAmh7VnrlW_3MAEub8JdWcw2Qkgoiz39TbPspTQaNdf13fL0Sd6lPM2w&svctype=4&tempid=h5_group_info)
## [操作手册用户版](./docs/user-manual.md)

![image.png](https://raw.gitcode.com/user-images/assets/9825261/1cf2ed05-be14-41de-9122-30cc561ef80c/image.png 'image.png')
>## 1.写在前面
>雷军：“一个小时后，动手能力强的MIUI负责人洪锋便做好一台净化器——他仅在家中的电风扇里面挂了三层过滤网。”

>同样。在我看来，传感器就是一堆基本元器件加上软件与算法。

>本项目的开源协议是`GPLv3`,为什么用GPLv3开源呢?因为b人也是一个开源爱好者，想把自由一直传递下去，同时我的上游库`PySide6`与`Fluent-Widgets`库也都是GPL类的。请在制作自己的分支的时候，遵守GPL相关协议，耗子尾汁哦:) 如果你的项目是商用项目，实在不想公开源代码的话，那你跟PySide6与Fluent-Widgets库商量，违反GPL,(你的胆子真是肥嘟嘟的)，反正我不会去追究你，因为我还要上晚自习😒😒，如果跟上游库商量好之后，你想要闭源进行商用的话，跟我说一声不过分吧？要不然…我会在生日许愿时祝你电脑蓝屏:(  哦。

## 2.项目简介

**PhysChem-DigitizerP** 是一个开源的物理化学实验数字化传感器系统，目的在于为中学物理/化学实验提供低成本，可视化的传感器解决方案。项目包含硬件（`ESP32/ESP8266/Arduino`）和软件（`Python `）两部分，实现了从传感器数据采集、实时可视化到数据导出的功能。该项目处于维护中，但鉴于本人是个高中生，没有办法及时更新，所以更新不规律。

- **低成本替代**：单传感器成本 < ¥80（商业方案通常 > ¥200）
- **开源透明**：`GPL-3.0` 协议，硬件设计和软件代码完全开源，同时提供我认为写的比较详细的教程
- **模块化设计**：新增传感器只需丢文件，详情参看`Agents.md`，同时也方便AI Agent开发
- **现代化界面**：`PySide6 `+`Fluent-widgets`库图形界面，UI美观，尽可能的复刻`fluent design`；**字体可换**（内嵌 MiSans，也可从系统字体里任选，见 6.9）
- **数据接口**：可选插件把数据开放给 **AI Agent**（REST / MCP）与**浏览器仪表盘**，手机也能看（见 6.10）；Agent 接入步骤见 6.11

![image.png](https://raw.gitcode.com/user-images/assets/9825261/26618cb0-ffef-4f06-b830-53b48471e8a2/image.png 'image.png')
## 3.快速上手上位机
### 3.1.使用预打包文件（无需配置环境）
#### 3.1.1.在 releases 页面下载打包好的程序
[AtomGit](https://gitcode.com/wangzhidong2/PhysChem-DigitizerP/releases/)
[GitHub](https://github.com/wangzhidong2/PhysChem-DigitizerP/releases/)
![image.png](https://raw.gitcode.com/user-images/assets/9825261/b3ff419c-13e0-4858-9748-a3a51d6e1dfe/image.png 'image.png')
#### 3.1.2.解压，打开主程序
![image.png](https://raw.gitcode.com/user-images/assets/9825261/3c8e2021-48eb-4ce6-8a39-dc7cb063d59f/image.png 'image.png')
#### 3.1.3.Linux 预打包版（tar.gz）运行指引

Linux 发行包是 onedir 绿色目录包，解压即用，**不需要 Python**。提供两个包：

- **有头版**（含 GUI，也带 `headless` / `mcp` 子命令）：
  `PhysChem-DigitizerP-<版本>-linux-x86_64.tar.gz`
- **无头版**（不含 PySide6/Qt，只带内核 + HTTP 数据接口 + 浏览器仪表盘 + MCP）：
  `PhysChem-DigitizerP-<版本>-headless-linux-x86_64.tar.gz`

```bash
tar -xzf PhysChem-DigitizerP-*-linux-x86_64.tar.gz
cd PhysChem-DigitizerP-*/
./PhysChem-DigitizerP           # 启动 GUI
./PhysChem-DigitizerP headless  # 无界面模式：起内核 + 浏览器仪表盘（自动打开浏览器）
./PhysChem-DigitizerP mcp       # MCP 服务（stdio；设 PCD_MCP_TRANSPORT=streamable-http 可走 HTTP）
```

> 系统缺 `libEGL.so.1` 且装不了系统包时，把上面命令里的 `./PhysChem-DigitizerP`
> 换成 `./run-linux.sh`（同样支持 `headless` / `mcp` 参数）。

无头版（不需要 Qt 与图形库，包体更小）：

```bash
tar -xzf PhysChem-DigitizerP-*-headless-linux-x86_64.tar.gz
cd PhysChem-DigitizerP-*-headless-linux-x86_64/
./PhysChem-DigitizerP-headless       # 启动无头服务并自动打开浏览器
./PhysChem-DigitizerP-headless mcp   # MCP 服务（stdio；设 PCD_MCP_TRANSPORT=streamable-http 可走 HTTP）
```

**第一步：先用系统包补图形库（推荐）**。GUI 走 Qt 的图形栈，干净系统上装一个包最稳：

```bash
sudo apt install libegl1        # Debian / Ubuntu
sudo dnf install mesa-libEGL    # Fedora / RHEL / CentOS
```

装完直接 `./PhysChem-DigitizerP` 即可。

**装不了时**（没有 root、精简容器、离线环境）再改用包根的 `./run-linux.sh`：
它检测到系统缺 `libEGL.so.1` 就自动启用包内 `_internal/gl_fallback/` 兜底库，
系统已有该库时什么都不做、照常启动。

| 场景 | 做法 |
|------|------|
| 正常桌面 | `sudo apt install libegl1` 后直接 `./PhysChem-DigitizerP` |
| 报 `ImportError: libEGL.so.1` | **首选 `sudo apt install libegl1`**；装不了再用 `./run-linux.sh`（自动启用包内 `_internal/gl_fallback/`），或手动 `LD_LIBRARY_PATH=$PWD/_internal/gl_fallback ./PhysChem-DigitizerP` |
| 服务器 / 无显示器 | `./PhysChem-DigitizerP headless`（零额外依赖），或 `QT_QPA_PLATFORM=offscreen ./PhysChem-DigitizerP` 做冒烟测试 |
| 容器 / 无 FUSE | 本包是目录包不是 AppImage，没有挂载问题，直接跑 |

**包内已自带**（不用装）：PySide6/Qt 运行库、numpy、pyserial、matplotlib、pyqtgraph、
flask、MCP 服务及其全部依赖（mcp / typer / pydantic / uvicorn / starlette / httpx 等）、
内嵌组件库与字体、libX11、libxcb 全家（含 cursor / icccm / image / keysyms / xkb）、
libxkbcommon(+x11)、libdbus、libfontconfig、libfreetype、GL/EGL 兜底库、
Python 解释器（libpython3.14）。

**仍需宿主提供**：`libEGL.so.1`（**优先用系统包 `libegl1`**，装不了再用 `run-linux.sh` 兜底）、
mesa 的 GL 实现（`libEGL_mesa.so.0` + dri 驱动，桌面系统一般自带）、基础 `libc` / `libxcb`。

> 包内兜底库只是**应急手段**：它只补 glvnd 的入口库，GL 实现仍靠宿主 mesa；
> 能装系统包就优先装系统包（版本与宿主 mesa 匹配，长期更稳）。
>
> `run-linux.sh` 只在**系统确实缺** `libEGL.so.1` 时才把 `_internal/gl_fallback`
> 追加到 `LD_LIBRARY_PATH`；系统自带时不覆盖，避免旧发行版 glibc 偏老时反而加载失败。
>
> 配置与日志写在包内 `_internal/`（`app_config.json` / `logs.json` /
> `sensor_config.json`），所以**包目录要可写**，别放在只读挂载点。
### 3.2.从源码打开（需要 python 环境，git 可选）
#### 3.2.1.[安装 python](https://www.python.org/downloads/)
**注意，版本号大于3.10**
#### 3.2.2.创建虚拟环境（推荐）

虚拟环境可以避免与系统 Python 的库版本冲突，也便于随时重建/卸载依赖。在项目根目录执行：

```powershell
# Windows（PowerShell / CMD）
python -m venv .venv
.\.venv\Scripts\Activate.ps1     # PowerShell 激活虚拟环境
# 若提示“禁止运行脚本”，先执行：Set-ExecutionPolicy -Scope Process Bypass
# CMD 用户改用：.venv\Scripts\activate.bat
```

```bash
# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
```

激活成功后终端提示符前会出现 `(.venv)`，之后的 `pip` / `python` 都作用于该环境；输入 `deactivate` 可退出。`.venv/` 已在 `.gitignore` 中，不会被提交。

> 不想用虚拟环境也可以跳过本节，直接在系统 Python 上安装依赖（效果相同，只是库会装到全局）。

#### 3.2.3.安装库

依赖库

> **组件库已内嵌，不用再装**：WinUI3 风格组件库 `qfluentwidgets` 及其依赖
> `qframelesswindow`、`darkdetect` 已随源码放在 [`src/`](src/) 下（约 4 MB），
> 克隆仓库后**零安装即可运行**。来源、版本与许可证见
> [`src/_vendor/README.md`](src/_vendor/README.md)。

| 库 | 版本 | 用途 |
|----|------|------|
| **PySide6** | ≥6.8.0 | 图形界面框架（唯一需要安装的 UI 依赖） |
| **pyserial** | ≥3.5 | 串口通信（可选依赖，未安装时串口功能优雅降级，模拟器模式不受影响） |
| **matplotlib** | ≥3.8.0 | 数据可视化（默认绘图引擎，与 pyqtgraph 至少安装其一） |
| **pyqtgraph** | ≥0.13.7 | 高性能交互式绘图（与 matplotlib 至少安装其一） |
| **numpy** | ≥1.26.0 | 数值计算 |
| **flask** | ≥3.1.0 | 数据接口插件 flaskserver/（可选依赖，未安装时主页「数据接口」卡片灰显，程序照常运行） |
| **mcp** | ≥2.3 | 可选：MCP 服务（供 AI Agent 接入，见 6.11；安装见下方「可选依赖怎么装」） |
| ~~PySide6-Fluent-Widgets~~ | — | **已内嵌**，无需安装（见上） |

##### 可选依赖是什么意思？

标「可选」的库**不是启动必需**：不装它们，程序照样能启动和正常使用其他功能，只是对应功能不可用或降级：

| 可选库 | 不装会怎样 | 什么时候才需要 | 怎么装 |
|---|---|---|---|
| **mcp**（≥2.3） | 主程序不受影响；运行 `src/flaskserver/mcp_server.py` 时会提示缺依赖并退出 | 要用 AI Agent 接入（MCP 服务，见 6.11） | pip：`pip install "mcp>=2.3"`<br>uv：`uv sync --extra mcp` |
| **flask**（≥3.1.0） | 主页「数据接口」卡片灰显，其余功能正常 | 要用浏览器仪表盘 / REST 接口（见 6.10） | uv 默认 `uv sync` 已含；pip 需 `pip install flask` |
| **pyserial**（≥3.5） | 串口功能降级为模拟器模式 | 要连接真实 Arduino / ESP32 | uv 默认已含；pip 需 `pip install pyserial` |
| **matplotlib / pyqtgraph** | 缺哪个哪个在图表引擎里灰显；至少要装一个 | 绘图 | uv 默认已含；pip 需 `pip install matplotlib pyqtgraph` |

> - **pip 用户**：`requirements.txt` 里 `mcp` 是**注释掉的**，`pip install -r requirements.txt` 不会装它；要 MCP 需要另外执行 `pip install "mcp>=2.3"`。
> - **uv 用户**：`mcp` 声明在 `pyproject.toml` 的 `[project.optional-dependencies]` 里，默认 `uv sync` 不装；加 `--extra mcp` 才会装：`uv sync --extra mcp`。
> - **为什么要 ≥2.3**：项目用的是 MCP 2026-07-28 规范，1.x 没有 `server/discover`，会直接报错退出。

```bash
pip install PySide6 numpy
# 串口通信（连接真实下位机需要；未安装时可用模拟器模式，程序不会崩溃）
pip install pyserial
# 绘图引擎（matplotlib / pyqtgraph 至少安装其一）
pip install matplotlib pyqtgraph
# 可选（数据接口插件 flaskserver/，供 AI Agent / 浏览器仪表盘）:
pip install flask
# 可选（MCP 服务，供 AI Agent 接入，需要 MCP 2026-07-28 规范）:
pip install "mcp>=2.3"
```
或者
```bash
pip install PySide6 numpy pyserial matplotlib pyqtgraph flask
```
或者，项目根目录已提供[requirements.txt](requirements.txt)，包含所有必需与可选依赖。
在项目根目录打开终端，执行：
```bash
pip install -r requirements.txt
```
如果你所在的shell（powershell）不支持一次输入多个模块，依次输入以下命令
```powershell
pip install PySide6
pip install numpy
pip install pyserial
pip install pyqtgraph
pip install matplotlib
pip install flask
```

#### 组件的两种来源：优先内嵌，缺失自动回退

启动时的加载引导（[`src/_vendor_boot.py`](src/_vendor_boot.py)）会按这个顺序取库：

| 情况 | 行为 |
|---|---|
| `src/qfluentwidgets` 等目录存在（默认） | **用内嵌副本**，与装没装 pip 包无关 |
| 内嵌目录被删掉，但 pip 装过 | **自动回退**用已安装的那份，程序照常启动 |
| 两者都没有 | 启动时报错并提示装哪个包 |

所以想用新版组件库调试时，可以直接 `pip install -U PySide6-Fluent-Widgets`
再把 `src/` 里那三个目录临时挪走，程序就会用新版；想回到内嵌版挪回来即可。
#### 3.2.4.用 uv 一键管理环境（推荐，可选）

项目根目录已提供 `pyproject.toml`（依赖清单）。如果你用 [uv](https://docs.astral.sh/uv/)（Rust 写的极速 Python 包管理器），**不必手工建虚拟环境、也不必逐条 pip**——一条命令搞定：

```bash
# 安装 uv（任选其一）
winget install --id=astral-sh.uv -e          # Windows
pip install uv                                # 已有 Python 时最省事
# macOS / Linux: curl -LsSf https://astral.sh/uv/install.sh | sh

uv sync          # 自动下载 Python（若需要）+ 创建 .venv + 按 uv.lock 精确安装依赖
uv run ./src/main.py   # 启动主程序（自动使用项目环境，无需手动激活）
```

要点：

- **`uv sync` 会自动生成 `uv.lock` 锁文件**（记录每个依赖的精确版本），提交到仓库后，其他人和 CI 都能装出**完全一致**的环境，不会出现“我这儿能跑你那儿报错”。
- **`uv run <命令>`** 不用先 `activate`，它临时把项目环境放到最前面执行命令，例如 `uv run ./src/test_serial.py`、`uv run python -c "import PySide6"`。
- **默认走清华 PyPI 镜像**（写在 `pyproject.toml` 的 `[[tool.uv.index]]`），国内无需再加 `-i`。海外网络想换回官方源：`uv sync --default-index https://pypi.org/simple`。
- **打包工具单独分组**：`uv sync` 默认会装 `dev` 组里的 PyInstaller；要纯净的运行时环境用 `uv sync --no-dev`。
- **MCP 服务是可选依赖**：`mcp>=2.3` 放在 `[project.optional-dependencies]` 的 `mcp` 组里，只有 AI Agent 接入（见 6.11）才需要，用 `uv sync --extra mcp` 安装；不带它主程序照常运行。
- 想升级依赖版本：`uv lock --upgrade` 后重新 `uv sync`。
- 项目是「脚本式应用」而非可安装的包，`pyproject.toml` 里已用 `[tool.uv] package = false` 声明，因此 `uv build` 会被跳过——打包仍走 `PhysChem-DigitizerP.spec`：

```bash
uv sync                       # 确保 dev 组（PyInstaller）已装
uv run pyinstaller --noconfirm PhysChem-DigitizerP.spec            # 有头版（GUI）
uv run pyinstaller --noconfirm PhysChem-DigitizerP-headless.spec  # 无头版（不含 Qt）
```

- **`uv` 与 `pip` 可以共存**：不想用 uv 时，`pip install -r requirements.txt` 的老流程完全不受影响（`requirements.txt` 会继续保留）。
- 注意在**项目根目录**执行 `uv sync` / `uv run`——程序的 `sensor_config.json`、`app_config.json`、`logs.json` 都以 `./src/main.py` 所在目录（即 `./src/`）为基准路径。

#### 3.2.5.下载代码（如有git）
```bash
# GitHub
git clone https://github.com/wangzhidong2/PhysChem-DigitizerP.git
# Gitee
git clone https://gitee.com/wangzhidong2/PhysChem-DigitizerP.git
# GitCode（国内推荐）
git clone https://gitcode.com/wangzhidong2/PhysChem-DigitizerP.git

cd PhysChem-DigitizerP
# 使用虚拟环境时先激活（Windows PowerShell；macOS/Linux 用 source .venv/bin/activate）
.\.venv\Scripts\Activate.ps1
python ./src/main.py
```
#### 3.2.6.或者，使用平台的源代码打包功能
##### 3.2.6.1.下载代码
![image.png](https://raw.gitcode.com/user-images/assets/9825261/e776925b-b898-4fe4-82b9-1b01bd4260e2/image.png 'image.png')
##### 3.2.6.2.解压，双击 `./src/main.py` 打开
#### 3.2.7.Linux 服务器 / AI 沙盒：缺少系统库怎么办

`pip install` 只装 Python 包，**不会装 Qt 依赖的系统图形库**。在纯净的 Linux
服务器、Docker 镜像或 AI 沙盒里直接运行，常见报错：

```text
ImportError: libGL.so.1: cannot open shared object file: No such file or directory
ImportError: libEGL.so.1: cannot open shared object file: No such file or directory
qt.qpa.plugin: Could not load the Qt platform plugin "xcb" in "" even though it was found.
ImportError: libxkbcommon-x11.so.0: cannot open shared object file
```

按报错补对应系统包即可（Debian / Ubuntu）：

```bash
sudo apt-get update
# 最小集：解决 libGL / libEGL / 字体 / D-Bus
sudo apt-get install -y libgl1 libegl1 libxkbcommon0 libdbus-1-3 \
    libfontconfig1 libglib2.0-0
# 若报 xcb 平台插件加载失败，再补 xcb 系列（Ubuntu 24.04 必须含 libxcb-cursor0）
sudo apt-get install -y libxcb-cursor0 libxcb-xinerama0 libxcb-icccm4 \
    libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 \
    libxcb-shape0 libxcb-xfixes0 libxkbcommon-x11-0
```

Fedora / CentOS / RHEL 系：

```bash
sudo dnf install -y mesa-libGL mesa-libEGL libxkbcommon \
    fontconfig dbus-libs glib2 xcb-util-cursor xcb-util-wm \
    xcb-util-image xcb-util-keysyms xcb-util-renderutil
```

**无显示器 / 无图形会话（服务器、AI 沙盒）**：Qt 默认要连显示服务，纯命令行
环境请显式使用 offscreen 平台，可正常启动做冒烟测试与逻辑验证，但**不会显示
窗口**：

```bash
QT_QPA_PLATFORM=offscreen python ./src/main.py
```

需要真实界面时，用 X11 转发（`ssh -X`）、VNC，或在本地图形桌面运行；无头
环境还要截图/看界面，可套一层 `xvfb-run`：

```bash
xvfb-run -a python ./src/main.py
```

> 如果 `apt-get install` 报 `Depends: mesa-libgallium (= x.y.z-...) but ... is to be installed`
> 之类的「held broken packages」，通常是镜像里预装的 Mesa 小版本与索引不一致。
> 用 `apt-get install -y --allow-downgrades <包>=<索引里的版本> ...` 对齐版本，
> 或先 `apt-get update` 后再装；这类冲突属于系统源问题，与本项目无关。

### 3.3.功能模块

项目采用**模块化架构**——主程序 `./src/main.py` 启动时扫描 `./src/sensors/` 目录，自动加载每个传感器的上位机模块。每个模块的 BOM 物料清单、接线指南、校准方法、计算原理和常见问题均在各自的 README 中。

| 模块 | 传感器 | 开发板 | 类别 |  说明文档 |
|------|--------|--------|------|----------|
| 超声波位移 | HC-SR04 | ESP32 / ESP8266 / ESP32-S3 | 物理 |[使用说明](src/sensors/ultrasonic/README.md) |
| 超声波速度 | HC-SR04 | （共享上述固件） | 物理 | [使用说明](src/sensors/ultrasonic/README.md) |
| pH 传感器 | SEN0161 | ESP32-S3 | 化学 | [使用说明](src/sensors/ph/README.md) |
| 温度传感器 | DS18B20 | ESP32-S3 | 物理 | [使用说明](src/sensors/temperature/README.md) |
| 力/质量传感器 | HX711 | ESP32-S3 | 物理 | [使用说明](src/sensors/force/README.md) |
| 电压传感器 | ESP32 ADC / HX711等AD转换模块 | ESP32-S3 | 物理 |  [使用说明](src/sensors/voltage/README.md) |
| 电流传感器 | ACS712 | ESP32-S3 | 物理 |  [使用说明](src/sensors/current/README.md) |
| 欧姆定律 | ESP32 ADC / ADS1115 / HX711 + ACS712（一体或双板） | ESP32-S3 | 物理 | [使用说明](src/sensors/electronics/README.md) |
| 电功率 | 同上 | ESP32-S3 | 物理 | [使用说明](src/sensors/electronics/README.md) |

## 4.下位机固件烧录
### 4.1.安装 [Arduino IDE](https://www.arduino.cc/en/software)
### 4.2.添加开发板支持
- **ESP8266**：`http://arduino.esp8266.com/stable/package_esp8266com_index.json`

- **ESP32**：`https://dl.espressif.com/dl/package_esp32_index.json`

- **ESP32 国内镜像（推荐）**：`https://jihulab.com/esp-mirror/espressif/arduino-esp32/-/raw/gh-pages/package_esp32_index_cn.json`（[镜像使用教程](https://blog.csdn.net/2501_91081681/article/details/159542001)）
- 文件 → 首选项 → 附加开发板管理器网址 → 粘贴上述地址
- 在搜索框中输入 `esp32`，找到 `esp32 by Espressif Systems` ⚠️ 注意：下拉列表中会有多个选项，选择带有 `-cn` 后缀的版本，这是针对国内网络优化的版本。

### 4.3.选择开发板并烧录

- ESP8266：开发板选 `WeMos D1 R1`
- ESP32：开发板选 `ESP32 S3 Dev Module`
- 选择正确端口，点击上传

### 4.4.验证固件

打开串口监视器（波特率 **115200**），应看到 `START` 和 `时间戳,数值` 的数据输出。

## 5.项目结构

```
PhysChem-DigitizerP/
├── README.md                   # 主文档（本文件）
├── AGENTS.md                   # 开发者指南（含添加新模块教程）
├── CONTRIBUTING.md             # 贡献指南
├── DCO.md                      # 开发者原创声明（DCO）
├── LICENSE                     # GPL-3.0 许可证
├── requirements.txt            # 依赖清单（pip install -r requirements.txt）
├── pyproject.toml              # PEP 621 依赖清单 + uv 配置（uv sync / uv run；首次 uv sync 会生成 uv.lock）
├── PhysChem-DigitizerP.spec    # PyInstaller 打包配置（有头版，入口 src/main.py）
├── PhysChem-DigitizerP-headless.spec  # PyInstaller 打包配置（无头版，入口 src/headless.py）
├── .venv/                      # 虚拟环境（可选，.gitignore；创建方法见 3.2.2）
├── webui/                      # 浏览器仪表盘前端源码（Vue 3 + WinUIonWeb，npm run build → src/flaskserver/web）
├── docs/                       # 文档与文档图片（含操作手册、设计文档、README 截图）
│   └── images/                 # 文档图片
└── src/                        # 源码目录：主程序只从这里加载，运行时配置也在本目录生成
    ├── main.py                 # 主程序 UI：FluentWindow + 主页 + 侧边栏 + 设置
    ├── core.py                 # 公共内核（纯 Python）：日志 / 配置 / 串口与模拟器传输 / 事件 / SensorKernel / KernelRegistry
    ├── core_ui.py              # 公共 UI：主题字体 / 样式 / ChartPanel / 通用控件对话框
    ├── module_loader.py        # 传感器模块与插件扫描加载
    ├── _vendor_boot.py         # 组件库加载引导：优先内嵌、缺失回退已安装（见 3.2.3）
    ├── qfluentwidgets/         # 内嵌 WinUI3 组件库（GPLv3，随源码分发，约 4 MB）
    ├── qframelesswindow/       # 内嵌无边框窗口库（LGPLv3，FluentWindow 依赖）
    ├── darkdetect/             # 内嵌深色模式探测（BSD-3，主题「跟随系统」依赖）
    ├── _vendor/                # 内嵌库的来源说明与许可证原文
    │   ├── README.md                       # 各库版本、来源、用途与维护须知
    │   ├── qfluentwidgets-LICENSE.txt      # GPLv3 原文
    │   ├── qframelesswindow-LICENSE.txt    # LGPLv3 原文
    │   └── darkdetect-LICENSE.txt          # BSD-3 原文
    ├── test_serial.py          # 串口连接测试工具
    ├── cli.py                  # 终端命令行控制台（GUI / 无头都能用，见 6.12）
    ├── sensor_config.json      # 传感器校准配置（运行时自动生成，.gitignore）
    ├── app_config.json         # 应用配置（主题/字体/引擎/置顶/日志等，运行时生成，.gitignore）
    ├── logs.json               # 运行日志（JSON Lines，默认开启记录，.gitignore）
    ├── assets/
    │   ├── fonts/              # 内嵌字体（随程序分发，见 6.9）
    │   │   ├── MiSans-Regular.ttf              # 桌面端默认字体（小米 MiSans）
    │   │   ├── HarmonyOS_Sans_SC_Regular.ttf   # 可选内嵌字体（华为 HarmonyOS Sans SC）
    │   │   ├── HarmonyOS_Sans_SC_Regular.woff2 # 同上，网页仪表盘专用（体积约为 TTF 一半）
    │   │   └── HarmonyOS_Sans_SC_LICENSE.txt   # 华为字体许可证（随字体分发所必需）
    │   └── images/             # 运行时图标（窗口图标 / 平台 logo）
    │       ├── icon.ico        # 窗口与 exe 图标
    │       ├── gitee.svg       # 主页与设置页 Gitee logo
    │       └── gitcode.svg     # 主页与设置页 GitCode logo
    ├── flaskserver/            # 数据接口插件（HTTP + 浏览器仪表盘 + MCP，见 6.10）
    │   ├── __init__.py         # 插件生命周期（启停/局域网令牌/可用性探测）
    │   ├── server.py           # Flask 路由：REST API + 来源级鉴权 + 字体托管 + 静态仪表盘
    │   ├── mcp_server.py       # MCP stdio 代理（供 AI Agent 调用，需单独装 mcp）
    │   ├── README.md           # 插件接口文档（端点一览 / curl 示例 / MCP 配置）
    │   └── web/                # 仪表盘前端（由 webui/ 构建生成，零 CDN，离线可用）
    │       ├── index.html      # 桌面版入口（Vue 3 + WinUIonWeb）
    │       ├── assets/         # 构建产物（JS / CSS）
    │       ├── icon.svg        # 仪表盘图标
    │       ├── mobile.html     # 移动版入口（按 UA 自动分流）
    │       ├── mobile.css
    │       ├── mobile.js
    │       └── echarts.min.js  # 图表库（本地内置，不联网）
    └── sensors/                # 下位机固件 + 上位机 .py 同一传感器目录
        ├── README.md               # 各传感器固件与模块总览
        ├── ultrasonic/
        │   ├── README.md           # 使用说明（接线/校准/原理/FAQ）
        │   ├── ultrasonic_displacement.py  # 位移测量上位机模块
        │   ├── ultrasonic_velocity.py      # 速度测量上位机模块
        │   ├── HC-SR04esp32/HC-SR04esp32.ino        # ESP32 固件
        │   ├── HC-SR04esp8266/HC-SR04esp8266.ino    # ESP8266 固件
        │   └── csbwithbt/csbwithbt.ino              # ESP32-S3 + BLE 固件
        ├── ph/
        │   ├── README.md           # 使用说明（接线/多模式校准/电极保养/FAQ）
        │   ├── schematic.pdf       # PH 传感器原理图
        │   ├── ph_sensor.py        # pH 上位机模块
        │   └── ph_esp32/ph_esp32.ino                # ESP32-S3 固件
        ├── force/
        │   ├── README.md           # 使用说明（接线/去皮校准/串口命令/FAQ）
        │   ├── force_sensor.py     # 力/质量上位机模块
        │   ├── force/force.ino     # ESP32-S3 HX711 固件
        │   └── vendor-docs/        # HX711 商家资料（原「资料（HX711称重模块商家提供的）」）
        ├── voltage/
        │   ├── README.md           # 使用说明（接线/分压扩展/ADC配置/FAQ）
        │   ├── voltage_sensor.py   # 电压上位机模块（支持 HX711 / ADS1115 模式）
        │   ├── ESP32_Voltage_Sensor/ESP32_Voltage_Sensor.ino  # ESP32-S3 内置 ADC 固件
        │   ├── HX711_Voltage/HX711_Voltage.ino                # HX711 24 位 ADC 固件
        │   └── ADS1115_Voltage/ADS1115_Voltage.ino            # ADS1115 16 位 ADC 固件
        ├── current/                # ACS712 电流（5A/20A/30A，AC/DC，零点校准/去皮）
        │   ├── README.md           # 使用说明（接线/量程/零点校准/FAQ）
        │   ├── current_sensor.py   # 电流上位机模块（5A/20A/30A 量程，AC/DC）
        │   └── ESP32_ADC_Raw_Data/ESP32_ADC_Raw_Data.ino      # ESP32-S3 固件
        └── electronics/            # 欧姆定律 + 电功率（上位机模块开发中）
            ├── README.md           # 使用说明（接线/校准/双板接线）
            ├── VI_ESP32_ADC/VI_ESP32_ADC.ino   # 电压(内置ADC)+ACS712电流 一体固件
            ├── VI_ADS1115/VI_ADS1115.ino       # 电压(ADS1115 16位)+ACS712电流 一体固件
            ├── VI_HX711/VI_HX711.ino           # 电压(HX711 24位)+ACS712电流 一体固件
            ├── V_ESP32_ADC/V_ESP32_ADC.ino     # 双板分测：电压板（内置 ADC）
            ├── V_ADS1115/V_ADS1115.ino         # 双板分测：电压板（ADS1115 16 位）
            ├── V_HX711/V_HX711.ino             # 双板分测：电压板（HX711 24 位）
            └── I_ACS712/I_ACS712.ino           # 双板分测：电流板（ACS712）
```

> 模块加载机制、内核 `PLUGIN` 声明格式与添加新模块的完整教程请参考 [AGENTS.md](AGENTS.md)。

## 6.使用方法

### 6.1.启动软件

```bash
python ./src/main.py
```

### 6.2.通用操作流程

1. 通过 USB 连接开发板到电脑
2. 在软件左侧选择对应传感器模块
3. 点击"刷新"选择 COM 端口，点击"连接"
4. （可选）**去皮 / 零点校准**：连接后即有实时数据，不必先开始采集。力传感器在"校准与去皮"卡、电压传感器在图表卡左侧、电流传感器在"ACS712 参数"卡（设置区）内，点一下就以当前读数归零；**可以反复点**，每次都以最新读数重新归零、不会叠加，用来消除零点漂移很顺手
5. 点击"开始采集"实时显示数据与曲线
6. 点击"停止采集"结束
7. 点击"保存数据"导出为 CSV 文件

> 想去掉漂移或换量程后重新归零，随时再点一次"去皮"即可；已有数据会按新零点自动重算，曲线同步归零。

### 6.3.切换绘图引擎

进入 **设置 → 个性化 → 图表引擎** 切换，换完之后已经画出来的曲线会自动重画，不用重新采集；选择存在配置里，下次启动还是这个引擎。

| 引擎 | 特点 |
|------|------|
| **pyqtgraph（默认）** | 能缩放拖动，鼠标放上去显示数值，实时监视用它最合适；图表分析面板也只有它有 |
| matplotlib | 出图好看，但没有分析面板（主要是我懒，懒得搞了，哈哈） |

### 6.4.图表分析

图表卡左侧有个分析栏，pyqtgraph 下才会出现，matplotlib 下没有。里面这几项：

- 视图窗口：选"显示整个范围"或"滚动窗口"，滚动窗口只留最近 N 秒的数据，0.1 秒到 3 小时都能填
- 曲线拟合：线性、二次、三次、对数、幂函数五种，拟合线用同色虚线叠在图上，方程和 R² 标在左上角，R² 越接近 1 说明拟合得越准；定义域外的点不参与
- 离群点剔除：在当前数据上重新拟合，去掉残差最大的前 x%（默认 5%），剔错了可以多级撤销；只影响显示和拟合，原始数据不动
- 清除离散点：把拟合时叠的散点层清掉，重新选一个拟合方式就恢复

### 6.5.引擎缺失时的表现（程序不会崩溃，数据采集/保存不受影响）：
- 未安装的引擎在设置页下拉框中**灰显不可点击**（标注"未安装"）
- 配置的引擎被卸载时，启动自动降级到另一个可用引擎
- 两个引擎都未安装时，图表区域显示"未检测到图表引擎"占位提示，安装后重启即可恢复绘图

### 6.6.pyserial 未安装时的表现（程序不会崩溃，模拟器模式不受影响）：
- 启动时控制台打印缺失提示，各传感器模块自动切换到"模拟器"模式
- 串口下拉框显示"未安装 pyserial"占位；手动选择串口模式并连接时，弹窗提示安装命令 `pip install pyserial`
- 安装后重启程序即可恢复串口连接功能

### 6.7.AI 分析实验。
> 想要让 Agent 自主完成采集与分析（而不只是对话式问答），见 6.11：本项目已提供 MCP 服务，Claude / Cursor / OpenCode / DSH 等客户端可直接接入。

采集到数据后，点击图表卡右上角「**AI分析实验**」，可填写本次实验的**实验名称、实验目的、实验条件与备注（均为选填，留空直接开始）**——信息按模块记住，下次进入自动预填；确认后进入对话窗口：

- 每轮提问自动附带当前最新数据与实验参数，可直接问：总结趋势、判断异常点、推荐拟合函数、分析误差来源、给出改进建议
- AI 回复按 **Markdown 富文本**渲染（标题 / 列表 / 粗体 / 代码 / 表格 / 链接），链接点击仅放行 http/https；用户输入保持原文显示
- 每个传感器模块内置**专属系统提示词**（测量原理 / 数据特征 / 误差来源 / 分析要求），可在窗口「设置 → **模块预置系统提示词**」中查看并修改（仅对当前模块生效，「恢复默认」还原内置内容）
- 窗口右上角「设置」配置 API 端点 / Key / 模型（任意 OpenAI 兼容 `/chat/completions` 端点，如 DeepSeek、通义、本地 Ollama），可调温度、最大输出、数据行上限与自定义提示词
- 「实验信息」可随时修改本次实验信息，「同步数据」「清空对话」管理会话

> 数据只发送到你自己配置的端点；未配置端点时可在窗口内点击「设置」填写。

> 各模块的具体接线、校准步骤和实验方法请参考对应的模块 README。

### 6.8.运行日志（排障用）

运行日志**始终在控制台显示**（启动信息、模块加载、配置读写、连接/采集/校准等提示照常输出）；**设置 → 个性化 → 运行日志**开关（**默认开启**）决定是否同时写入项目目录下的 `logs.json`（JSON Lines 格式，每行一个 JSON 对象，跨次运行追加）。

![image.png](https://raw.gitcode.com/user-images/assets/9825261/3211fb3d-8d7c-41de-9d1e-531a1c0d4999/image.png 'image.png')
![image.png](https://raw.gitcode.com/user-images/assets/9825261/4d512b66-a5de-4b75-b9e0-03ed314908d9/image.png 'image.png')

- **详细度**（同时作用于控制台与日志文件，默认「标准」）：
  - 简略：只记录警告与错误（连接失败、依赖缺失等）
  - 标准（默认）：记录应用事件（模块加载、连接/断开、开始/停止采集、校准、保存/清空、引擎切换、AI 请求等）
  - 详细：再记录串口原始数据等调试信息（数据量大，长采集时建议配合上限）
- **最大条数**：`logs.json` 最多保留的记录条数（默认 5000），超出后自动裁剪最旧记录
- 「打开日志」按钮用系统默认程序打开 `logs.json`（未开启或尚无记录时弹提示）
- 控制台输出带 `[时:分:秒.毫秒] [级别] 模块` 前缀；`logs.json` 与 `sensor_config.json` 一样是本机运行数据，已在 `.gitignore` 中忽略

### 6.9.应用字体（可自定义，含内嵌字体）

界面默认使用**内嵌的 MiSans 字体**（./src/assets/fonts/MiSans-Regular.ttf，小米出品，免费商用）。字体会随程序一起分发并在启动时注册进 Qt，所以**换电脑、换系统都不依赖本机装过该字体**，显示效果始终一致。

想换字体：进入 **设置 → 外观 → 应用字体 → 「选择…」**，会打开一个仿 Word 的字体选择器——列出系统里**已安装的全部字体**（Qt 直接给出中文名，如微软雅黑／宋体／楷体／隶书），每条用**该字体自身的字形**渲染，支持搜索与实时预览。选中即生效，无需重启，并写入 `app_config.json` 的 `General.FontFamily` 下次沿用。
![image.png](https://raw.gitcode.com/user-images/assets/9825261/89ad74e4-455a-4c1e-9705-e425c5e06373/image.png 'image.png')
> - 除 MiSans 外还内嵌了 **HarmonyOS Sans SC**（华为，含许可证），在字体选择器里带「（内嵌）」标记，属于"任何机器上都有"的稳妥选择。
>   ⚠️ 注意必须用 **SC** 版本：`HarmonyOS_Sans/` 目录下的 `HarmonyOS_Sans_Regular.ttf` 是纯拉丁面（仅 874 个码位、不含任何汉字），拿它当中文字体会整片回退到系统字体。
> - **数据记录区与原始数据读数固定使用等宽字体**（Cascadia Code），不随此项切换——等宽才能保证数字对齐。
> - 图表坐标轴文字会跟随新字体重绘。

### 6.9.1.无头模式（无 GUI，仅浏览器访问）

不想装 / 装不了 Qt（服务器、Docker、树莓派、无显示器环境）时，可以只启动内核 + HTTP 数据接口，用浏览器访问仪表盘——这就是**无头模式**。入口是 `src/headless.py`，**完全不 import PySide6 / qfluentwidgets / core_ui**，内核加载与 MCP 的 local 后端共用同一套逻辑（只加载 `_kernel*.py`，不碰 View 文件）。

```bash
pip install flask        # 无头模式下 flask 是必需依赖（不再是可选插件）
```

三种启动方式，效果完全一样（工作目录都必须是项目根目录）：

```bash
python src/headless.py        # 直接跑无头入口
python src/main.py headless   # 给主程序加 headless 参数，会在导入 Qt 之前分流到无头
python src/start.py           # 交互式启动器：菜单选 1) GUI / 2) 无头 / 3) 命令行
python src/start.py headless  # 启动器带参数，跳过菜单直接进无头
python src/start.py gui       # 同理直接进 GUI
```

> `start.py` 是零第三方依赖的启动器，用它拉起 GUI 或无头时用**独立子进程**，两套 import（Qt / Flask）互不污染。直接双击 `start.py` 也能用。

启动后浏览器打开 `http://127.0.0.1:8765`，界面与桌面端的网页仪表盘完全一致（实时曲线、模块控制、连接管理、参数卡）。

**自动打开浏览器**：启动成功后会自动用系统默认浏览器打开仪表盘（Windows / macOS 及带图形桌面的 Linux；`CI` 环境、无桌面的 Linux、监听非回环地址时默认不弹）。可用 `PCD_OPEN_BROWSER=1` 强制打开 / `PCD_OPEN_BROWSER=0` 关闭；非交互子进程（如 `start.py` 拉起）同样生效。

MCP 仍可接：`PCD_BACKEND=http PCD_API_BASE=http://127.0.0.1:8765` 指向本服务即可，Agent 与浏览器操作的是同一份内核状态。

**终端交互命令**：在终端直接敲命令即可（stdin 是终端时自动启用，`PCD_INTERACTIVE=1/0` 可强制开/关）：

```
status                             服务与鉴权状态
modules                            模块列表（key / 连接 / 采集 / 点数）
collect <key> <start|stop|toggle>  启停采集
lan on|off|status                  开关局域网访问（重新绑定监听地址）
token                              显示密钥状态（不回读明文）
token regen                        重生局域网密钥并打印到终端
help / quit                        帮助 / 退出
```

局域网访问可在 **CLI**（`lan on` / `lan off`）和 **WebUI**（开始菜单 → 局域网访问开关）两处切换，效果一致：服务会在约 0.5 s 内重新绑定 `127.0.0.1` ↔ `0.0.0.0`，端口不变，令牌按需生成。

启动时终端会打印局域网地址与访问密钥；`token regen` 可随时换密钥并把新值打到终端（网页端 `/api/token/regenerate` 走同一套逻辑）。非交互场景（如 Docker 日志、`start.py` 子进程）自动退化为纯服务模式，按 `Ctrl+C` 退出。

**环境变量**（都不设就是本机回环、免密钥）：

| 变量 | 默认 | 说明 |
|---|---|---|
| `PCD_HEADLESS_HOST` | `127.0.0.1` | 设 `0.0.0.0` 允许局域网设备访问 |
| `PCD_HEADLESS_PORT` | `8765` | 端口 |
| `PCD_TOKEN` | 空 | 局域网令牌；回环访问永远免密钥。局域网开启鉴权但没设时会自动生成并打印在控制台 |
| `PCD_AUTH` | `1` | 局域网是否鉴权：`0` 表示关闭（同网段免令牌，仅限可信网络） |
| `PCD_CORS` | `0` | 是否允许跨域 |
| `PCD_SENSORS_DIR` | `src/sensors` | 传感器目录 |
| `PCD_LOG` | `0` | 设为 `1` 打开内核详细日志 |
| `PCD_INTERACTIVE` | 自动 | 强制交互命令控制台：`1` 开 / `0` 关；缺省按 stdin 是否终端判断 |
| `PCD_OPEN_BROWSER` | 自动 | 启动后是否自动打开浏览器：`1` 开 / `0` 关；缺省本机回环监听、有桌面且非 CI 时自动打开 |

局域网示例（控制台会打印局域网地址与密钥）：

```bash
PCD_HEADLESS_HOST=0.0.0.0 PCD_TOKEN=mysecret python src/headless.py
# 局域网设备访问 http://<本机IP>:8765，地址栏带 ?token=mysecret
```

> 无头模式与桌面端**不要同时连同一个串口**：串口是独占资源。要么只跑无头服务，要么桌面端开着时用 `http` 后端让两者共享同一份状态（见 6.11）。网页字体设置用默认值（无头不加载 `core_ui`），但**运行日志设置会持久化到 `app_config.json`**，与桌面端共用；令牌重生只在本次运行有效。

### 6.10.数据接口与浏览器仪表盘（flaskserver）
![image.png](https://raw.gitcode.com/user-images/assets/9825261/f90dec07-d72d-49e6-b33b-defa0a472f4f/image.png 'image.png')
把实验数据开放给 **AI Agent**（REST / MCP）与**浏览器仪表盘**。这是**可选插件**：删掉整个 `./src/flaskserver/` 目录，主程序行为完全不变（主页卡片消失、不占端口）。
**开启**：程序启动时会**自动**在 `http://127.0.0.1:8765` 开启本地数据接口（只绑回环，不需要密钥，可在设置页「数据接口 → 启动时自动开启」关掉）；主页「数据接口」卡片点「在浏览器打开」即为实时仪表盘。要跨机器访问再打开「局域网访问」。
![image.png](https://raw.gitcode.com/user-images/assets/9825261/55356cfd-de46-44d8-bc32-f472ef38535a/image.png 'image.png')
![QQ_1791700657467.png](https://raw.gitcode.com/user-images/assets/9825261/11b6548a-4571-489c-afa3-8a1a1d7778d3/QQ_1791700657467.png 'QQ_1791700657467.png')
| 能力 | 说明 |
|------|------|
| **浏览器仪表盘** | 桌面式界面（窗口／任务栏／开始菜单），实时曲线、模块控制、连接管理（串口／模拟器，与主程序复用同一套逻辑） |
| **实时双向同步** | 桌面端与网页端操作的是同一份内核状态：任一端改名/改色/换模式/改采样间隔/校准/显隐/增删通道/启停采集，另一端立即刷新（桌面 ≈10–20 ms，网页走 SSE 推送） |
| **仪表盘登录** | **本机回环访问免密钥**，打开即进桌面；只有从局域网打开且开启鉴权时才显示登录页，登录后地址栏自动带 `?token=`，刷新或分享链接可直接进入 |
| **REST API** | `/api/health`、`/api/modules`、`/api/modules/<key>`、`/series`、`/channels/<cid>/raw`（原始值快照）、`/channels/<cid>/raw/stream`（SSE/NDJSON 原始值流）、`/export.csv`、`/events`，以及 `collect`／`command`／`params` 控制端点 |
| **运行日志设置** | 仪表盘 **开始菜单 → 运行日志** 可开关「写入 logs.json」、调详细度（简略/标准/详细）与最大条数、一键下载日志；与桌面端设置页共用 `app_config.json`，即时生效（见 6.10.1） |
| **MCP 服务** | `./src/flaskserver/mcp_server.py` 按 **MCP 2026-07-28** 暴露 13 个工具（读状态／改参数／采集／校准／导出／生成报告）；支持 `http`（连桌面端）与 `local`（进程内直连内核，无 GUI）两种后端；每个工具统一回传 `ok/error/hint/state` |

同步机制：`KernelRegistry` 订阅每个传感器内核的事件总线，写入带单调序号的环形日志，
再通过 `GET /api/events`（SSE）广播给所有网页客户端；断线可用 `Last-Event-ID` 续传，
落后太多会收到 `event: reset` 让前端整页重拉。高频采样合并为「有新数据」通知
（每路最多 2 次/秒），网页在推送正常时自动跳过 1 s 轮询，掉线后回落到轮询兜底。

仪表盘的**默认字体是内嵌的 HarmonyOS Sans SC**（`./src/assets/fonts/*.woff2`，由服务端 `/font.css` + `/font-file` 提供）——手机等**从未安装该字体**的设备打开也能正常显示。在仪表盘 **开始菜单 → 外观 → 字体** 里可随时切换，选择保存在服务端（`app_config.json` 的 `WebDashboard.FontFamily`），因此局域网内多台设备、多个浏览器表现一致，且与桌面端的「应用字体」互不干扰。

#### 6.10.1.网页端运行日志设置

仪表盘 **开始菜单 → 运行日志** 与桌面端设置页的「运行日志」卡片共用同一份 `app_config.json`（`General.LogEnabled/LogLevel/LogMaxEntries`），任一端改动即时生效：

- **开关**：是否把运行日志写入项目目录 `logs.json`；控制台始终显示日志，开关只决定落盘与否
- **详细度**：简略（仅警告/错误）／标准（应用事件，默认）／详细（含串口原始数据）
- **最大条数**：`logs.json` 最多保留条数（100~200000，超出自动裁剪最旧记录）
- **下载日志**：一键下载 `logs.json`（局域网来源需带密钥）

对应 API：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/settings/log` | 读当前日志设置 + 日志文件路径/大小/是否存在 |
| POST | `/api/settings/log` | 写设置，如 `{"enabled":true,"level":"info","max_entries":5000}`；先持久化再即时生效 |
| GET | `/api/logs/download` | 下载 `logs.json`（无日志时 404） |

> 写日志设置需要令牌时只对局域网来源生效；本机回环免令牌。无头模式没有 `core_ui`，日志配置由服务端用标准库直接读写 `app_config.json`（临时文件 + 原子替换），因此桌面端与网页端改的是同一份、不会互相覆盖。

⚠️ 「局域网访问」开关会把监听地址改为 `0.0.0.0`（手机／其他电脑可访问）。**令牌只约束局域网来源：本机回环永远免密钥；局域网默认要密钥，也可以在卡片里显式关掉——关掉后同网段任何设备都能控制实验，请仅在可信网络中这样做。**

```bash
pip install flask          # 插件依赖（可选；未装时主页「数据接口」卡片灰显，程序照常运行）
pip install -U "mcp>=2.3"  # 仅 MCP 服务需要（1.x 不支持 2026-07-28 规范）；uv 用户改用 uv sync --extra mcp
```

### 6.11.在 AI Agent 里接入 MCP（三步）

MCP 让 Claude Desktop / Cursor / Claude Code / OpenCode 这类客户端能**自己**看模块、改参数、开采集、等数据、出报告。整个链路上桌面端只负责采数，Agent 通过 MCP 操作同一个内核。

**第 1 步：装 Python 依赖**（MCP 服务是独立 Python 进程，不能用打包好的 exe 代替）

`mcp` 是可选依赖，默认不会随主程序安装，需要手动补上：

```bash
# pip / 虚拟环境用户
pip install -U "mcp>=2.3"   # 必须 2.3+，1.x 没有 2026-07-28 规范
pip install pyserial        # 只有 local 后端直连串口才需要

# uv 用户（在项目根目录）
uv sync --extra mcp         # 会额外装上 mcp>=2.3；不带 --extra mcp 时不会装
```

**第 2 步：确认数据接口已开启（本机免密钥）**

程序启动即已在本机 `127.0.0.1:8765` 开启服务，**回环访问不需要密钥**，`PCD_TOKEN` 可以留空。
只有把 MCP 指到**另一台电脑**时才需要「数据接口」卡片里「局域网访问」的密钥。

**第 3 步：写客户端配置**

Claude Desktop（Windows：`%APPDATA%\Claude\claude_desktop_config.json`；macOS：`~/Library/Application Support/Claude/claude_desktop_config.json`）、Cursor（`~/.cursor/mcp.json`）等通用格式：

```json
{
  "mcpServers": {
    "physchem": {
      "command": "python",
      "args": ["D:\\PhysChem-DigitizerP\\src\\flaskserver\\mcp_server.py"],
      "env": {
        "PCD_BACKEND": "http",
        "PCD_API_BASE": "http://127.0.0.1:8765"
      }
    }
  }
}
```

> 连本机时 `PCD_TOKEN` 可以不写（回环免密钥）；`PCD_API_BASE` 指向另一台电脑的局域网地址时
> 才需要加上 `"PCD_TOKEN": "局域网密钥"`。

> Windows 路径要双写反斜杠；`command` 建议写 Python 绝对路径（如
> `C:\\Users\\me\\AppData\\Local\\Programs\\Python\\Python312\\python.exe`），
> 避开 Microsoft Store 的假 `python`。Linux/macOS 用 `/path/to/src/flaskserver/mcp_server.py`。

Claude Code 用一条命令即可：

```bash
claude mcp add physchem \
  -e PCD_BACKEND=http -e PCD_API_BASE=http://127.0.0.1:8765 \
  -- python /path/to/src/flaskserver/mcp_server.py
```

**三种场景只改 `env`**：

| 场景 | `PCD_BACKEND` | `PCD_API_BASE` | `PCD_TOKEN` |
|---|---|---|---|
| 桌面端开着（推荐） | `http` | `http://127.0.0.1:8765` | 可留空（回环免密钥） |
| Agent 在另一台电脑 | `http` | `http://<桌面端IP>:8765` | 必填（局域网读也要） |
| 没有桌面端（服务器/CI） | `local` | 不填 | 不填 |

**验证**：重启客户端，问它「列一下有哪些传感器模块」。回 8 个模块即接通
（超声波位移、超声波速度、pH、温度、力、电压、电流、电学综合）。报错对照：

| 现象 | 原因 | 处理 |
|---|---|---|
| `upstream_unreachable` | 桌面端数据接口没起来 / 端口不对 | 检查设置页「数据接口」开关，核对 `PCD_API_BASE` |
| `unauthorized` | 局域网来源但密钥没填或已重置 | 重新复制「局域网密钥」到 `PCD_TOKEN` |
| `port_in_use` | 串口正被桌面端占用 | 正常现象：改用 `http` 后端共享，别用 `local` 直连 |
| 启动即退出并提示缺 `mcp` | 装到了 1.x 或没装 | `pip install -U "mcp>=2.3"` |

> `local` 后端会在 MCP 进程内自己驱动内核，**会独占串口**，不要和桌面端同时连同一台设备。
> 桌面端已经在采数时，一律用 `http`，让网页端和 Agent 共用桌面端那一份数据。

#### 接上之后怎么用（典型流程）

Agent 拿到 MCP 后，按下面的顺序调用即可跑完一次实验；把这句话发给它就行：

> 「用 physchem 这个 MCP：先看有哪些模块，用**模拟器**接上 pH 传感器，开始采集，等到 20 个点，读一下当前值和统计，然后生成一份报告。」

对应的工具链（都能在客户端里看到参数说明）：

```
list_modules            # 拿到模块 key，如 ph_sensor
get_status              # 看连接状态 + 可用动作 actions[].params
connect_device(mode="模拟器")          # 无硬件时用模拟器；有硬件用 mode="串口", port="COM3"
set_parameter(sample_interval_ms=100)  # 可选：调快采样
control_collect(action="start")        # 开始采集，回传 before/after 确认真的开始
wait_for_data(min_points=20, timeout_s=30)  # 阻塞等待，别用 get_reading 反复轮询
get_reading / summarize                # 当前读数（含波动率、是否稳定）/ 统计摘要
control_collect(action="stop")         # 停止采集
make_report(...)                       # 生成 Markdown + 自包含 HTML 报告
```

要点：

- **以返回的 `state` 为准**：每个写工具都会回传操作后的真实状态，`effective`/`mismatch` 告诉你命令是否真的生效，不要只看"命令已下发"。
- **等数据用 `wait_for_data`**：它会一直等到点数达标或读数稳定；`reason=stalled` 表示点数不再增长（可能是断电/拔线），不是"稳定"。
- **读数稳定性看 `get_reading` 的 `stable`**：内部按最近窗口的相对标准差判断（默认阈值 2%）。
- **原始数据用 `get_series`，全量数据用 `export_csv`**：`get_series` 默认只给 200 点且是等距降采样，不要用它拉全量。
- **破坏性操作会标注**：`calibrate` / `send_command` 带 `destructiveHint`，客户端可能要求你确认；改校准会改变后续所有读数。

#### 在 DSH（DeepSeek Harness）里接入

DSH 通过**配置型 bundle** 挂 MCP 客户端，不写一行代码。两种传输都能用：

**方式 A：stdio（推荐，和上面的 `mcpServers` 配置等价）**——建一个 bundle 目录，放两个文件：

`package.json`：

```json
{
  "name": "@local/physchem-mcp",
  "version": "1.0.0",
  "private": true,
  "type": "module",
  "files": ["cordis.patch.yml"],
  "dsh": { "bundle": { "patch": "./cordis.patch.yml" } }
}
```

`cordis.patch.yml`：

```yaml
- insert:
    - id: physchem-mcp
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: physchem
        transport: stdio
        command: C:/Users/me/AppData/Local/Programs/Python/Python312/python.exe
        args:
          - D:/PhysChem-DigitizerP/src/flaskserver/mcp_server.py
        env:
          PCD_BACKEND: http
          PCD_API_BASE: http://127.0.0.1:8765
        failOnStartupError: true
```

然后用 `plugin_manager` 安装该目录，或让 DSH 助手安装。装好后 Agent 会多出 `mcp__physchem__list_modules`、`mcp__physchem__get_status` 等工具，问一句「列一下传感器模块」能回 6 个即接通。

**方式 B：streamable-http（多个 Agent 共享一个 MCP 进程）**——先把服务起成 HTTP 传输：

```bash
PCD_MCP_TRANSPORT=streamable-http PCD_MCP_PORT=8766 python src/flaskserver/mcp_server.py
```

再把 `cordis.patch.yml` 的 `config` 换成：

```yaml
      config:
        serverName: physchem
        transport: streamable-http
        url: http://127.0.0.1:8766/mcp
        failOnStartupError: true
```

> Windows 路径在 YAML 里直接用正斜杠（Python 完全接受，避免反斜杠转义问题）；`command` 写装了 `mcp>=2.3` 的 Python 绝对路径，避开 Microsoft Store 的假 `python`。连本机时 `env` 里不用写 `PCD_TOKEN`（回环免密钥）；指到另一台电脑时再补 `PCD_TOKEN: <局域网密钥>`。凭据建议用 DSH 的 Loader `!!js` 引用，别把密钥硬写进 bundle。

完整的端点清单、curl 示例、工具说明见 [src/flaskserver/README.md](src/flaskserver/README.md)。

### 6.12.命令行控制（GUI 也能用 CLI）

除了点界面，也可以直接在终端敲命令。几种进入方式操作的都是**同一份内核状态**——终端里改的参数、启停的采集，桌面端和网页端立刻同步（反过来也一样）。

| 场景 | 命令 |
|---|---|
| 另开一个终端，操作正在运行的 GUI | `python src/cli.py` |
| 只要一条命令，执行完就退出 | `python src/cli.py modules` |
| GUI 从终端启动时，同一个终端里直接敲 | `python src/main.py --cli` |
| 不连服务，本进程直连内核（无 GUI、无 flask，会独占串口） | `python src/cli.py --local modules` |
| 用启动器菜单（3 号） | `python src/start.py cli` |

> GUI 模式**默认就会带上命令行**：只要你是从终端 `python src/main.py` 启动的（stdin 是终端），
> 窗口出来后终端里就能直接敲 `modules`、`collect ...`。双击启动或打包成窗口程序时不会启用，
> 需要时加 `--cli` 强制打开；不想要就加 `--no-cli`（或设环境变量 `PCD_INTERACTIVE=0`）。

常用命令（`help` 看全量）：

```
status                               后端与服务状态（地址 / 模块数 / 鉴权 / 串口占用）
modules                              模块列表（key / 名称 / 连接 / 采集 / 点数）
info <key>                           模块详情（通道、参数、最新读数）
actions <key>                        该模块支持的动作
collect <key> <start|stop|toggle>    启停/切换采集
clear <key>                          清空已采集的数据
interval <key> <ms>                  设置采样间隔（全部通道）
connect / disconnect <key> [通道id]  连接 / 断开（省略通道 id = 全部通道）
params <key> [键=值 ...]             读参数 / 写参数（如 params ph_sensor unit=mV）
reading <key>                        最新读数 + 最近 50 点的均值/极值
series <key> [点数]                  最近 N 个数据点
csv <key> [文件路径]                 导出 CSV（默认当前目录）
lan on|off|status                    局域网访问开关（会重新绑定监听地址）
token [regen]                        密钥状态 / 重生局域网密钥
open                                 浏览器打开仪表盘
quit                                 退出命令行（不会关窗口）
```

无硬件时用模拟器跑通整条链路：

```bash
python src/cli.py modules                      # 先拿到 key，如 temperature_sensor
python src/cli.py connect temperature_sensor   # 按当前模式连接（默认模拟器）
python src/cli.py collect temperature_sensor start
python src/cli.py reading temperature_sensor
python src/cli.py csv temperature_sensor out.csv
```

要点：

- **默认后端是 `http`**：连 `http://127.0.0.1:8765`（桌面端启动时自动开启的数据接口）。
  端口改过就 `--port <端口>`，或直接 `--url http://IP:端口`。
- **本机回环免密钥**；只有指到另一台电脑的局域网地址时才需要 `--token <密钥>`（或环境变量 `PCD_TOKEN`）。
- **`--local` 直连内核**：不需要 GUI / flask，但会**独占串口**，别和桌面端同时连同一台设备。
- 命令行的 `quit` 只退出命令行本身，桌面端窗口与采集不受影响。
- 一次性命令的退出码：成功 `0`、失败 `1`，可直接写进脚本判断。
- 命令行不依赖 `core_ui`，因此**不会碰任何 Qt 控件**：全部走 `core.KernelRegistry`（进程内）或 REST 接口（跨进程）。

## 7.故障排除

### 7.1.快速诊断

```bash
python ./src/test_serial.py
```

### 7.2.常见问题

| 问题 | 原因 | 解决方案 |
|------|------|----------|
| 找不到串口 | 驱动未安装/USB 未连接 | 安装 CH340G/CP210x 驱动，重新插拔 USB |
| 串口下拉框显示"未安装 pyserial" | pyserial 未安装 | `pip install pyserial` 后重启程序（期间可用模拟器模式） |
| 连接后无数据 | 波特率错误/固件未上传 | 确认波特率 115200，重新上传固件 |
| 数据跳变异常 | 传感器干扰/接线松动 | 检查接线，远离干扰源 |
| 图表不显示 / 显示"未检测到图表引擎" | 绘图引擎未安装 | `pip install matplotlib pyqtgraph`（至少其一）后重启 |
| 需要排查问题 / 记录运行日志 | 日志文件默认不写盘 | 设置 → 个性化 → 开启「运行日志」，再用「打开日志」查看 `logs.json`（控制台始终有输出） |
| 界面字体不是 MiSans | 内嵌字体文件缺失，或配置里选了其他字体 | 确认 `./src/assets/fonts/MiSans-Regular.ttf` 存在（打包分发时该目录须一并带上）；再在 设置 → 外观 → 应用字体 中选回 MiSans |
| 仪表盘中文显示成方块 | 内嵌网页字体未随包分发 | 确认 `./src/assets/fonts/HarmonyOS_Sans_SC_Regular.woff2` 存在；缺失时服务端 `/font.css` 返回空样式并回退系统字体 |
| 主页「数据接口」卡片灰显 | flask 未安装 | `pip install flask` 后重启程序 |
| 仪表盘能打开但图表空白 | 打包时漏收 `../src/flaskserver/web/echarts.min.js` | 用仓库内的 `PhysChem-DigitizerP.spec` 重新打包（插件目录是整目录收集的） |
| 打包后模块卡片/侧边栏图标变成文字 | 打包时漏收各模块目录下的 `assets/*.svg`（`main.module_icon_path()` 按模块文件同级 `assets/` 取图） | 用仓库内的 `PhysChem-DigitizerP.spec` 重新打包（已整目录收集 `src/sensors/*/assets/`）；也可直接把 svg 复制到产物 `_internal/sensors/<模块>/assets/` 下免重打包 |
| Linux 预打包版启动报 `ImportError: libEGL.so.1` | 系统没装 `libegl1`（PyInstaller 不打包系统图形栈，而 `libQt6Gui` 硬依赖它） | **首选 `sudo apt install libegl1`**（或 `sudo dnf install mesa-libEGL`）；装不了（无 root / 精简容器 / 离线）再用包根的 `./run-linux.sh`，它会自动启用 `_internal/gl_fallback` 兜底库（详见 3.1.3） |
| 启动报 `ModuleNotFoundError: qfluentwidgets` | `src/` 下的内嵌组件库目录被删了，且 pip 也没装 | 从仓库恢复 `src/qfluentwidgets`、`src/qframelesswindow`、`src/darkdetect` 三个目录；或 `pip install PySide6-Fluent-Widgets` 走回退路径 |
| 组件库版本不对 / 界面控件异常 | `src/` 内嵌副本与 pip 已装版本混用 | 内嵌存在时永远用内嵌。想用 pip 的新版，把 `src/` 里那三个目录临时挪走；想回内嵌版挪回来（详见 3.2.3） |

## 8.技术文档

- **[AGENTS.md](AGENTS.md)** — 开发者指南
- **[传感器总览](src/sensors/README.md)** — 各传感器固件与上位机模块对照表
- **[超声波位移传感器](src/sensors/ultrasonic/README.md)** 
- **[pH 传感器](src/sensors/ph/README.md)** 
- **[温度传感器](src/sensors/temperature/README.md)**
- **[力传感器](src/sensors/force/README.md)** 
- **[电压传感器](src/sensors/voltage/README.md)** 
- **[电流传感器](src/sensors/current/README.md)** 

## 9.扩展开发

新增传感器**无需修改 `./src/main.py`**，只需 2 步：

1. 在 `./src/sensors/` 下新建子目录，放入 `.ino`、View `.py` 与纯 Python 内核 `_kernel*.py`
2. 在内核文件里声明 `PLUGIN = PluginSpec(...)`（元数据、侧边栏/主页/设置位置、搜索别名）：

```python
from core import (
    PluginSpec, UiSpec, SidebarPlacement, HomePlacement, SettingsPlacement,
)

PLUGIN = PluginSpec(
    id='temperature_sensor',
    name='温度传感器',
    description='DS18B20 温度采集与换算',
    icon='T',
    icon_file='icon.svg',
    category='physics',
    view='temperature_sensor.py:TemperatureSensorWidget',
    search_aliases=('temperature', 'DS18B20', '测温'),
    ui=UiSpec(
        sidebar=SidebarPlacement(show=True, order=50),
        home=HomePlacement(show=True, group='physics', order=50),
        settings=SettingsPlacement(show=False),
    ),
)
```

重启 `./src/main.py` 即自动出现在侧边栏 + 主页卡片 + 内容栈。

GUI 位置全部由 `UiSpec` 声明驱动：

| 声明 | 作用 |
|------|------|
| `SidebarPlacement(show, position='top'|'bottom', order=100, label='')` | 侧边栏入口与排序/位置 |
| `HomePlacement(show, slot='grid'|'rail', group='', order=100, description='', title='', icon='', builder='')` | 主页左栏磁贴或右栏插件卡片；`rail` 必须提供 `builder` |
| `SettingsPlacement(show, title='', section='', order=100, builder='')` | 设置页追加分组；`show=True` 时通过 `builder` 懒加载 `SettingCardGroup` |
| `WebPlacement(show, order=100)` / `McpPlacement(show=True)` | 网页仪表盘/MCP 暴露声明 |

插件 GUI 通过 `builder='相对路径.py:函数名'` 懒加载，函数签名：

```python
# 设置页分组
def build_group(parent, ctx=None):
    ...
    return group          # 通常为 SettingCardGroup

# 主页右栏卡片
def build_card(parent=None, ctx=None):
    ...
    return card           # 通常为 core_ui.FluentCard 子类
```

`ctx` 提供 `window`、`app_cfg`、`log`、`load_ui_builder`、`plugin_spec`、`plugin`（系统插件实例）、
`home` / `settings` 放置声明与 `base_dir`；`home_page` 仅在右栏卡片中提供。builder 只在桌面 GUI
真正需要界面时加载，内核文件与无头模式不会导入 Qt。

声明完成后可运行离屏回归测试（临时目录叠加一个模拟模块，不改仓库文件）：

```bash
QT_QPA_PLATFORM=offscreen python tests/test_plugin_declarations.py
```

> 完整字段说明、进程/线程与组件选型等注意事项请参考 [AGENTS.md](AGENTS.md)；各模块目录与固件约定见 [src/sensors/README.md](src/sensors/README.md)。

## 10.软件界面

![image.png](https://raw.gitcode.com/user-images/assets/9825261/3e00825c-91b8-4bd9-886e-906789cb35e9/image.png 'image.png')主页
![image.png](https://raw.gitcode.com/user-images/assets/9825261/c254bb69-be5c-4167-b98f-1f3c27dfa85d/image.png 'image.png')ph
![image.png](https://raw.gitcode.com/user-images/assets/9825261/25165930-2084-4f4f-b73e-f8927aa9a410/image.png 'image.png')力
![image.png](https://raw.gitcode.com/user-images/assets/9825261/fc6b5872-f28c-4f32-b4c5-700a30463124/image.png 'image.png')
电压
![image.png](https://raw.gitcode.com/user-images/assets/9825261/ceee41f9-84b2-46df-86cb-96f9658dd43c/image.png 'image.png')温度
![image.png](https://raw.gitcode.com/user-images/assets/9825261/0ae1ace0-cf9e-4ece-9617-b2946c6574c0/image.png 'image.png')电流
![image.png](https://raw.gitcode.com/user-images/assets/9825261/372716a9-0582-4b76-8af1-e1ad2539b970/image.png 'image.png')距离
![image.png](https://raw.gitcode.com/user-images/assets/9825261/58aaf2e2-a365-4d97-b673-1bd0c73d7929/image.png 'image.png')速度
![image.png](https://raw.gitcode.com/user-images/assets/9825261/f5435d7c-54cc-4759-a0fe-bb541f72c588/image.png 'image.png')设置
## 许可证

本项目采用 `GNU General Public License v3.0 `- 详见 [LICENSE](LICENSE) 文件

##  致谢

- **硬件平台**：[ESP32](https://www.espressif.com/) / [ESP8266 Community](https://www.esp8266.com/)
- **图形界面**：[PySide6](https://www.qt.io/qt-for-python)
- **数据可视化**：[Matplotlib](https://matplotlib.org/) / [pyqtgraph](https://www.pyqtgraph.org/)
- **串口通信**：[pyserial](https://github.com/pyserial/pyserial)

##  联系方式

如有问题或建议，请提交 [GitHub Issue](https://github.com/wangzhidong2/PhysChem-DigitizerP/issues) 或 [Gitcode Issue](https://gitcode.com/wangzhidong2/PhysChem-DigitizerP/issues)。

也欢迎加入项目交流群，一起讨论与协作（QQ群：**594232082**）：

[点此加入 PhysChem-Digitizer 项目社区交流群](https://qun.qq.com/universal-share/share?ac=1&authKey=W3UYA8Yg0FZSETkgFNg0Hb7fBObSX5wzeBhEayqdJKZ%2BiJsoaIWEMKOppOefA6ZX&busi_data=eyJncm91cENvZGUiOiI1OTQyMzIwODIiLCJ0b2tlbiI6IjJBdDRTNFJ2YWE5cVUzMzhKL0dWSWR4b3EvaUt5NFhzVkcvTGJtTHNmSk5yMzN2STJFZ0dhSnM0blJmUUhJbmciLCJ1aW4iOiIzOTYxMzEzNDg1In0%3D&data=iFx39SO9DQYYORram8aG2Wubsu19mSpAmh7VnrlW_3MAEub8JdWcw2Qkgoiz39TbPspTQaNdf13fL0Sd6lPM2w&svctype=4&tempid=h5_group_info)

参与项目贡献（提交代码 / 新增传感器模块 / 反馈问题）请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 项目地址

- **GitHub**: [https://github.com/wangzhidong2/PhysChem-DigitizerP](https://github.com/wangzhidong2/PhysChem-DigitizerP)
- **Gitee**: [https://gitee.com/wangzhidong2/PhysChem-DigitizerP/](https://gitee.com/wangzhidong2/PhysChem-DigitizerP/)
- **GitCode**: [https://gitcode.com/wangzhidong2/PhysChem-DigitizerP](https://gitcode.com/wangzhidong2/PhysChem-DigitizerP)

---
