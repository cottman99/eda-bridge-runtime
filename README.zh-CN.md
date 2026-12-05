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

**EDA Bridge Runtime（`v0.5.0a1`）** 是开源的 **Model Context Protocol（MCP）服务端**、**MCP Resources** 宿主与 **Protocol v2** 本机/SSH 控制平面，将 **DeepSeek Harness**、**Claude Code**、**VS Code Copilot**、**Codex**、**Cursor**、**Antigravity** 等主流 AI 编程客户端，安全连接至 **Windows / Linux** 上的 **Keysight ADS**（DE 原理图/版图、DDS、Momentum EM）与 **Ansys Electronics Desktop（AEDT）**（3D HFSS、HFSS 3D Layout、PyAEDT、PyEDB）。

告别 EDA 内复杂弹窗、暂存队列与后台轮询——整个 EDA 界面只保留**一个 `Copy for AI` 动作**，复制一条人类可读的短链接（如 `[ADS · LNA_Stage1 · R1,C2](eda://c/7f3a9c)` 或 `[HFSS@lab-gpu · PatchAnt · Port1](eda://c/9b4e10)`），同时私有 PDK、工程与官方文档始终留在 EDA 宿主机本地。

---

## 10 秒看懂核心工作流

```mermaid
flowchart LR
    A["1. 在 ADS / HFSS 中框选对象\n右键点击 Copy for AI (<=50 ms)"] -->|"原子落盘 JSON +\n复制短 Markdown 链接"| B["2. 在任意 AI 对话框粘贴或 @\n本地与远程多窗口自由组合"]
    B -->|"5 个 MCP 工具 +\nMCP Resources (eda://c/{id})"| C["3. Protocol v2 双通道运行时\n快通道(文档/上下文/任务) + 执行通道"]
    C --> D["只读检查 Inspect\n可撤销实时修改 (Undo/分支)\n隔离拷贝仿真 (实时进度/一键取消)"]
```

| 步骤 | 工程师操作 | 底层执行机制 |
| :--- | :--- | :--- |
| **1. 捕获** | 在 ADS 或 AEDT 中框选器件/几何/工程树，右键点击 **`Copy for AI`** | 本地生成 6 位短 ID，原子写入 `eda.context-ref/v1`（`<= 50 ms`，零 SDK 冷导入），剪贴板写入 `[Label](eda://c/<id>)` |
| **2. 组合** | 在对话框中自由粘贴多条链接，或输入 **`@` / `#`** 直接选取最近记录 | **DeepSeek Harness** 自动折叠为原生行内胶囊；**Claude Code / VS Code** 原生读取 **MCP Resources**；**Codex / Cursor** 直接解析 Markdown |
| **3. 执行** | 让 Agent 查文档、读参数、微调原理图/版图，或后台跑电路/EM 扫描 | 只读 `eda.inspect`、可回滚 `live_patch`（绝不隐式覆盖保存）、或在独立副本上执行 `copy_solve`（实时进度与完整进程树取消） |

---

## 实景效果 Showcase（`v0.5.0a1`）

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

### 配套厂商 Bridge（三仓统一对齐 `v0.5.0a1`）

