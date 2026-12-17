# EDA Bridge Runtime

<p align="center">
  <img src="plugins/eda-bridge-runtime/assets/logo.png" width="136" alt="EDA Bridge Runtime logo">
</p>

<p align="center">
  <strong>在 Keysight ADS、Ansys HFSS、Cadence Virtuoso 或嘉立创 EDA 专业版中选中内容，点击 <em>Copy for AI</em>，粘贴到已接入 Runtime 的 AI 客户端。支持卡片的桌面客户端可显示卡片，终端使用文本链接。</strong>
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong> ·
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="PyPI" src="https://img.shields.io/pypi/v/eda-bridge-runtime"></a>
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="Python" src="https://img.shields.io/pypi/pyversions/eda-bridge-runtime"></a>
  <a href="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/cottman99/eda-bridge-runtime"></a>
</p>

**60 秒看懂 Copy for AI** · 在 EDA 里选中器件、走线或曲线，复制后粘贴到对话框。不同视图的选区也能放进同一个问题。

[![下载 60 秒中文演示，横屏 MP4](https://raw.githubusercontent.com/cottman99/eda-bridge-runtime/v0.6.0a8/docs/assets/readme/copy-for-ai-60s-cn.jpg)](https://github.com/cottman99/eda-bridge-runtime/releases/download/v0.6.0a8/EDA_Bridge_Runtime_16x9_CN.mp4)

[下载横屏版 MP4](https://github.com/cottman99/eda-bridge-runtime/releases/download/v0.6.0a8/EDA_Bridge_Runtime_16x9_CN.mp4) · [下载竖屏版 MP4](https://github.com/cottman99/eda-bridge-runtime/releases/download/v0.6.0a8/EDA_Bridge_Runtime_9x16_CN.mp4)

实机问答来自 DeepSeek Harness，对话界面和图表为演示重绘。嘉立创已完成 [Connected 模式配对](https://github.com/cottman99/jlceda-agent-bridge/blob/main/README.zh-CN.md#快速上手)，核对 U1 网络名只用了选区信息。其余三例还读取了示例工作区的曲线数据或端口与报表记录。

**EDA Bridge Runtime（`v0.6.0a8`）** 是开源的 **MCP 服务端**、**MCP Resources** 宿主与 **Protocol v2** 本机/SSH 控制平面，将 **Windows、macOS 或 Linux** 主控端上的 **11 款实机核验 AI 客户端**（涵盖 **Codex Desktop & VS Code**、**DeepSeek Harness**、**Claude Desktop / Code**、**Gemini CLI**、**OpenCode**、**VS Code Chat** 等）安全连接至 **Windows / macOS / Linux** 宿主机上的 **Keysight ADS**、**Ansys Electronics Desktop（AEDT）**、**Cadence Virtuoso / Maestro / ViVA / Spectre** 与 **嘉立创 EDA 专业版（JLCEDA Pro）**。

在已连接的客户端粘贴选区，或用 **@** 选择近期记录。支持富文本引用的客户端可显示胶囊，其他客户端可能显示链接。发送前，请检查选区内容和 Agent 能读取的文件范围。

---

## 10 秒看懂核心工作流

```mermaid
flowchart LR
    A["1. 在 ADS / HFSS / Virtuoso / 嘉立创中选中对象\nCopy for AI"] -->|"原子落盘 JSON +\n原生胶囊链接 +\nlist_changed 实时推送"| B["2. 在已连接的客户端粘贴或 @\n按客户端显示卡片或文本链接"]
    B -->|"5 个 MCP 工具 + openai/mentions\nMCP Resources (eda://c/{id}, eda://live/{conn})"| C["3. Protocol v2 双通道运行时\n快通道(文档/上下文/任务) + 执行通道"]
    C --> D["只读检查 Inspect\n直接实时修改 (save_policy)\n零复制后台求解 / 按需隔离副本"]
```

| 步骤 | 工程师操作 | 底层执行机制 |
| :--- | :--- | :--- |
| **1. 捕获** | 在 ADS、AEDT 或 Virtuoso 中框选器件/几何/工程树，点击 **`Copy for AI`** | 本地生成紧凑短 ID，原子写入 `eda.context-ref/v1`（零 SDK 冷导入），复制 `[Label](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F<id>)` 并附带安全回退 HTML 片段，同时推送 `notifications/resources/list_changed` |
| **2. 组合** | 在对话框中自由粘贴多条链接，或输入 **`@`** 选取在线会话（`eda://live/…`）与近期捕获 | **Codex App & VS Code**：两步 **`@` → `EDA Bridge Runtime`** 与 **`Ctrl+V` 粘贴**均零插件直出可点击 `resourceMention` 卡片；**DeepSeek Harness**：一步 **`@`** 与 **`Ctrl+V` 粘贴**均秒变蓝色行内胶囊；**Claude / Gemini / OpenCode / VS Code Chat** 自动发现实时 **MCP Resources** |
| **3. 执行** | 让 Agent 查文档、读参数、微调原理图/版图，或后台跑电路/EM 扫描 | 只读 `eda.inspect`、默认直连当前工程 `eda.run(mode="live")`（受持久化 `save_policy` 管控：`user_approval` / `agent_decided` / `auto_save`）、零复制后台原位求解 `mode="background"`，或显式按需的有界隔离副本 `mode="copy_solve"` |

---

## 实景效果与卡片 / 链接 / `/ui` 解读指南

### 1. 原生粘贴卡片与 `@` 选择器 — Codex Desktop vs DeepSeek Harness（`DSH`）

<p align="center">
  <img src="docs/assets/readme/v05-codex-paste-cards.png" alt="Codex Desktop 输入框内 Ctrl+V 粘贴 Copy for AI 链接零插件直出可点击红色 resourceMention 卡片" width="820">
</p>

<p align="center">
  <img src="docs/assets/readme/v05-dsh-inline-chips.png" alt="在一条对话中混用本地 Keysight ADS 与远程 SSH Ansys HFSS 原生行内胶囊" width="820">
</p>

| Codex Desktop App — 两步 `@` 选择器 | DeepSeek Harness（`DSH`）— 一步 `@` 选择器 |
| :---: | :---: |
| ![Codex Desktop App 两步 @ 选择器展示红色 EDA Bridge Runtime 范围徽章、近期捕获与在线会话](docs/assets/readme/v05-codex-at-picker.png) | ![DeepSeek Harness 一步 @ 选择器在顶部 EDA 分组列出近期捕获与在线会话，底部显示绿色 EDA 控制台按钮](docs/assets/readme/v05-dsh-at-picker.png) |
| *输入 `@` → 先选 `EDA Bridge Runtime`，出现红色范围徽章后立即列出近期捕获（上方）与 `Live` 在线会话（下方）。* | *直接输入 `@` 就在顶部弹出 `EDA` 分组（同时列出近期捕获与 `Live` 会话），输入框下方带绿色 `● EDA` 管理入口。* |

#### Codex 里哪些场景会直接变卡片？（一眼看懂）

| 你从哪里复制 / 怎么选 | 进 Codex 后的样子 | AI 能不能正常识别 |
| :--- | :--- | :---: |
| **本机** ADS / HFSS / Virtuoso 点 `Copy for AI` → `Ctrl+V` | ✅ **直接变可点击卡片** | ✅ 能 |
| **`/ui` 管理网页**点 `COPY` / `COPY LIVE` → `Ctrl+V`（Windows / macOS / Linux 通用） | ✅ **直接变可点击卡片** | ✅ 能 |
| **远端 SSH 服务器** + Windows 本机运行 `eda-runtime serve --mirror-remote-clipboard` → `Ctrl+V` | ✅ **直接变可点击卡片** | ✅ 能 |
| **在 Codex 里打 `@` → 选 `EDA Bridge Runtime` → 选第一条**（Windows / macOS / Linux 通用） | ✅ **直接变可点击卡片** | ✅ 能 |
| **远程桌面（`mstsc` / RDP / VNC）**直接复制回来 → `Ctrl+V` | ⚠️ **纯文本链接**（远程桌面只传纯文字，会自动扔掉隐藏格式信息） | ✅ **一样能正常用**（`eda.context` 自动解析） |

> **日常使用记住这 2 句（Windows / macOS / Linux 主控全适用）：**
> - **在 DeepSeek Harness（`DSH`）里**：无论本机还是远程桌面，随便 **`Ctrl+V`** 或 **`@`**，全部自动变蓝色胶囊。
> - **在 Codex Desktop / Codex VS Code 里**：本机复制或 `/ui` 网页复制直接 **`Ctrl+V`** 变卡片；连远程桌面（如 `mstsc` / VNC）时直接 **`Ctrl+V`** 也能用，想要卡片就打 **`@` → `EDA Bridge Runtime`** 选最上面第一条（无需任何后台常驻剪贴板监听程序）。

### 2. 具体怎么看、怎么解读：链接、卡片与 `@` 条目解剖

```text
[HFSS 3D@lab-gpu · PatchAnt · Port1](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F9b4e10)
 │       │         │          │      │                                  └─ 规范资源 URI：eda://c/9b4e10
 │       │         │          │      └─ MCP 资源协议封装（服务名 + 百分号编码的内部 URI）
 │       │         │          └─ 选中的器件 / 端口 / 工程树节点（设计级捕获时省略）
 │       │         └─ 当前设计名或 cellview 名
 │       └─ 远程 SSH 主机别名（本机捕获时省略）
 └─ EDA 工具标识：ADS | HFSS | HFSS 3D | AEDT | Virtuoso | Maestro | ViVA
```

| 你在对话框或 `@` 列表里看到的内容 | 它代表什么 | Agent 底层实际读取的信息 |
| :--- | :--- | :--- |
| **`eda://c/<6位ID>`**（如 `HFSS 3D@lab-gpu · PatchAnt · Port1`） | **`Copy for AI` 捕获快照** | 精确解析宿主机、`(pid, port)`、工程/工作区路径、设计/cellview、选中对象列表及修订指纹 |
| **`eda://live/<连接名>`**（如 `ADS · Live (ads-local)`、`AnsysEM@lab-gpu · Live (hfss-lab-gpu)`） | **`Live` 在线会话句柄**（来自 `@` 列表或 `/ui` **`COPY LIVE`**） | 无需先点 `Copy for AI`，直接绑定该连接上当前已打开的实时 EDA 窗口 |
| **`[Label]\(mcp-resource://…)`**（左括号前多出 `\`） | **Codex 纯文本粘贴转义**（经远程桌面 RDP/VNC 或 `Ctrl+Shift+V`） | `eda.context` 会自动忽略 `\` 并准确提取 6 位 ID（`9b4e10`）；本机/`/ui` 直接 `Ctrl+V` 或打 **`@` → `EDA Bridge Runtime`** 即可出卡片 |
| **`@` 菜单右侧 / 第二行灰色小字** | **精准消歧元信息** | 捕获项显示 `library:cell:view · host` 或 `design · host`；在线会话显示 `<EDA版本> · <host> · live session` |

### 3. `/ui` 管理网页怎么打开、怎么看、怎么用

在终端执行 `eda-runtime serve` 后打开输出的本机环回地址 `http://127.0.0.1:<port>/ui`（或在 DeepSeek Harness 中直接点击绿色 **`● EDA`** 按钮）：


| 网页区块 / 控件 | 展示的核心信息 | 按钮作用与使用时机 |
| :--- | :--- | :--- |
| **顶部标题栏与状态横幅**（如 `ONLINE: ads-local, hfss-lab-gpu`） | 当前运行时状态与最近一次探测/操作回执 | **`REFRESH`** 立即主动重探全部本机/SSH 连接与最近捕获 |
| **`CONNECTIONS` 连接管理**（`LOCAL` / `SSH`） | 已注册的本机 EDA 与远程 SSH 宿主机（主机名、`DISPLAY`、EDA 版本与安装路径） | **`+ ADD LOCAL`** / **`+ ADD SSH`**（填 `user@host` 与可选 `DISPLAY :4`）；**`COPY LIVE`** 一键复制 `eda://live/<conn>` 链接；**`TEST`** 实测连通性与活跃 EDA 窗口；**`REMOVE`** 移除连接 |
| **`RECENT COPIES` 最近复制** | 汇总本机与所有远程 SSH 宿主机最新的 `Copy for AI` 记录（`eda://c/<id>`） | **`COPY`** 一键把该条链接复制到当前电脑剪贴板——远程 Linux SSH 没开剪贴板镜像时尤其好用 |

`/ui` 专注连接管理、`save_policy` 切换与 RECENT COPIES。长任务状态查询和取消由 Agent 通过 `eda.job` 管理。

macOS/Linux 主控的 `--mirror-remote-clipboard` 复制纯文本链接；浏览器 `/ui` COPY 支持跨平台 `text/plain` + `text/html` 双 MIME 卡片。

### 4. 原生 EDA 软件实拍成果（未做外部重绘）

| Keysight ADS 2026 — 5.8 GHz 切比雪夫带通滤波器原理图（`DE`） | Keysight ADS 2026 — 可继续编辑数据显示窗（`DDS`：S21/S11 + 史密斯圆图） |
| :---: | :---: |
| ![Keysight ADS 2026 原生 5.8 GHz 三阶切比雪夫带通滤波器原理图](docs/assets/readme/ads-native-schematic.png) | ![Keysight ADS 2026 原生 DDS 窗口展示 5.8 GHz 标记点、S21/S11 曲线与史密斯圆图](docs/assets/readme/ads-native-dds.png) |

| Ansys AEDT 2026 R1 — 28 GHz 3D HFSS 微带贴片天线 | Ansys AEDT 2026 R1 — 原生 S11 回波损耗曲线（`-19.3 dB`） |
| :---: | :---: |
| ![Ansys 2026 R1 原生 3D HFSS 28 GHz 嵌入式微带贴片天线三维模型](docs/assets/readme/ansys-native-3d-hfss.png) | ![Ansys 2026 R1 原生 HFSS S11 报告曲线展示 28.9 GHz 处 -19.3 dB 谐振点](docs/assets/readme/ansys-native-s-parameters.png) |

| Cadence Virtuoso Studio IC25.1 — 原理图多选右键 `Copy for AI` | Cadence Virtuoso Studio IC25.1 — Library Manager `EDA Agent` 与右键 |
| :---: | :---: |
| ![Cadence Virtuoso Studio IC25.1 原生原理图编辑器显示顶栏 EDA Agent 及多选右键菜单 Copy for AI Ctrl+Shift+C](docs/assets/readme/virtuoso-native-schematic-rightclick.png) | ![Cadence Virtuoso Studio IC25.1 原生 Library Manager 显示顶栏 EDA Agent 及右键菜单 Copy for AI](docs/assets/readme/virtuoso-native-libmgr-rightclick.png) |

---

## 生态组件与实机核验客户端矩阵

### 配套厂商 Bridge（Protocol v2 — `v0.6.0a8`）

| 软件包 | 定位 | 支持平台与核心能力 |
| :--- | :--- | :--- |
| **[eda-bridge-runtime](https://github.com/cottman99/eda-bridge-runtime)**（`0.6.0a8`） | 控制平面、统一 MCP、`openai/mentions` 与实时 **MCP Resources**、双格式安全剪贴板、持久化三模式 `save_policy`、SSH Worker Kernel 自动部署、DSH 运行期自愈监护、`/ui` 控制台 | **Windows、macOS 与 Linux 主控**（零第三方依赖 `dependencies = []`，支持 `pbcopy` / `wl-copy` / `xclip` / `xsel` / Win32） |
| **[virtuoso-agent-bridge](https://github.com/cottman99/virtuoso-agent-bridge)**（`0.6.0a8`） | Cadence Virtuoso、Maestro、ViVA、Library Manager 与 Spectre 插件与执行桥接 | Linux EDA 宿主机（Windows / macOS / Linux SSH 主控）· **IC25.1** 与 **IC6.1.8** · [能力与版本边界矩阵](https://github.com/cottman99/virtuoso-agent-bridge/blob/main/docs/CAPABILITY_MATRIX.md) |
| **[ads-agent-bridge](https://github.com/cottman99/ads-agent-bridge)**（`0.6.0a8`） | Keysight ADS DE/DDS 插件与执行桥接 | Windows 与 Linux · ADS 2025+ 稳定支持 · ADS 2024 Update 2 预览 · [能力与版本边界矩阵](https://github.com/cottman99/ads-agent-bridge/blob/main/docs/CAPABILITY_MATRIX.md) |
| **[ansysem-agent-bridge](https://github.com/cottman99/ansysem-agent-bridge)**（`0.6.0a8`） | Ansys AEDT 插件与执行桥接 | Windows 与 Linux · AEDT 2026 R1 实机验证 · 独立 **3D HFSS `.aedt`**、**HFSS 3D Layout**、PyAEDT 与 PyEDB · [能力与版本边界矩阵](https://github.com/cottman99/ansysem-agent-bridge/blob/main/docs/CAPABILITY_MATRIX.md) |
| **[jlceda-agent-bridge](https://github.com/cottman99/jlceda-agent-bridge)**（`0.6.0a8`） | 嘉立创 EDA 专业版（JLCEDA Pro / EasyEDA Pro）`.eext` 扩展与 Protocol v2 CLI 桥接  | [Windows 配对指南](https://github.com/cottman99/jlceda-agent-bridge/blob/main/README.zh-CN.md#快速上手) · 专业版 4.1.126 的分块请求需要本次修复。请同时升级扩展和接收服务。 |

### 各 AI 客户端 `@` 方式与粘贴变卡片能力矩阵（实机逐项核验）

以下每一行均基于本机已安装客户端二进制/前端源码与实机协议核验结果整理：

| AI 客户端 | `@` / 上下文选择器触发方式 | 通过选择器能否变卡片 / 胶囊 | 直接 `Ctrl+V` 粘贴（`v0.6.0a8`） | 推荐 `EDA_COPY_LINK_FORMAT` |
| :--- | :--- | :--- | :--- | :--- |
| **Codex Desktop App**（`26.1123+`） | 两步：**`@` → `EDA Bridge Runtime`** → 实时检索（`openai/mentions`） | ✅ 可点击原生 `resourceMention` 卡片 + 预览抽屉 | ✅ 本机复制 / `/ui` `COPY` / Windows `--mirror-remote-clipboard` **直接变可点击卡片**；经远程桌面纯文本粘贴仍由 `eda.context` 正常解析 | `mcp-resource`（默认） |
| **Codex VS Code 扩展**（`26.908+`） | 两步：**`@` → `EDA Bridge Runtime`**（`mentions/search`） | ✅ 原生 `resourceMention` 卡片 | ✅ 本机复制 / `/ui` `COPY` / Windows `--mirror-remote-clipboard` **直接变原生卡片**；经远程桌面纯文本粘贴由 `eda.context` 正常解析 | `mcp-resource`（默认） |
| **DeepSeek Harness（`DSH`）**（`0.2.2-rc.5+`） | 一步：**`@`** → 顶部 **`EDA`** 分组（`/v1/mentions`） | ✅ 蓝色行内胶囊 + 已发气泡卡片（`ReferenceChipNode`） | ✅ **立即自动折叠为蓝色行内胶囊**（仅读 `text/plain`，对伴随 HTML 零副作用） | `mcp-resource` 或 `eda` |
| **Claude Desktop** | **`+` / Connectors / `@`** 直接挂载 **MCP Resources**（`eda://c/…`、`eda://live/…`） | ✅ 原生 MCP Resource 附件卡片 | 原样保留完整 `[Label](mcp-resource://…)` 文本（零 ID 丢失），由 `eda.context` 正常解析 | `mcp-resource` 或 `eda` |
| **Claude Code CLI**（`2.1+`） | **`@`** 模糊补全 `@eda-bridge-runtime:eda://…`（`list_changed` 刷新） | ⚠️ 终端 `@server:uri` 高亮 + 客户端自动读入 | 纯文本（`eda.context`）；粘贴 `@eda-bridge-runtime:eda://c/<id>` 可触发客户端自动读入 | `at`（粘贴即自动读）或 `eda` |
| **Claude Code VS Code 扩展** | Webview `@` 仅搜工作区文件（`@server:uri` 走 CLI） | ⚠️ 图形界面 `@` 仅列文件 | 纯文本；由 `eda.context` 正常解析 | `eda` 或 `mcp-resource` |
| **Gemini CLI**（`0.67+`） | **`@`** 自动补全 MCP 资源（`ResourceRegistry` + `list_changed`） | ⚠️ `@server:uri` + 客户端资源读取卡片 | 纯文本（`eda.context`）；粘贴 `@eda-bridge-runtime:eda://c/<id>` 可触发客户端自动读入 | `at`（粘贴即自动读）或 `eda` |
| **OpenCode CLI**（`1.18+`） | **`@`** 补全 MCP 资源（支持 `list_changed` 实时刷新） | ✅ 终端原生 `extmark` 高亮徽章 + 自动读入 | 纯文本；由 `eda.context` 正常解析 | `eda` 或 `mcp-resource` |
| **VS Code 原生 Chat**（`1.140+`） | **`Add Context → MCP Resources`** + `/mcp.eda-bridge-runtime.*` | ✅ 原生 Chat 上下文附件胶囊 | 纯文本；由 `eda.context` 正常解析 | `eda` 或 `mcp-resource` |
| **ZCode（`3.17+`）& WorkBuddy（`5.9+`）** | 标准 5 个 MCP 工具（`mcp.servers` / `.mcp.json`）+ MCP Apps 宿主 | — | 纯文本（ZCode 仅读 `text/plain`）；由 `eda.context` 正常解析 | `eda` 或 `mcp-resource` |
| **Codex CLI（`0.173+`）/ Antigravity / Cursor** | 标准 5 个 MCP 工具 + `read_mcp_resource` | — | 纯文本；由 `eda.context` 正常解析 | `eda` 或 `mcp-resource` |

<details>
<summary><strong>进阶：复制链接格式与伴随 HTML 配置（<code>EDA_COPY_LINK_FORMAT</code>、<code>EDA_COPY_HTML</code>）</strong></summary>

默认为 `EDA_COPY_LINK_FORMAT=mcp-resource`（`[Label](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F<id>)`）并附带安全回退 `<span resource-mention-resource-uri="eda://…" …>[Label](mcp-resource://…)</span>` HTML 片段，从而让 **`Ctrl+V` 在 Codex App / VS Code 与 DeepSeek Harness 中均可原生折叠成卡片**，而 Claude Desktop / Notion / 飞书 / Word 等富文本编辑器会自动剥离未知属性并原样保留完整链接文本（绝不丢 ID）。

- 设置 `EDA_COPY_HTML=0` 可仅写入纯文本。
- 设置 `EDA_COPY_LINK_FORMAT=eda` 可输出最短 `[Label](eda://c/<id>)` 链接。
- 设置 `EDA_COPY_LINK_FORMAT=at` 可输出 `@eda-bridge-runtime:eda://c/<id>`，供 **Claude Code CLI / Gemini CLI** 粘贴即客户端自动读入（`EDA_MCP_SERVER_NAME` 可自定义服务名）。

</details>

---

## 快速上手

### 场景 A — 本机单机模式（AI 客户端与 ADS / AEDT / Virtuoso 在同一台电脑）

如果 pipx 提示 uv 版本不兼容，请在当前 PowerShell 会话执行 `$env:PIPX_DEFAULT_BACKEND='pip'` 后重试。

```console
# 1. 选一条安装对应 Bridge（--include-deps 同时提供 eda-runtime 命令）
pipx install --include-deps "ads-agent-bridge==0.6.0a8"
pipx install --include-deps "ansysem-agent-bridge==0.6.0a8"
pipx inject ansysem-agent-bridge "pyaedt==1.4.0"
# Cadence Virtuoso（Linux 宿主机）：
pipx install --include-deps "virtuoso-agent-bridge==0.6.0a8"

# 2. 安装 EDA 内“Copy for AI”菜单、自动发现本地安装并探测 Protocol v2
virtuoso-agent setup --with-libmgr
# ADS
ads-agent setup
# AEDT
ansysem-agent --pretty setup --aedt-root /opt/ansys/v261/AnsysEM --version 2026.1 --personal-lib /path/to/PersonalLib
eda-runtime connect --local
eda-runtime doctor --probe
```

需要在一个 Runtime 中使用多个 Bridge 时，请用同一个 Python 虚拟环境安装。

### 场景 B — Windows / macOS / Linux 主控电脑 + 远程 Linux EDA 服务器（SSH）

准备 Python 3.10+、免交互 SSH，以及已安装并获授权的 EDA。若 Linux 使用 pipx 安装，请先确认所选 Python 支持 `venv`（Debian / Ubuntu 上通常需要 `python3-venv`）。

1. **Linux EDA 服务器**：打开[Virtuoso](https://github.com/cottman99/virtuoso-agent-bridge)、[ADS](https://github.com/cottman99/ads-agent-bridge) 或 [AEDT](https://github.com/cottman99/ansysem-agent-bridge) 的 README，安装并配置 EDA 插件。Virtuoso 的系统 `/usr/bin/python3` 3.9+ 可运行侧车，桥接服务使用 Python 3.10+。
2. **主控电脑**：创建并激活一个 Python 虚拟环境。将 Runtime 和所需厂商 Bridge 装在**同一个环境**中，`connect` 会从这里打包 SSH Worker。下面以 Virtuoso 为例。

```console
python -m pip install "eda-bridge-runtime==0.6.0a8" "virtuoso-agent-bridge==0.6.0a8"
eda-runtime connect --ssh user@eda-host --display :2
eda-runtime doctor --probe
```

**验证 Copy for AI**　先运行下方的安装和连接命令。远程复制时，保持 `eda-runtime serve --mirror-remote-clipboard` 运行。选中设计内容，点击 **Copy for AI**，等镜像同步后在 Codex Desktop 按 Ctrl+V。核对蓝色引用或胶囊上的对象名再发送。若名称不符或镜像报错，先执行 `eda-runtime doctor --probe`，恢复连接后重新复制。

**多版本服务器**　用远端登录账号运行 pipx。SSH 探测优先使用该账号的 pipx 环境，再检查 PATH 上的旧启动器。自定义的 PIPX_HOME 需要在非交互式 SSH 会话里可见。Virtuoso 优先使用活动会话和环境配置。自动扫描同一目录时，IC25.1 排在 IC618 前。

**Windows 远程复制**　启动带有 `--mirror-remote-clipboard` 的服务，等待首次连接完成。在 EDA 中复制，确认粘贴后的胶囊显示本次选区。若同步工具将同一引用转成纯文本，Runtime 在写入后 4 秒内会尝试一次补回 HTML。建议仅开启一个剪贴板同步工具。

**HFSS**　远程安装后，在 `eda-runtime doctor --probe` 输出中确认 `pyaedt.available` 为 `true`。自动检测会检查 pipx。若使用自定义目录，可在服务器运行 `pipx environment --value PIPX_HOME`，再给控制端的 `eda-runtime connect --ssh` 命令加上 `--remote-python /absolute/pipx/home/venvs/ansysem-agent-bridge/bin/python`，替换为实际绝对路径。

ADS 或 AEDT 用户将 `virtuoso-agent-bridge==0.6.0a8` 换成 `ads-agent-bridge==0.6.0a8` 或 `ansysem-agent-bridge==0.6.0a8`。将 `:2` 换成 EDA 会话的 X11 Display。若 SSH 自动发现未选中合适的 Python，可在 `connect` 后加 `--remote-python /path/to/python3.11`。

在 `doctor` 的 JSON 中确认对应连接的 `reachable` 为 `true`，并查看 `bridge_version`。

可选：运行 `eda-runtime serve` 打开本机 `/ui`，加 `--mirror-remote-clipboard` 可开启 SSH 剪贴板镜像。

### 接入任意 MCP 客户端

将以下配置加入 **Claude Code**、**VS Code**、**Codex**、**Cursor**、**Antigravity** 或任意 MCP 宿主（客户端会自动拉起 stdio MCP，除非需要 `/ui`、HTTP `/mcp` 或 `--mirror-remote-clipboard`，否则无需手动运行 `eda-runtime serve`）：

```json
{
  "mcpServers": {
    "eda-bridge-runtime": {
      "command": "eda-runtime",
      "args": ["mcp", "serve"]
    }
  }
}
```

---

## 统一 MCP 接口与 Protocol v2

### 5 个统一 MCP 工具 + MCP Resources

| 接口类型 | 名称 | 核心职责与安全边界 |
| :--- | :--- | :--- |
| **工具** | `eda.context` | 只读解析 `eda://c/<id>`、`eda://live/<conn>`、`mcp-resource://…` 与 `@server:eda://…` 引用；支撑 Codex `openai/mentions` `@` 检索（`query`）、近期捕获（`recent`）、连接列表（`connections`）及可选实时设计清单。 |
| **工具** | `eda.docs` | 查询宿主机本地同版本官方文档（`query`/`get`/`status`）与静态 AST Python SDK 签名（`symbol`），私有文档绝不出宿主机。 |
| **工具** | `eda.inspect` | 针对绑定实时会话执行严格只读的官方 ADS/AEDT Python 或 Virtuoso SKILL 检查（零磁盘写入、零撤销栈污染）。 |
| **工具** | `eda.run` | `mode="live"`（默认，兼容别名 `"live_patch"`：直连当前工程修改，受持久化 `save_policy` 管控：`user_approval` 默认 / `agent_decided` / `auto_save`）、`mode="background"`（零复制后台原位求解并返回 `job_id`），或显式按需 `mode="copy_solve"`（在受管 `<agent_home>/isolated_runs/` 有界副本上求解）。 |
| **工具** | `eda.job` | 持久化任务状态与取消：`status`、`wait`、`cancel`（清理隔离求解器完整进程树）。通用程序化 `rollback` 已退役（返回 `unsupported_operation`）。 |
| **Resources** | `eda://c/{id}`、`eda://live/{connection}`、`eda://recent`、`eda://connections` | 标准 MCP `resources/list`、`resources/templates/list`、`resources/read`，以及新捕获落盘时实时推送 `notifications/resources/list_changed`。 |

### 底层架构精要

- **Protocol v2 双通道无阻塞传输（`eda-bridge.protocol/v2`）**：将规范操作拆分为独立**快通道**（`bridge.info`、`context.list`、`context.get`、`docs.*`、`job.status`、`job.cancel`）与**执行通道**（`eda.inspect`、`eda.live_patch`、`eda.copy_solve`；`eda.rollback` 已退役并返回 `unsupported_operation`），扁平 `eda-runtime.response/v2` 响应包确保 EM/电路仿真运行期间查询文档与上下文仍保持快速响应。
- **持久化三模式 `save_policy`**：支持通过 `eda-runtime config`、HTTP API 或 `/ui` 按全局或单连接配置（`user_approval` 默认不自动存盘；`agent_decided` 由 Agent 决定存盘时机；`auto_save` 在支持的桥接上自动保存已验证修改）。
- **纯标准库 Worker Kernel**：SSH 远程分发包仅包含 25 个纯标准库 `eda_bridge_runtime.kernel` 模块，彻底剔除远端无关的 UI、MCP 与客户端冗余。
- **零弹窗单动作人因设计**：每个受支持的 EDA 仅保留一个极速 `Copy for AI` 动作（零弹窗与暂存队列），依托标准 MCP Resources 与用户显式掌控的隔离边界。

---

## 常见问题（FAQ）与文档索引

<details>
<summary><strong>1. 使用 Claude Code、VS Code Copilot、Codex 或 Cursor 前需要手动启动 <code>eda-runtime serve</code> 吗？</strong></summary>
<p>本机 stdio MCP 场景不需要：MCP 客户端会自动拉起 <code>eda-runtime mcp serve</code>。仅在需要 <code>/ui</code> 控制台、Streamable HTTP <code>POST /mcp</code>、SSE <code>/v1/events</code> 或按需 <code>--mirror-remote-clipboard</code> 时运行 <code>eda-runtime serve</code>。</p>
</details>

<details>
<summary><strong>2. AI 会悄悄覆盖或损坏我当前打开的 ADS 原理图或 HFSS 工程吗？</strong></summary>
<p>只读检查走严格只读的 <code>eda.inspect</code>；纯编辑修改（<code>eda.run(mode="live")</code>）受持久化 <code>save_policy</code> 管控（默认 <code>user_approval</code>，绝不自动存盘；你也可以在 <code>/ui</code> 或 CLI 中按连接或全局切换为 <code>agent_decided</code> 或 <code>auto_save</code>）。在原位启动求解（<code>mode="background"</code>）时，会遵循各 EDA 自身的原生落盘行为（ADS 生成网表/仿真与 HFSS <code>Analyze</code> 会保存工程或更新磁盘上的仿真结果）。由于 EDA 层次化结构（cellview、cell、testbench 引用、共享衬底、工程级 <code>$var</code>）不存在统一的“自动分支”语义，桥接层绝不替你乱猜或静默拷贝几 GB 工程——需要保护已有高耗时场解/数据时，请先在 ADS/AEDT 内切好副本再点 <code>Copy for AI</code>，或明确要求使用 <code>mode="copy_solve"</code>。</p>
</details>

<details>
<summary><strong>3. EDA Bridge Runtime 会在后台持续轮询我的 EDA 窗口或剪贴板吗？</strong></summary>
<p>默认完全不会。<code>Copy for AI</code> 仅在手动点击时原子落盘；远程 SSH 剪贴板镜像严格按需通过 <code>eda-runtime serve --mirror-remote-clipboard</code> 开启（走独立快通道，最小间隔 <code>1.5 s</code>）。</p>
</details>

<details>
<summary><strong>4. 如何从 <code>v0.3.0a1</code> / <code>v0.4.0a1</code> 平滑升级？</strong></summary>
<p>升级至 <code>0.6.0a8</code>（Protocol v2）后重新执行 <code>virtuoso-agent setup --with-libmgr</code>、<code>ads-agent addon install</code> 和/或 <code>ansysem-agent context-addin install</code>，安装器会自动剪除旧版残留文件。旧 MCP 配置里残留的 <code>--surface vnext</code> 参数在迁移期内仍保持平滑兼容。</p>
</details>

- **协议契约与 Schema**：[Protocol v2 规范](docs/contracts/vnext-protocol-v2.md) · [`eda.context-ref/v1`](docs/schemas/context-ref-v1.schema.json) · [`request/v2`](docs/schemas/request-v2.schema.json) · [`response/v2`](docs/schemas/response-v2.schema.json)
- **客户端集成**：[DeepSeek Harness 插件（`integrations/dsh-eda-bridge/`）](integrations/dsh-eda-bridge/) · [Codex 插件（`plugins/eda-bridge-runtime/`）](plugins/eda-bridge-runtime/)
- **配套厂商桥接与记录**：[Virtuoso Agent Bridge](https://github.com/cottman99/virtuoso-agent-bridge) · [ADS Agent Bridge](https://github.com/cottman99/ads-agent-bridge) · [AnsysEM Agent Bridge](https://github.com/cottman99/ansysem-agent-bridge) · [验收记录](docs/ACCEPTANCE.md) · [更新日志](CHANGELOG.md)
