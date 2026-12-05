# EDA Bridge Runtime

<p align="center">
  <img src="plugins/eda-bridge-runtime/assets/logo.png" width="150" alt="EDA Bridge Runtime logo">
</p>

<p align="center"><strong>自然地提出任务，稳定地到达正确的 EDA，并留下可恢复、可验证的结果。</strong></p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong> ·
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="PyPI" src="https://img.shields.io/pypi/v/eda-bridge-runtime"></a>
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="Python" src="https://img.shields.io/pypi/pyversions/eda-bridge-runtime"></a>
  <a href="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/cottman99/eda-bridge-runtime"></a>
</p>

**EDA Bridge Runtime** 是面向射频、微波与电子设计自动化的开源 **Model Context Protocol (MCP) 服务端** 与本地 / SSH 调度控制平面，支持在 **Windows 与 Linux** 上将 **Codex**、**Antigravity**、**Claude Code**、**Cursor**、**Pi** 与 **DeepSeek Harness** 等 AI 客户端稳定接入 **Keysight ADS**（DE、DDS、Momentum）及 **Ansys Electronics Desktop (AEDT)**（HFSS、HFSS 3D Layout、PyAEDT、PyEDB）。通过“指哪打哪” `[@eda:Sn ...]` 短句柄、严格会话路由、可撤回实时修改与隔离副本仿真，在**绝不将私有 PDK、客户工程或厂商文档传出 EDA 宿主机的前提下**让 AI 完成可验证的工程闭环。

![一个工程请求到达本机或远程 EDA，并返回经过验证的结果](docs/assets/readme/runtime-engineer-workflow-v3.png)

---

## 系统架构（`v0.3.0a1` vNext 控制平面）

EDA Bridge Runtime 将 **AI 交互层**（精简 5 工具 MCP、本地 HTTP/SSE 与 Web 控制台）与 **厂商执行层**（运行在本机或 SSH 远端 EDA 宿主机的官方 Python Bridge）解耦，兼顾轻量化提示词与工程安全性。

![EDA Bridge Runtime v0.3.0a1 五工具 MCP 控制平面系统架构图](docs/assets/readme/vnext-architecture.png)

### 5 工具 vNext MCP 接口矩阵

| MCP 工具 | 核心职责 | 安全边界 |
| --- | --- | --- |
| `eda.context` | 解析 `[@eda:Sn]` 短句柄或 `EDA_CONTEXT:v2:`，查看焦点/锁路由与解码后的实时 `design_manifest` | 只读；从不猜测未绑定的前台窗口 |
| `eda.docs` | 检索匹配版本号的厂商官方 Python/AEL/PyAEDT/PyEDB API、`helpers.py` 与任务验证记忆片段 | 离线本地文档索引；仅留在 EDA 宿主机 |
| `eda.inspect` | 执行受限的实时几何、层次结构、Setup、Sweep 与端口探查 | 严格只读，零文件写入 |
| `eda.run` | 分发 `live_patch`（事务/分支可撤回微调）或 `copy_solve`（隔离副本仿真） | 不隐式保存用户工程；强制幂等键校验 |
| `eda.job` | 轮询求解进度、读取持久化回执、断线恢复或安全取消长仿真任务 | 仅绑定 `127.0.0.1`；客户端断开不丢任务 |

---

## “指哪打哪”界面交互与工作流

在 **Keysight ADS** 或 **Ansys AEDT** 窗口中选中任意器件、走线、端口、Setup 或 Sweep，在预热的快捷键弹窗内补充一句话需求，即可将极简 `[@eda:Sn ...]` 短句柄贴入任意 AI 对话框。

![从 EDA 窗口点选、弹窗暂存到跨端粘贴并验证执行的四步工作流](docs/assets/readme/vnext-point-and-ask-flow.png)

- **快捷键分流操作**：`Enter`（复制单条短句柄）、`+ Stage / + 暂存`（静默入队 50 条环形缓冲区 `StagingStore`）、`Ctrl+Enter`（整批合并复制）。
- **防劫持 SSH 剪贴板同步**：远端 X11/Xvfb 弹窗产生的新条目会自动同步到本机剪贴板，并在守护进程启动时严格保护用户原有剪贴板不被覆盖。
- **DeepSeek Harness 原生融合（`@eda-bridge-runtime/dsh-eda-bridge`）**：在对话框上方渲染一键点击复制的 `Sn` 芯片、暂存抽屉、SSH 连接向导与变更差异卡片。
- **Environment Center Web 控制台（`eda-runtime ui`）**：本机浏览器可视化管理多节点连接与版本、查看长任务实时进度及待用句柄队列。

