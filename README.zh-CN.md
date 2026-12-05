# EDA Bridge Runtime

<p align="center">
  <img src="plugins/eda-bridge-runtime/assets/logo.png" width="136" alt="EDA Bridge Runtime logo">
</p>

<p align="center">
  <strong>在 Keysight ADS 或 Ansys HFSS 内右键点击 <em>Copy for AI</em>，粘贴一条紧凑 <code>eda://c/…</code> 短链接到任意 AI 对话框——本地与远程多窗口自由混排，实时修改可一键撤销，耗时仿真严格隔离。</strong>
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong> ·
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="PyPI" src="https://img.shields.io/pypi/v/eda-bridge-runtime"></a>
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="Python" src="https://img.shields.io/pypi/pyversions/eda-bridge-runtime"></a>
  <a href="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/cottman99/eda-bridge-runtime"></a>
</p>

<p align="center">
  <img src="docs/assets/readme/v05-dsh-inline-chips.png" alt="在一条对话中混用本地 Keysight ADS 与远程 SSH Ansys HFSS 原生行内胶囊" width="820">
</p>

**EDA Bridge Runtime（`v0.5.0a3`）** 是开源的 **Model Context Protocol（MCP）服务端**、**MCP Resources** 宿主与 **Protocol v2** 本机/SSH 控制平面，将 **Codex Desktop App & VS Code**、**Claude Code**、**Gemini CLI**、**OpenCode**、**DeepSeek Harness**、**VS Code Chat**、**Antigravity**、**Cursor** 等主流 AI 编程客户端，安全连接至 **Windows / Linux** 上的 **Keysight ADS**（DE 原理图/版图、DDS、Momentum EM）与 **Ansys Electronics Desktop（AEDT）**（3D HFSS、HFSS 3D Layout、PyAEDT、PyEDB）。

告别 EDA 内复杂弹窗与暂存队列——整个 EDA 界面只保留**一个 `Copy for AI` 动作**（或在 AI 对话框里直接输入 **`@`** 实时检索在线会话与最近捕获），复制原生胶囊友好链接并由规范 `eda://c/<id>` / `eda://live/<connection>` **MCP Resources** 驱动，私有 PDK、工程与官方文档始终留在 EDA 宿主机本地。

---

## 10 秒看懂核心工作流

```mermaid
flowchart LR
    A["1. 在 ADS / HFSS 中框选对象\n右键点击 Copy for AI (<=50 ms)"] -->|"原子落盘 JSON +\n原生胶囊链接 +\nlist_changed 实时推送"| B["2. 在任意 AI 对话框粘贴或 @\n7 款主流客户端点亮原生胶囊 / @ 补全"]
    B -->|"5 个 MCP 工具 + openai/mentions\nMCP Resources (eda://c/{id}, eda://live/{conn})"| C["3. Protocol v2 双通道运行时\n快通道(文档/上下文/任务) + 执行通道"]
    C --> D["只读检查 Inspect\n直接实时修改 (Undo/分支)\n零复制后台求解 / 按需隔离副本"]
```

| 步骤 | 工程师操作 | 底层执行机制 |
| :--- | :--- | :--- |
| **1. 捕获** | 在 ADS 或 AEDT 中框选器件/几何/工程树，右键点击 **`Copy for AI`** | 本地生成 6 位短 ID，原子写入 `eda.context-ref/v1`（`<= 50 ms`，零 SDK 冷导入），默认复制 `[Label](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F<id>)`（可通过 `EDA_COPY_LINK_FORMAT=mcp-resource\|eda\|at` 切换），并即时推送 `notifications/resources/list_changed` |
| **2. 组合** | 在对话框中自由粘贴多条链接，或输入 **`@`** 选取在线会话（`eda://live/…`）与近期捕获 | **Codex App / Codex VS Code** 零插件原生变胶囊与 `@` 搜索（`openai/mentions`）；**DeepSeek Harness** 原生胶囊与 `@`；**Claude Code / Gemini CLI / OpenCode / VS Code** 自动刷新 **MCP Resources** |
| **3. 执行** | 让 Agent 查文档、读参数、微调原理图/版图，或后台跑电路/EM 扫描 | 只读 `eda.inspect`、默认直连当前工程 `eda.run(mode="live")`（单步 `Ctrl+Z` / `Undo`，绝不隐式存盘）、零复制后台原位求解 `mode="background"`，或显式按需的有界隔离副本 `mode="copy_solve"` |