| 软件包 | 定位 | 支持的 EDA 版本与核心能力 |
| :--- | :--- | :--- |
| **[eda-bridge-runtime](https://github.com/cottman99/eda-bridge-runtime)**（`0.5.0a1`） | 控制平面、统一 MCP 与 MCP Resources、SSH Worker Kernel 自动部署、`/ui` 控制台 | Windows 与 Linux · 纯标准库零第三方依赖（`dependencies = []`） |
| **[ads-agent-bridge](https://github.com/cottman99/ads-agent-bridge)**（`0.5.0a1`） | Keysight ADS DE/DDS 插件与执行桥接 | ADS 2025+ 稳定支持 · ADS 2024 Update 2 预览 · 原理图/版图、DDS、Momentum EM（`adsMomWrapper` + `inspect_citi`） |
| **[ansysem-agent-bridge](https://github.com/cottman99/ansysem-agent-bridge)**（`0.5.0a1`） | Ansys AEDT 插件与执行桥接 | AEDT 2026 R1 实机验证 · 独立 **3D HFSS `.aedt`**、**HFSS 3D Layout**（`.aedt`+`.aedb`）、通用 PyAEDT 与离线 PyEDB |

### 渐进增强客户端体验矩阵

一套标准链接格式（`[label](eda://c/<id>)`）+ 标准 **MCP Resources** 通用所有客户端，并按客户端能力自动升级体验：

| AI 客户端 | 集成层级 | 交互体验 | 接入方式 |
| :--- | :--- | :--- | :--- |
| **DeepSeek Harness（`0.2.2-rc.5+`）** | 官方 Cordis UI 插件（约 540 行） | 粘贴自动折叠为原生行内胶囊（`ReferenceChipNode`）、置顶 `@` 选择器、已发消息胶囊渲染、底部 `EDA` 快捷入口（零 DOM Hack） | 在 `cordis.patch.yml` 中增加单条配置（[`integrations/dsh-eda-bridge/`](integrations/dsh-eda-bridge/)） |
| **Claude Code / VS Code Copilot** | 原生 **MCP Resources** | 通过 `@` / `#` 直接引用 `eda://c/<id>`、`eda://recent`、`eda://connections` 与模板 `eda://c/{id}` | 标准 `mcpServers`（`eda-runtime mcp serve`）或 HTTP `POST /mcp` |
| **Codex / Cursor / Antigravity / 任意 MCP** | 通用 Markdown 短链接 | 直接粘贴 `[ADS · LNA_Stage1 · R1,C2](eda://c/7f3a9c)`，Agent 通过 `eda.context` 自动解析完整目标 | 标准 `mcpServers`（`eda-runtime mcp serve`）或内置 Codex 插件（[`plugins/eda-bridge-runtime/`](plugins/eda-bridge-runtime/)） |

---

## 3 分钟快速上手（`v0.5.0a1`）

### 场景 A — 本机单机模式（AI 客户端与 ADS / AEDT 在同一台电脑）

```console
# 1. 安装所需厂商 Bridge（加 --include-deps 让 eda-runtime 自动进入 PATH）
pipx install --include-deps "ads-agent-bridge==0.5.0a1"
# 和/或：
pipx install --include-deps "ansysem-agent-bridge==0.5.0a1"

# 2. 安装 EDA 内“Copy for AI”菜单、自动发现本地安装并探测 Protocol v2
ads-agent setup          # 和/或：ansysem-agent setup
eda-runtime connect --local
eda-runtime doctor --probe
```

### 场景 B — 笔记本 AI 客户端 + 远程 Linux EDA 服务器（SSH）

1. **在远程 Linux EDA 服务器上**：安装对应 Bridge（`pipx install "ads-agent-bridge==0.5.0a1"` 和/或 `pipx install "ansysem-agent-bridge==0.5.0a1"`）并执行 `ads-agent setup` / `ansysem-agent setup`。
2. **在本地笔记本上**：安装 `eda-bridge-runtime==0.5.0a1`，一条命令通过免密 SSH 自动推送纯标准库 Worker Kernel 并注册连接：

```console
python -m pip install "eda-bridge-runtime==0.5.0a1"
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
| **工具** | `eda.context` | 只读解析 `eda://c/<id>` Markdown 链接/URI/短 ID，列出近期捕获（`recent`）、连接列表（`connections`）及可选实时设计清单。 |
| **工具** | `eda.docs` | 查询宿主机本地同版本官方文档（`query`/`get`/`status`）与静态 AST Python SDK 签名（`symbol`），私有文档绝不出宿主机。 |
| **工具** | `eda.inspect` | 针对绑定实时会话执行严格只读的官方 ADS/AEDT Python 检查（零磁盘写入、零撤销栈污染）。 |
| **工具** | `eda.run` | `mode="live_patch"`（原生撤销或 `branch_name` 分支隔离，绝不隐式保存）或 `mode="copy_solve"`（在独立副本上后台仿真并返回 `job_id`）。 |
| **工具** | `eda.job` | 持久化任务管理：`status`、`wait`、`cancel`（清理隔离求解器完整进程树）与按 `patch_id` 执行 `rollback`。 |
| **Resources** | `eda://c/{id}`、`eda://recent`、`eda://connections` | 标准 MCP `resources/list`、`resources/templates/list` 与 `resources/read`，返回 `eda.context-ref/v1` JSON。 |

### `v0.5.0a1` 底层架构精要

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
<p>不会。只读检查走 <code>eda.inspect</code>；实时微调通过 <code>eda.run(mode="live_patch")</code> 在可逆撤销/分支保护下执行且绝不隐式存盘；仿真扫描一律通过 <code>eda.run(mode="copy_solve")</code> 在独立副本上运行。</p>
</details>

<details>
<summary><strong>3. EDA Bridge Runtime 会在后台持续轮询我的 EDA 窗口或剪贴板吗？</strong></summary>
<p>默认完全不会。<code>Copy for AI</code> 仅在手动点击时原子落盘（<code>&lt;= 50 ms</code>）；远程 SSH 剪贴板镜像严格按需通过 <code>eda-runtime serve --mirror-remote-clipboard</code> 开启（走独立快通道，最小间隔 <code>1.5 s</code>）。</p>
</details>

<details>
<summary><strong>4. 如何从 <code>v0.3.0a1</code> / <code>v0.4.0a1</code> 平滑升级？</strong></summary>
<p>将三个包同步升级至 <code>0.5.0a1</code>，再重新执行 <code>ads-agent addon install</code> 和/或 <code>ansysem-agent context-addin install</code>，安装器会自动剪除旧弹窗文件与多余工具栏按钮。旧 MCP 配置里残留的 <code>--surface vnext</code> 参数在迁移期内仍保持平滑兼容。</p>
</details>

- **协议契约与 Schema**：[Protocol v2 规范](docs/contracts/vnext-protocol-v2.md) · [`eda.context-ref/v1`](docs/schemas/context-ref-v1.schema.json) · [`request/v2`](docs/schemas/request-v2.schema.json) · [`response/v2`](docs/schemas/response-v2.schema.json)
- **客户端集成**：[DeepSeek Harness 插件（`integrations/dsh-eda-bridge/`）](integrations/dsh-eda-bridge/) · [Codex 插件（`plugins/eda-bridge-runtime/`）](plugins/eda-bridge-runtime/)
- **配套厂商桥接与记录**：[ADS Agent Bridge](https://github.com/cottman99/ads-agent-bridge) · [AnsysEM Agent Bridge](https://github.com/cottman99/ansysem-agent-bridge) · [验收记录](docs/ACCEPTANCE.md) · [更新日志](CHANGELOG.md)