### 上下文格式对比：`[@eda:Sn ...]` 与旧版 `EDA_CONTEXT:v2:`

| 对比维度 | `[@eda:Sn ...]` 行内短句柄（`v0.3.0a1`） | 旧版 `EDA_CONTEXT:v2:` 粘贴文本块 |
| --- | --- | --- |
| 提示词占用 | 极简句柄（如 `[@eda:S1 R1 (ADS)]`），由 50 条持久化环形队列支撑 | 约 20 行明文 JSON + 校验和 |
| 跨软件 / 跨机器混采 | 支持在同一次批处理中混合 ADS 与 AEDT、本地与远端对象 | 单次复制单一快照 |
| 多进程一致性 | 跨进程 mtime/摘要实时重载，在 CLI、MCP 与 DSH 间自动同步 | 自包含静态载荷 |
| 向后兼容性 | 通过 `eda.context(refs=["S1"])` 自动解析 | 仍 100% 兼容 `eda.context` |

---

## 10 秒快速上手

### 1. 在运行 Agent 的电脑安装 Runtime

```console
python -m pip install "eda-bridge-runtime==0.3.0a1"
eda-runtime doctor
```

在运行 EDA 软件的本机或服务器上按需安装对应厂商 Bridge（安装任意 Bridge 时会自动安装兼容版本 Runtime）：