---

## 实景效果 Showcase（`v0.5.0a3`）

### 原生 `@` 补全选择器与极简 240 行 `/ui` 控制台

| 原生 `@` 选择器（最近 EDA 捕获置顶展示） | 极简 240 行 `/ui` 控制台（`eda-runtime serve`） |
| :---: | :---: |
| ![DeepSeek Harness 原生 @ 列表置顶展示最近 ADS 与远程 HFSS 上下文](docs/assets/readme/v05-dsh-at-picker.png) | ![极简 EDA Bridge Runtime /ui 控制台展示连接管理、活跃任务与最近复制](docs/assets/readme/v05-runtime-console.png) |
| *输入 `@` 立即列出本机与远程 SSH 近期捕获的 ADS/HFSS 对象，零闲置轮询。* | *纯本机 `127.0.0.1` 控制台，只保留连接管理（本机/SSH）、活跃任务与最近复制。* |

### 原生 EDA 软件实拍成果（未做外部重绘）

| 可继续编辑的 ADS 原理图（`DE`） | 可继续编辑的 ADS 数据显示页（`DDS`） |
| :---: | :---: |
| ![公开验收构建的原生 ADS 原理图](docs/assets/readme/ads-native-schematic.png) | ![原生 ADS DDS 报告页面](docs/assets/readme/ads-native-dds.png) |

| 原生 HFSS S 参数曲线报告 | 可检视的 AEDT 叠层与端口模型窗口 |
| :---: | :---: |
| ![原生 AEDT S 参数报告](docs/assets/readme/ansys-native-s-parameters.png) | ![原生 AEDT 工程树、版图与叠层窗口](docs/assets/readme/ansys-native-layout-stackup.png) |

---

## 生态组件与客户端支持矩阵

### 配套厂商 Bridge（三仓统一对齐 `v0.5.0a3`）

