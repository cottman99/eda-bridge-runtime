# EDA Bridge Runtime

<p align="center">
  <img src="plugins/eda-bridge-runtime/assets/logo.png" width="150" alt="EDA Bridge Runtime logo">
</p>

<p align="center"><strong>在 EDA 窗口随手点选，自然语言下达需求；所有修改可随时撤回，所有仿真均隔离可验证。</strong></p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong> ·
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="PyPI" src="https://img.shields.io/pypi/v/eda-bridge-runtime"></a>
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="Python" src="https://img.shields.io/pypi/pyversions/eda-bridge-runtime"></a>
  <a href="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/cottman99/eda-bridge-runtime"></a>
</p>

**EDA Bridge Runtime** 是开源的 **Model Context Protocol (MCP) 服务端**与本地/SSH 调度控制平面，支持在 **Windows 与 Linux** 上将 **Codex**、**Antigravity**、**Claude Code**、**Cursor**、**Pi** 与 **DeepSeek Harness** 等 AI 助手接入 **Keysight ADS**（DE、DDS、Momentum）及 **Ansys Electronics Desktop (AEDT)**（HFSS、HFSS 3D Layout、PyAEDT、PyEDB）。工程师可在图形界面直接点选器件生成极简 `[@eda:Sn ...]` 短句柄，执行一键可撤回的实时微调或隔离副本仿真，同时保证私有 PDK、工程模型与厂商文档始终不出 EDA 宿主机。

![一个工程请求到达本机或远程 EDA，并返回经过验证的结果](docs/assets/readme/runtime-engineer-workflow-v3.png)

---

## 实景效果 Showcase：所见即所控

### 1. 在 ADS / AEDT 窗口直接框选 + 一键批注（`Enter` / `+ 暂存` / `Ctrl+Enter`）

在 **Keysight ADS** 或 **Ansys AEDT** 里选中元件或端口，弹窗内写一句话要求即可：`Enter` 复制单条短句柄 `[@eda:S2 ...]`、`+ 暂存` 静默加入队列（最多 50 条，支持跨 ADS/AEDT 混采）、`Ctrl+Enter` 整批复制。通过 SSH 连接远程 Linux 服务器时，选区会自动同步到你笔记本的本地剪贴板。

![ADS 原理图实时弹出 Point-and-Ask 悬浮窗，队列包含 S1 与当前选中的 S2](docs/assets/readme/showcase-ads-popover.png)

### 2. 极简 `[@eda:Sn ...]` 粘贴对话 + 修改后“接受 / 撤销”一目了然

告别粘贴二十行 JSON。把 `[@eda:S1 ...]` / `[@eda:S2 ...]` 直接贴进 **Codex**、**Antigravity**、**Claude Code**、**Cursor** 或 **DeepSeek Harness**。现场调参默认不写入磁盘工程，回读结果后可一键 **Accept（确认保留）** 或 **Revert Unsaved（撤销改动）**：

![DeepSeek Harness 原生插件效果：可点击的 Sn 芯片、实测参数回读表以及 Accept/Revert 审核栏](docs/assets/readme/showcase-dsh-workflow.png)

> **典型工程对话示例：**
> ```text
> 你：  对比 ADS 里的 [@eda:S1 Demo_Amp:R1,L_match] 和 HFSS 里的 [@eda:S2 Demo_Via:Port1]，
>       再拷贝一份副本把 L_match 从 1.2 nH 扫到 1.8 nH 看 S11。
> AI：  只读核验两套工程当前设置 → 自动克隆 ADS 兄弟副本 → 跑通 AC 扫频 →
>       确认 31 行有限数值输出，并在原生 DDS 中绘制可编辑曲线。
> ```

### 3. 本地控制台 Web UI：多版本切换与 SSH 节点总览（`eda-runtime ui`）

执行 `eda-runtime ui` 即可在浏览器查看本机与远程 SSH EDA 服务器节点状态、锁定特定版本避免调错窗口、实时观察待用 `Sn` 队列与长仿真运行状态：

![真实运行的 Environment Center Web 控制台：展示本地工作站、rf-cluster-01 SSH 节点、待用选区队列与已通过任务](docs/assets/readme/showcase-web-ui.png)

### 4. 原生 EDA 软件实拍成果（非外部脚本重绘）

| 可继续编辑的原生 ADS DDS 结果页 | 可继续编辑的原生 HFSS S 参数 Report |
| --- | --- |
| ![公开验收中的原生 ADS Data Display](docs/assets/readme/ads-native-dds.png) | ![公开验收中的原生 AEDT S 参数 Report](docs/assets/readme/ansys-native-s-parameters.png) |

| 可直接检查的 AEDT 叠层与端口模型 | 系统总架构图（`v0.3.0a1`） |
| --- | --- |
| ![包含工程树、布局和叠层的原生 AEDT 模型窗口](docs/assets/readme/ansys-native-layout-stackup.png) | ![EDA Bridge Runtime 五工具 MCP 控制平面系统架构图](docs/assets/readme/vnext-architecture.png) |