- **Keysight ADS（DE / DDS / Momentum）**：[ADS Agent Bridge](https://github.com/cottman99/ads-agent-bridge)（`pipx install ads-agent-bridge`）
- **Ansys Electronics Desktop（HFSS / 3D Layout / PyEDB）**：[AnsysEM Agent Bridge](https://github.com/cottman99/ansysem-agent-bridge)（`pipx install ansysem-agent-bridge`）

### 2. 接入你的 AI 客户端（开箱即用 MCP 配置）

将以下配置添加到 **Antigravity**、**Claude Code**、**Cursor** 或任意 MCP 客户端的 `mcpServers` 中：

```json
{
  "mcpServers": {
    "eda-bridge-runtime": {
      "command": "eda-runtime",
      "args": ["mcp", "serve", "--surface", "vnext"]
    }
  }
}
```

或使用 CLI 一键配置隔离客户端与后台服务：

```console
# 安装 Codex 隔离配置（启用 vNext 5 工具 MCP 与技能）
eda-runtime agent-profile codex install --surface vnext

# 查看 Pi Agent 扩展安装说明
eda-runtime agent-profile pi install --help

# 启动本地环回 API 守护进程与 Web 控制台（--port 0 自动避开系统保留端口）
eda-runtime serve --port 0
eda-runtime ui
```

---

## 平台与客户端支持矩阵

| 类别 | 已支持对象与能力 | 说明 |
| --- | --- | --- |
| **EDA 仿真软件** | Keysight ADS 2025+（2024.2 预览；DE、DDS、Momentum） · Ansys AEDT 2026 R1（HFSS、HFSS 3D Layout、PyAEDT、PyEDB） | 全部通过本地官方 Python/API 运行，不含任何闭源厂商代码 |
| **AI 客户端** | Codex · Antigravity · Claude Code · Cursor · Pi Agent · DeepSeek Harness（`@eda-bridge-runtime/dsh-eda-bridge`） | 标准 MCP stdio（`--surface vnext`）、环回 HTTP/SSE 与 DSH 原生插件 |
| **部署拓扑** | 单机本地（`local`） · 本机 Agent + 远端 Linux EDA 服务器集群（`ssh` 自动配置） | 本地与 SSH 共享完全一致的安全、审计与 `Sn` 暂存路径 |
| **操作系统** | Windows 10/11 · Linux（支持 X11/Xvfb GTK3 与 Tk 弹窗） | 控制面仅监听 `127.0.0.1` |

---

## 原生 EDA 实测结果展示（公开合成工程验收）

以下截图全部采集自真实运行的 ADS 与 AEDT 桌面窗口，非 Python 重绘或伪造 UI。

| 可继续编辑的 ADS 结果 | 可继续编辑的 HFSS 结果 |
| --- | --- |
| ![公开验收中的原生 ADS Data Display](docs/assets/readme/ads-native-dds.png) | ![公开验收中的原生 AEDT S 参数 Report](docs/assets/readme/ansys-native-s-parameters.png) |

| 可直接检查的 AEDT 模型状态 | 让执行可恢复的公共路径 |
| --- | --- |
| ![包含工程树、布局和叠层的原生 AEDT 模型窗口](docs/assets/readme/ansys-native-layout-stackup.png) | ![一条自然语言需求变成一个可恢复的 EDA 计划，并返回全新验证的证据](docs/assets/readme/runtime-user-flow.png) |

---

## 实测性能与基准数据

> **范围说明：** 下方数据均源自可复现的公开合成工程受限基线（[public-readme-data-v1.json](evals/public-readme-data-v1.json)），代表真实工步开销，不构成通用厂商排名。

### 现场可控微调延迟（无需重启进程，支持局部回滚）

![ADS 和 AEDT 中现场可控微调延迟对比图](docs/assets/readme/supervised-live-edit-latency.png)

| 已通过验收的实时操作 | ADS 2026 Update 2.1 | AEDT 2026 R1 |
| --- | ---: | ---: |
| 热态参数修改 | **93–187 ms** | **296–453 ms** |
| 新建对象 + 立即回读 | 253 ms | 937 ms |
| 精确幂等重放（零重复对象） | 3 ms | 12 ms |
| 局部补丁回滚（不隐式保存） | 21 ms | 204 ms |

### 端到端完整旅程耗时（2026-08-30 冻结基线）

![ADS 和 HFSS 完整工作流时间在 Agent 与 Bridge+EDA 之间的分布](docs/assets/readme/runtime-complete-workflow-time.png)

- **ADS 电路 → 仿真数据 → 双页原生 DDS**：从空白工作区搭建 6 实例 AC 电路、导出 31 行有限数据并全新重开矩形图/极坐标图 DDS，Codex 总耗时 **40.594 s**（Bridge + EDA 仅 **5.157 s**），Pi 总耗时 **36.953 s**（Bridge + EDA **5.157 s**）。
- **HFSS 3D Layout → 求解 → 原生报告**：从空白工程建立三层两端口结构、求解 1–5 GHz 五频点并全新重开原生 S 参数 Report，Codex 总耗时 **242.657 s**（Bridge + EDA **209.360 s**），Pi 总耗时 **229.328 s**（Bridge + EDA **202.641 s**）。

| 完整旅程 | Codex 总耗时 / Bridge + EDA | Pi 总耗时 / Bridge + EDA |
| --- | ---: | ---: |
| ADS 电路 → 数据 → 双页 DDS | 40.594 s / 5.157 s | 36.953 s / 5.157 s |
| HFSS 布局 → 求解 → Report | 242.657 s / 209.360 s | 229.328 s / 202.641 s |

![Codex 和 Pi Agent 在六项受限重复 EDA 测试中的总耗时对比](docs/assets/readme/codex-pi-bounded-tests.png)

- 详情参见 [2026-08-30 基线汇总](evals/BASELINE_2026-08-30_CODEX_PI_SUMMARY.md)、[机读基线 JSON](evals/public-readme-data-v1.json) 与 [图表生成脚本](scripts/render_public_readme_charts.py)。
- 在另一次 2026-09-01 ADS 2027 对照实验中，Runtime MCP + 技能体系总通过率为 **22/24**（知识检索 **18/18**，受管原生程序执行中位耗时 **2.379 s**），官方 MCP 为 **18/24**（无界面 AC 执行 6/6）。详情参见 [ADS 2027 对比方法与数据](https://github.com/cottman99/ads-agent-bridge/blob/main/docs/BENCHMARK_ADS2027_HEADLESS_AC.md)。

---

## 安全与隐私承诺

- **本地环回与数据不出域**：所有控制服务仅绑定 `127.0.0.1`（跨机流量由用户 SSH 隧道承载）；私有 PDK、客户电路图、`.aedt`/`.aedb` 工程包与厂商帮助文档始终留在 EDA 宿主机。
- **绝不隐式覆盖用户原工程**：`live_patch` 必须绑定精确会话指纹并经由事务/`undo`/分支回滚保护，是否保存由工程师显式决定；`copy_solve` 强制在隔离副本中求解。
- **长任务断点不丢失、重试不重复**：提交求解前先落盘持久化回执，客户端断线不影响远端求解，重放相同幂等键不会重复创建对象或启动第二次仿真。
- **零凭据泄漏与精简审计**：`[@eda:Sn]` 与 `EDA_CONTEXT:v2:` 不包含口令或动态端口；追加式审计账本仅记录指纹与结构化元数据，不存聊天正文。

---

## 常见问题（FAQ）

<details>
<summary><strong>1. 支持哪些 AI 编程助手或 Agent 客户端？</strong></summary>
<p>只要支持 Model Context Protocol (MCP) 的客户端均可直接使用 <code>eda-runtime mcp serve --surface vnext</code> 接入，包括 Codex、Antigravity、Claude Code、Cursor 与 Pi；DeepSeek Harness 还可通过 <code>@eda-bridge-runtime/dsh-eda-bridge</code> 获得对话框上方的 <code>Sn</code> 一键芯片、连接向导与变更卡片。</p>
</details>

<details>
<summary><strong>2. AI 会不会把我正在画的 ADS 原理图或 HFSS 工程改坏？</strong></summary>
<p>默认不会。系统按风险强制分区：<code>eda.inspect</code> 严格只读；<code>live_patch</code> 要求精确绑定目标窗口并使用 ADS 原生事务或 AEDT <code>aedt_undo</code>/原子分支回滚，且绝不隐式保存；<code>copy_solve</code> 全程在隔离副本目录下执行仿真。</p>
</details>

<details>
<summary><strong>3. 本地笔记本运行 AI、公司 Linux 服务器跑 ADS/HFSS 时怎么配合？</strong></summary>
<p>在笔记本安装 Runtime，在 Linux EDA 服务器安装对应的 Bridge，通过 Environment Center Web UI 或 CLI 注册 SSH 连接即可。你在 Linux X11/Xvfb 弹窗里选中的器件和备注，会自动同步到你笔记本的本地剪贴板。</p>
</details>

<details>
<summary><strong>4. 新版 <code>[@eda:Sn ...]</code> 短句柄和旧版 <code>EDA_CONTEXT:v2:</code> JSON 怎么选？</strong></summary>
<p>推荐优先使用 <code>0.3.0a1</code> 的 <code>[@eda:Sn ...]</code>：一句话极简引用、支持跨 ADS/AEDT 混采整批发送，且 50 条历史随用随取。旧版手动复制的 <code>EDA_CONTEXT:v2:</code> 文本依然 100% 兼容。</p>
</details>

<details>
<summary><strong>5. 如果我想使用的官方 API 还没有专门封装，还能执行吗？</strong></summary>
<p>可以。Agent 会通过 <code>eda.docs</code> 检索匹配当前安装版本的本地官方文档，然后在受管事务和验证门槛下运行官方 Python / AEL / PyAEDT / PyEDB 代码，不靠“死板封装列表”限制能力边界。</p>
</details>

---

## 更多文档与链接

- [系统架构说明](docs/ARCHITECTURE.md) · [无需无休止重造封装的能力模型](docs/CAPABILITY_MODEL.md)
- [原生执行方式与迁移架构](docs/NATIVE_EXECUTION.md)
- [MCP 与 Codex 集成](docs/MCP_AND_CODEX.md) · [Pi Agent 试点说明](docs/PI_AGENT_PILOT.md)
- [Agent 端、EDA 端与混合部署分工](docs/DEPLOYMENT_ROLES.md)
- [公开验收索引](docs/ACCEPTANCE.md) · [10 月核心验收报告](https://github.com/cottman99/eda-bridge-runtime/blob/v0.2.0a1/docs/VALIDATION_2026-10-23_NATIVE_CORE.md)
- [请求协议 Schema](docs/schemas/request-v1.schema.json) · [更新日志](CHANGELOG.md) · [当前能力范围](docs/V0_1_SCOPE.md)

> **版本状态说明：** 当前为公开 Alpha 测试版本（`0.3.0a1`），建议先在可丢弃或备份的测试工程中完成联通与回归验证，再用于核心研发项目。