| 软件包 | 定位 | 支持的 EDA 版本与核心能力 |
| :--- | :--- | :--- |
| **[eda-bridge-runtime](https://github.com/cottman99/eda-bridge-runtime)**（`0.5.0a3`） | 控制平面、统一 MCP、`openai/mentions` 与实时 **MCP Resources**、SSH Worker Kernel 自动部署、`/ui` 控制台 | Windows 与 Linux · 纯标准库零第三方依赖（`dependencies = []`） |
| **[ads-agent-bridge](https://github.com/cottman99/ads-agent-bridge)**（`0.5.0a3`） | Keysight ADS DE/DDS 插件与执行桥接 | ADS 2025+ 稳定支持 · ADS 2024 Update 2 预览 · 原理图/版图、DDS、Momentum EM（`adsMomWrapper` + `inspect_citi`） |
| **[ansysem-agent-bridge](https://github.com/cottman99/ansysem-agent-bridge)**（`0.5.0a3`） | Ansys AEDT 插件与执行桥接 | AEDT 2026 R1 实机验证 · 独立 **3D HFSS `.aedt`**、**HFSS 3D Layout**（`.aedt`+`.aedb`）、通用 PyAEDT 与离线 PyEDB |

### 渐进增强客户端体验矩阵（实机核验）

一套标准 MCP 服务端（`eda-runtime mcp serve`）即可按客户端能力自动点亮原生 `@` 补全、原生行内胶囊与 `notifications/resources/list_changed` 实时刷新：

| AI 客户端 | 原生 `@` / 上下文选择器 | 输入框内联胶囊 / 高亮 | 粘贴行为 | 接入方式 |
| :--- | :--- | :--- | :--- | :--- |
| **Codex Desktop App & Codex VS Code** | ✅ 实时 `@` 搜索（`openai/mentions` → `eda.context`） | ✅ 通过 `@` 选取插入原生 `resourceMention` 胶囊 | 粘贴 Markdown 链接由 `eda.context` 自动解析；用 `@` 选取原生胶囊 | **零客户端插件**（标准 `mcpServers` 或 [`plugins/eda-bridge-runtime/`](plugins/eda-bridge-runtime/)） |
| **Claude Code CLI** | ✅ `@` 模糊搜索 `resources/list` + `list_changed` 实时刷新 | ⚠️ 终端 `@server:uri` 语法引用 | ✅ 粘贴 `@eda-bridge-runtime:eda://c/<id>` 客户端自动 `resources/read` 注入 | 标准 `mcpServers` |
| **Gemini CLI** | ✅ `@` 资源自动补全（`ResourceRegistry`） | ⚠️ 终端 `@server:uri` + 客户端读取卡片 | ✅ 粘贴 `@eda-bridge-runtime:eda://c/<id>` 客户端自动 `resources/read` 注入 | 标准 `mcpServers` |
| **OpenCode CLI** | ✅ `@` 资源补全 + `list_changed` 实时刷新 | ✅ 终端原生 `extmark` 高亮徽章 | 纯文本（通过 `@` 选择生成 `extmark` 高亮块） | 标准 `mcpServers` |
| **DeepSeek Harness（`0.2.2-rc.5+`）** | ✅ 原生 `@` 列表同时展示在线会话与近期捕获（`/v1/mentions`） | ✅ 原生 `ReferenceChipNode` 行内与已发胶囊 | ✅ 粘贴 `mcp-resource://…` 或 `eda://…` 均自动变胶囊 | 薄 Cordis 插件（[`integrations/dsh-eda-bridge/`](integrations/dsh-eda-bridge/)） |
| **VS Code 原生 Chat** | ✅ Add Context → MCP Resources + `/mcp.eda-bridge-runtime.*` | ✅ Chat 上下文附件原生胶囊 | 通过上下文选择器添加或粘贴 Markdown | 标准 `mcp.json` |
| **Codex CLI / Antigravity / Cursor / 通用 MCP** | 5 个统一 MCP 工具 + `read_mcp_resource` | 通用 Markdown 链接 | 直接粘贴，由 `eda.context` 自动解析 | 标准 `mcpServers` |

> **复制链接格式（`EDA_COPY_LINK_FORMAT`）：** 默认为 `mcp-resource`（`[Label](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F<id>)`），粘贴进 **DeepSeek Harness** 直接变原生胶囊并在所有客户端由 `eda.context` 自动解析（在 **Codex App / VS Code** 中直接输入 `@` 选取即可插入原生 `resourceMention` 胶囊）。纯 CLI 用户可按需设置 `EDA_COPY_LINK_FORMAT=eda`（最短 `[Label](eda://c/<id>)`）或 `EDA_COPY_LINK_FORMAT=at`（`@eda-bridge-runtime:eda://c/<id>` 供 **Claude Code CLI / Gemini CLI** 粘贴即自动读入），并通过 `EDA_MCP_SERVER_NAME` 自定义服务名。

---

## 3 分钟快速上手（`v0.5.0a3`）

### 场景 A — 本机单机模式（AI 客户端与 ADS / AEDT 在同一台电脑）

```console
# 1. 安装所需厂商 Bridge（加 --include-deps 让 eda-runtime 自动进入 PATH）
pipx install --include-deps "ads-agent-bridge==0.5.0a3"
# 和/或：
pipx install --include-deps "ansysem-agent-bridge==0.5.0a3"

# 2. 安装 EDA 内“Copy for AI”菜单、自动发现本地安装并探测 Protocol v2
ads-agent setup          # 和/或：ansysem-agent setup
eda-runtime connect --local
eda-runtime doctor --probe
```

### 场景 B — 笔记本 AI 客户端 + 远程 Linux EDA 服务器（SSH）

1. **在远程 Linux EDA 服务器上**：安装对应 Bridge（`pipx install "ads-agent-bridge==0.5.0a3"` 和/或 `pipx install "ansysem-agent-bridge==0.5.0a3"`）并执行 `ads-agent setup` / `ansysem-agent setup`。
2. **在本地笔记本上**：安装 `eda-bridge-runtime==0.5.0a3`，一条命令通过免密 SSH 自动推送纯标准库 Worker Kernel 并注册连接：

```console
python -m pip install "eda-bridge-runtime==0.5.0a3"
eda-runtime connect --ssh user@eda-host --display :10
eda-runtime doctor --probe

# 可选：启动本机 /ui 控制台、Streamable HTTP /mcp，
# 或按需开启远程 SSH 剪贴板镜像（默认关闭；最小间隔 1.5 s）
eda-runtime serve --mirror-remote-clipboard
```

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
| **工具** | `eda.inspect` | 针对绑定实时会话执行严格只读的官方 ADS/AEDT Python 检查（零磁盘写入、零撤销栈污染）。 |
| **工具** | `eda.run` | `mode="live"`（默认，兼容别名 `"live_patch"`：直连当前工程修改，原生撤销或 `branch_name` 分支保护，绝不隐式存盘）、`mode="background"`（零复制后台原位求解并返回 `job_id`），或显式按需 `mode="copy_solve"`（在受管 `<agent_home>/isolated_runs/` 有界副本上求解）。 |
| **工具** | `eda.job` | 持久化任务管理：`status`、`wait`、`cancel`（清理隔离求解器完整进程树）与按 `patch_id` 执行 `rollback`。 |
| **Resources** | `eda://c/{id}`、`eda://live/{connection}`、`eda://recent`、`eda://connections` | 标准 MCP `resources/list`、`resources/templates/list`、`resources/read`，以及新捕获落盘时实时推送 `notifications/resources/list_changed`。 |

### `v0.5.0a3` 底层架构精要

- **Protocol v2 双通道无阻塞传输（`eda-bridge.protocol/v2`）**：将 13 个规范操作拆分为独立**快通道**（`bridge.info`、`context.list`、`context.get`、`docs.*`、`job.status`、`job.cancel`）与**执行通道**（`eda.inspect`、`eda.live_patch`、`eda.copy_solve`、`eda.rollback`），扁平 `eda-runtime.response/v2` 响应包确保 EM/电路仿真运行期间查询文档与上下文仍保持毫秒级响应。
- **纯标准库 Worker Kernel**：SSH 远程分发包仅包含 25 个纯标准库 `eda_bridge_runtime.kernel` 模块，彻底剔除远端无关的 UI、MCP 与客户端冗余。
- **代码体量减半**：`v0.5.0a1` 彻底清除了旧弹窗、暂存队列、`S1..S50` 句柄、双代 MCP 与脆弱 DOM Hack，三仓累计删除约 4.6 万行历史包袱，同时补齐标准 MCP Resources 与独立 3D HFSS 一等支持。

---

## 实测性能基线

> **范围说明：** 以下数据均来自公开合成测试工程的有界实测（[public-readme-data-v1.json](evals/public-readme-data-v1.json)），不构成通用厂商速度排名。

### 受监管实时修改延迟（已绑定实时会话，支持即时回滚）

![ADS 与 AEDT 受监管实时修改延迟实测](docs/assets/readme/supervised-live-edit-latency.png)

| 已验收实时操作 | ADS 2026 Update 2.1 | AEDT 2026 R1 |
| :--- | ---: | ---: |
| 热态参数修改 | **93–187 ms** | **296–453 ms** |
| 新建对象 + 立即回读校验 | 253 ms | 937 ms |
| 精确幂等重放（零重复对象） | 3 ms | 12 ms |
| 局部补丁回滚（零隐式保存） | 21 ms | 204 ms |

<details>
<summary><strong>历史端到端验收基线（2026-08-30 冻结基线 &amp; ADS 2027 对比）</strong></summary>

![ADS 与 HFSS 完整流程中 Agent 耗时与 Bridge+EDA 实际耗时拆分](docs/assets/readme/runtime-complete-workflow-time.png)

| 端到端链路（2026-08-30 冻结基线） | Codex 总耗时 / Bridge+EDA | 对比客户端总耗时 / Bridge+EDA |
| :--- | ---: | ---: |
| ADS 建电路 → 仿真 → 双页 DDS（6 器件，31 有效行） | **40.594 s** / **5.157 s** | **36.953 s** / **5.157 s** |
| HFSS 3D Layout → 求解 → 原生报告（5 频点 1–5 GHz） | 242.657 s / 209.360 s | 229.328 s / 202.641 s |

![六项有界重复 EDA 测试中的客户端耗时分布](docs/assets/readme/codex-pi-bounded-tests.png)

- 完整测试方法与边界说明：[2026-08-30 基线总结](evals/BASELINE_2026-08-30_CODEX_PI_SUMMARY.md) · [图表生成脚本](scripts/render_public_readme_charts.py)。
- 另一次 2026-09-01 ADS 2027 回归对比中，Runtime MCP + Skills 综合通过 **22/24**（知识检索 **18/18**；受监管原生执行中位 `2.379 s`），对比官方 ADS MCP 综合 **18/24**（无头 AC 执行 **6/6**）（[审计明细](https://github.com/cottman99/ads-agent-bridge/blob/main/docs/BENCHMARK_ADS2027_HEADLESS_AC.md)）。

</details>

---

## 常见问题（FAQ）与文档索引

<details>
<summary><strong>1. 使用 Claude Code、VS Code Copilot、Codex 或 Cursor 前需要手动启动 <code>eda-runtime serve</code> 吗？</strong></summary>
<p>本机 stdio MCP 场景不需要：MCP 客户端会自动拉起 <code>eda-runtime mcp serve</code>。仅在需要 240 行 <code>/ui</code> 控制台、Streamable HTTP <code>POST /mcp</code>、SSE <code>/v1/events</code> 或按需 <code>--mirror-remote-clipboard</code> 时运行 <code>eda-runtime serve</code>。</p>
</details>

<details>
<summary><strong>2. AI 会悄悄覆盖或损坏我当前打开的 ADS 原理图或 HFSS 工程吗？</strong></summary>
<p>不会。只读检查走 <code>eda.inspect</code>；直连实时修改通过 <code>eda.run(mode="live")</code> 在原生撤销 / <code>branch_name</code> 分支保护下执行且绝不隐式存盘；后台仿真默认通过 <code>eda.run(mode="background")</code> 零复制原位运行（产物写入独立运行目录），也可按需使用 <code>eda.run(mode="copy_solve")</code> 在有界隔离副本上执行。</p>
</details>

<details>
<summary><strong>3. EDA Bridge Runtime 会在后台持续轮询我的 EDA 窗口或剪贴板吗？</strong></summary>
<p>默认完全不会。<code>Copy for AI</code> 仅在手动点击时原子落盘（<code>&lt;= 50 ms</code>）；远程 SSH 剪贴板镜像严格按需通过 <code>eda-runtime serve --mirror-remote-clipboard</code> 开启（走独立快通道，最小间隔 <code>1.5 s</code>）。</p>
</details>

<details>
<summary><strong>4. 如何从 <code>v0.3.0a1</code> / <code>v0.4.0a1</code> 平滑升级？</strong></summary>
<p>将三个包同步升级至 <code>0.5.0a3</code>，再重新执行 <code>ads-agent addon install</code> 和/或 <code>ansysem-agent context-addin install</code>，安装器会自动剪除旧弹窗文件与多余工具栏按钮。旧 MCP 配置里残留的 <code>--surface vnext</code> 参数在迁移期内仍保持平滑兼容。</p>
</details>

- **协议契约与 Schema**：[Protocol v2 规范](docs/contracts/vnext-protocol-v2.md) · [`eda.context-ref/v1`](docs/schemas/context-ref-v1.schema.json) · [`request/v2`](docs/schemas/request-v2.schema.json) · [`response/v2`](docs/schemas/response-v2.schema.json)
- **客户端集成**：[DeepSeek Harness 插件（`integrations/dsh-eda-bridge/`）](integrations/dsh-eda-bridge/) · [Codex 插件（`plugins/eda-bridge-runtime/`）](plugins/eda-bridge-runtime/)
- **配套厂商桥接与记录**：[ADS Agent Bridge](https://github.com/cottman99/ads-agent-bridge) · [AnsysEM Agent Bridge](https://github.com/cottman99/ansysem-agent-bridge) · [验收记录](docs/ACCEPTANCE.md) · [更新日志](CHANGELOG.md)