---

## 3 分钟快速上手（按使用场景选择）

### 场景 A — 单机使用（AI 客户端与 ADS/AEDT 在同一台电脑）

```console
# 1. 安装对应厂商 Bridge（务必加 --include-deps，确保 eda-runtime 命令同步进入 PATH）
pipx install --include-deps ads-agent-bridge
# 以及 / 或安装 AnsysEM：
pipx install --include-deps ansysem-agent-bridge

# 2. 自动发现并注册本机所有 ADS / AEDT 安装版本
eda-runtime connect --local
eda-runtime doctor
```

### 场景 B — 本机笔记本运行 AI + 远程 Linux 服务器运行 ADS/AEDT（SSH）

1. **在远程 Linux 服务器**安装对应 Bridge（`pipx install ads-agent-bridge` / `ansysem-agent-bridge`）并完成 `setup`。
2. **在本机笔记本**安装 Runtime，一行命令自动探测并配置好远程 SSH 服务器（无需手动去服务器写启动脚本）：

```console
python -m pip install "eda-bridge-runtime==0.3.0a1"
eda-runtime connect --ssh user@eda-server
eda-runtime ui   # 可选：打开 Web 控制台，并开启 SSH 选区自动同步到本机剪贴板
```

### 接入你的 AI 客户端

- **Antigravity / Claude Code / Cursor / 任意 MCP 客户端** — 将下面配置加入 `mcpServers`（客户端会自动按 stdio 拉起服务；仅使用本地 MCP 时**不需要**额外手动启动 `eda-runtime serve`）：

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

- **Codex** — 一键安装隔离的 vNext Profile（不污染原有配置）：

```console
eda-runtime agent-profile codex install --surface vnext
```

- **DeepSeek Harness（仓库内置插件）** — `Sn` 芯片栏与变更卡片随本源码仓库一同提供在 [`integrations/dsh-eda-bridge/`](integrations/dsh-eda-bridge/) 目录（参见 [`cordis.patch.example.yml`](integrations/dsh-eda-bridge/cordis.patch.example.yml)，当前为仓库内置私有插件、未发 npm）。搭配使用时后台运行 `eda-runtime serve --port 0`。
- **Pi Agent** — 通过 `eda-runtime agent-profile pi install --help` 查看安装方式。

---

## 5 工具 MCP 能力与平台矩阵

| AI 调用工具 | 职责说明 | 安全约束 |
| --- | --- | --- |
| `eda.context` | 解析 `[@eda:Sn ...]` 短句柄或旧版 `EDA_CONTEXT:v2:`，返回当前绑定工程与设计清单 | 只读，从不盲猜未绑定的前台窗口 |
| `eda.docs` | 检索与当前软件版本一致的 ADS/AEDT 官方 API 文档与已验证配方 | 纯本地离线索引，私有帮助文档不出域 |
| `eda.inspect` | 查看电路元件参数、叠层、端口、Setup 与扫频设置 | 严格只读，零磁盘改动 |
| `eda.run` | 在打开窗口中执行可撤回的实时微调（`live_patch`），或在兄弟副本运行仿真（`copy_solve`） | 绝不隐式保存原工程；超時重试不重复创建对象 |
| `eda.job` | 追踪长耗时 EM/电路求解进度、断网重连查询与干净取消任务 | 客户端断开或休眠均不丢失计算状态 |

| 平台支持 | 覆盖范围 |
| --- | --- |
| **Keysight ADS** | ADS 2025+ 稳定支持 · ADS 2024 Update 2 预览（DE 原理图/版图、DDS、Momentum）— [ADS Agent Bridge](https://github.com/cottman99/ads-agent-bridge) |
| **Ansys AEDT** | AEDT 2026 R1 实测通过（HFSS、HFSS 3D Layout、PyAEDT、PyEDB）— [AnsysEM Agent Bridge](https://github.com/cottman99/ansysem-agent-bridge) |
| **系统与连接方式** | Windows 10/11 与 Linux（单机本地或免密 SSH 远程集群） |

---

## 实测性能与基准数据

> **口径说明：** 下方数据均源自可复现合成测试工程的受限工程基线（[public-readme-data-v1.json](evals/public-readme-data-v1.json)），仅反映实测工步开销，不构成通用厂商排名。

### 现场可控微调延迟（无需重启，随时单步回滚）

![ADS 和 AEDT 中现场可控微调延迟对比图](docs/assets/readme/supervised-live-edit-latency.png)

| 已验收的实时操作 | ADS 2026 Update 2.1 | AEDT 2026 R1 |
| --- | ---: | ---: |
| 热态参数修改 | **93–187 ms** | **296–453 ms** |
| 新建对象 + 立即回读 | 253 ms | 937 ms |
| 精确幂等重放（零重复对象） | 3 ms | 12 ms |
| 局部补丁回滚（不隐式保存） | 21 ms | 204 ms |

### 端到端完整工作流耗时（2026-08-30 冻结基线）

![ADS 和 HFSS 完整工作流时间在 Agent 与 Bridge+EDA 之间的分布](docs/assets/readme/runtime-complete-workflow-time.png)

- **ADS 电路 → 仿真数据 → 双页原生 DDS**（空白新建 6 实例电路、导出 31 行有限数据并全新重开矩形/极坐标 DDS）：Codex 总耗时 **40.594 s**（Bridge + EDA **5.157 s**），Pi 总耗时 **36.953 s**（Bridge + EDA **5.157 s**）。
- **HFSS 3D Layout → 求解 → 原生报告**（空白新建三层两端口结构、求解 1–5 GHz 五频点并全新重开 Report）：Codex 总耗时 **242.657 s**（Bridge + EDA **209.360 s**），Pi 总耗时 **229.328 s**（Bridge + EDA **202.641 s**）。

| 完整旅程 | Codex 总耗时 / Bridge + EDA | Pi 总耗时 / Bridge + EDA |
| --- | ---: | ---: |
| ADS 电路 → 数据 → 双页 DDS | 40.594 s / 5.157 s | 36.953 s / 5.157 s |
| HFSS 布局 → 求解 → Report | 242.657 s / 209.360 s | 229.328 s / 202.641 s |

![Codex 和 Pi Agent 在六项受限重复 EDA 测试中的总耗时对比](docs/assets/readme/codex-pi-bounded-tests.png)

- 方法与解释边界详见 [2026-08-30 基线汇总](evals/BASELINE_2026-08-30_CODEX_PI_SUMMARY.md) 与 [图表生成脚本](scripts/render_public_readme_charts.py)。
- 在另一次 2026-09-01 ADS 2027 对照实验中，Runtime MCP + Skills 总通过 **22/24**（知识检索 **18/18**，受管原生执行中位耗时 **2.379 s**），官方 MCP 为 **18/24**（无界面 AC 执行 **6/6**），详见 [ADS 2027 对比记录](https://github.com/cottman99/ads-agent-bridge/blob/main/docs/BENCHMARK_ADS2027_HEADLESS_AC.md)。

---

## 常见问题（FAQ）

<details>
<summary><strong>1. 在 Codex、Antigravity 或 Claude Code 里使用前，需要手动运行 <code>eda-runtime serve</code> 吗？</strong></summary>
<p>单机按标准 MCP 接入时<strong>不需要</strong>：客户端会自动通过 stdio 启动 <code>eda-runtime mcp serve --surface vnext</code>。当你希望打开 Environment Center Web 控制台、开启远程 SSH 选区自动同步到本机剪贴板、或对接 DeepSeek Harness 时，再运行 <code>eda-runtime ui</code> 或 <code>eda-runtime serve --port 0</code>。</p>
</details>

<details>
<summary><strong>2. AI 会不会误操作改坏我正在画的原理图或 HFSS 工程？</strong></summary>
<p>默认不会。查询走严格只读 <code>eda.inspect</code>；现场微调全程处于可撤回事务/分支保护之下且绝不隐式保存；任何扫描或电磁求解都会先克隆隔离副本再运行。</p>
</details>

<details>
<summary><strong>3. 之前用习惯了右键复制长串 JSON（<code>EDA_CONTEXT:v2:</code>），升级后还能用吗？</strong></summary>
<p>可以无缝混用。<code>eda.context</code> 同时支持新版极简 <code>[@eda:Sn ...]</code> 短句柄和旧版 <code>EDA_CONTEXT:v2:</code> / Base64 文本。</p>
</details>

<details>
<summary><strong>4. 私有 PDK、客户模型和帮助文档会传到外部吗？</strong></summary>
<p>不会。全部工程文件与文档索引留在 EDA 宿主机；控制服务仅绑定 <code>127.0.0.1</code>（跨机走你的 SSH 通道），对话中只传递选区句柄与校验摘要。</p>
</details>

---

## 安全承诺与完整文档

- **严格本地环回（`127.0.0.1`）**、随机令牌鉴权、追加式结构化审计账本，且绝不隐式保存工程文件。
- 缺少可选 Markdown 经验包时，Agent 依然可以通过受管事务调用匹配版本的官方 Python / AEL / PyAEDT / PyEDB API。
- **延伸阅读**：[架构总览](docs/ARCHITECTURE.md) · [能力演进模型](docs/CAPABILITY_MODEL.md) · [原生执行与迁移](docs/NATIVE_EXECUTION.md) · [MCP 与 Codex 集成](docs/MCP_AND_CODEX.md) · [多端部署分工](docs/DEPLOYMENT_ROLES.md) · [公开验收汇总](docs/ACCEPTANCE.md) · [10 月核心验收](https://github.com/cottman99/eda-bridge-runtime/blob/v0.2.0a1/docs/VALIDATION_2026-10-23_NATIVE_CORE.md) · [协议 Schema](docs/schemas/request-v1.schema.json) · [更新日志](CHANGELOG.md)

> **版本状态说明：** 当前为公开 Alpha 版本（`0.3.0a1`），建议先在测试或备份工程完成联通验证后再投入关键项目使用。
