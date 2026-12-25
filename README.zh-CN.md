<p align="center">
  <a href="README.md">English</a> · <a href="README.ru.md">Русский</a> · <a href="README.es.md">Español</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a>
</p>

<p align="center"><img src="assets/flow.svg" width="100%" alt="Task Orchestrator · Codex Skill"></p>

<h1 align="center">Codex 的 Task Orchestrator 技能</h1>

<p align="center">
  <a href="https://github.com/RTDF8/task-orchestrator/actions/workflows/tests.yml"><img src="https://github.com/RTDF8/task-orchestrator/actions/workflows/tests.yml/badge.svg?branch=main" alt="Offline tests"></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/Python-3.11%2B-326891" alt="Python 3.11+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-0BSD-177665" alt="0BSD"></a>
</p>

<p align="center"><strong>在 Codex 中规划多步骤任务，在当前任务中检验策略，并复用经过验证的本地经验。</strong></p>

<p align="center">
  <a href="https://rtdf8.github.io/task-orchestrator/"><strong>在 Codex 中安装</strong></a> ·
  <a href="https://github.com/RTDF8/task-orchestrator/releases/latest">发布版 ZIP</a> ·
  <a href="INSTALL.md">安装指南</a> ·
  <a href="EXAMPLES.md">运行示例</a> ·
  <a href="task-orchestrator/SKILL.md">阅读技能说明</a>
</p>

> 新的注册流程可以向所有用户开放了吗？请对照拉取请求、测试结果和缺陷报告，逐项核查验收标准，并列出所有阻碍发布的问题。

主模型先确定哪些情况会阻碍发布。如果委派划算，成本较低的代理会把每项验收标准与测试和报告中的证据对应起来，并标出证据缺口。主对话会核对原始资料，区分测试未覆盖和测试未通过的情况，再建议发布或暂缓发布。

如果只需要改一行，Codex 会直接修改。

## 快速开始

安装页面默认使用英语，并勾选配置文件规则、自动更新和本地统计。发送前可以切换语言或取消勾选任意选项。

安装页面会在本机的 Codex 应用中打开一个新对话，并预填安装请求。发送请求即可开始。如果应用没有打开，请从页面复制安装请求，粘贴到新的 Codex 对话中。无需 Git。

也可以只把[代理安装指南](INSTALL_FOR_AGENTS.md)的链接粘贴到能运行本地命令的 AI 代理对话中。代理可能会请你确认。

如需手动安装，请从[最新发布版本](https://github.com/RTDF8/task-orchestrator/releases/latest)下载 **`task-orchestrator-X.Y.Z.zip`** 并完整解压。需要 Python 3.11 或更高版本，并包含 venv 和 pip。推荐使用 Python 3.13。运行前请先查看[安装程序](install.py)和[配置规则](task-orchestrator/scripts/activate.py)。

| 系统 | 在解压后的文件夹中操作 |
| --- | --- |
| Windows | 双击 `Install-Windows.cmd`，或运行 `py -3.13 -I -B install.py` |
| macOS / Linux | 运行 `python3 -I -B install.py` |

从 1.x 或 2.x 升级到 3.0 时，请先检查配置设置，再运行 3.0 安装程序（`install.py`）并加上 `--update`。跨主版本升级需要手动执行。

默认情况下，安装程序会添加技能，在独立的 Python 环境中安装可选的文件读取库，并备份现有指令，再向 Codex 配置中添加一条带标记的规则。如果 `AGENTS.override.md` 非空，就使用该文件，否则使用 `AGENTS.md`。此规则会影响**该配置下的所有项目**。对话继续使用你选定的模型。

打开一个新的 Codex 对话，直接试试下面的请求，无需提及技能名称。

> 检查这个仓库的安装说明。将说明与安装程序进行对照，列出所有不一致之处，再起草一段修正后的说明。请保持文件原样。

在活动记录中查找 `task-orchestrator/SKILL.md`。配置规则会要求 Codex 在处理多步骤任务时阅读该技能。是否启动代理取决于任务。也可以在提示词开头加上 `$task-orchestrator` 来显式调用。若 Codex 尚未识别该技能，请重启后再试。

## 如何决定委派哪些工作

| 请求 | 由主对话处理 | 可交给其他代理或工具 |
| --- | --- | --- |
| 修正一个错别字 | 完成整项修改 | 无 |
| 排查间歇性故障 | 提出假设、修复问题并验证是否出现回归 | 搜索本地日志，找出能够复现问题的条件 |
| 决定是否全量上线新的注册流程 | 确定哪些问题会阻碍发布，并建议发布或暂缓 | 将验收标准与拉取请求、测试和未解决的缺陷逐项对应 |
| 核对导出数据 | 确定分组规则并核查异常 | 用本地脚本逐行汇总 |

考虑委派时，技能会检查当前 Codex 客户端和配置中可用的模型与推理级别，从中寻找满足任务质量要求且有适用费率的方案。估算还会考虑出错成本、缓存输入、输出、上下文交接和重试。最终核验仍由主对话完成。你可以指定模型，也可以要求跳过代理。

## 3.0 新功能

**在当前任务中检验策略。** 任务与预算允许时，评估流程先提出方案，进行范围受限的试验，再整合结果并按验收标准验证。它支持确定性的文本预览和结构化策略。试验不会自动增加模型调用，也应避免重复执行具有副作用的操作。

**限制试验预算。** 试验的额外估算成本以基线为准，Performance 模式最多增加 15%，Balanced 为 5%，Economy 为 1%，Critical 为 0%。Adaptive 使用所选模式的上限。多步骤预测会计入已缓存的输入，结果仍是估算值。

**复用经过验证的本地经验。** 启用本地统计后，策略在两次经验证的配对比较中胜出后，可以成为首选策略。该设置可以回退。只有拿到实际计数时才记录用量。学习过程更新本地策略偏好，模型权重保持原样。

Task Orchestrator 的评估机制是受 Google Research 启发的独立实现，无供应商依赖，也不存在隶属关系。[策略评估](task-orchestrator/references/harness.md) · [度量](task-orchestrator/references/measurement.md) · [预测](task-orchestrator/references/forecast.md) · [研究仓库](https://github.com/google-research/harness2) · [论文](https://arxiv.org/abs/2610.14224)

## 任务分配模式

| 模式 | 工作方式 |
| --- | --- |
| **Adaptive**（默认） | 根据 Codex 能获取的各计量周期剩余额度进行调整。无法获取账号用量数据时，按 Balanced 模式运行。 |
| **Performance** | 更看重模型能力和结果质量。 |
| **Balanced** | 在预期质量和成本之间取得平衡。 |
| **Economy** | 在达到质量要求的前提下，更注重节省额度。 |
| **Critical** | 剩余额度紧张时，对消耗采用最严格的限制。 |

同一订阅下的 Codex 会话共享用量额度。下文的积分估算以单项任务为单位，与账号的剩余额度分开计算。对话上下文压缩时会保留恢复工作所需的信息。[自适应模式](task-orchestrator/references/adaptive.md) · [成本模型基准测试](BENCHMARKS.md)

## 技能如何选择成本更低的方案

Task Orchestrator 在委派之前会自动比较可行的方案，包括由主对话直接处理和交给符合要求的代理处理。在都能达到同等质量要求的前提下，技能会选择预估总成本最低的方案，估算时会计入缓存、任务交接、复核和重试。

启用技能后，表中的两个成本列分别对应每个示例的两种备选方案。这些示例可以复现，使用同一对模型，采用相同的任务交接假设。技能在每个示例中只会选择一种方案。

| 示例 | 仅使用主模型 | 使用代理 | 技能选择的方案 |
| --- | ---: | ---: | --- |
| 修改按钮文案 | **0.2600** | 0.9972 | 由主对话直接修改 |
| 从大量测试报告中提取证据 | 11.3900 | **5.8169** | 将提取工作交给代理 |

这些示例展示了任务分配成本模型的计算结果。表中单位为 **Codex Standard 积分**，数值按 2026-12-25 的[随附费率](task-orchestrator/scripts/standard.json)模拟得出。实际的令牌用量、结果质量、账号限额和费用可能不同。计算器会模拟缓存未命中的情况，实际能否命中取决于缓存。[复现两项估算](EXAMPLES.md)，或查阅[当前费率](https://learn.chatgpt.com/docs/pricing)。

## 安装和使用选项

例如，在已安装的技能目录中运行以下命令，即可使用 Adaptive 模式，并启用自动更新和本地统计。

```sh
python -I -B scripts/orchestrate.py configure --mode adaptive --updates auto --statistics on
```

- **手动安装时默认提供更新通知。** 用 `--updates auto` 启用自动更新后，技能会在准备下一项多步骤任务时检查更新，按 UTC 每天最多检查一次。自动更新只应用经过验证的兼容版本，并保护本地修改。用 `--updates manual` 可自行管理更新。
- 手动安装时，**本地统计**默认关闭。用 `--statistics on` 可在本机保存汇总统计，保存内容不包含提示词或标识符。
- **跳过配置修改。** 使用 `--no-global-rule`。如需移除安装程序添加的规则，请使用 `--remove-rule` 运行安装程序。技能会继续保留。
- **离线安装。** 使用 `--core-only` 可跳过可选的文件读取库。默认仍会添加配置规则，可另行选择跳过。
- **使用内置技能安装器。** 只需复制[技能文件夹](task-orchestrator)。如果要单独添加配置规则，请按[启用步骤](INSTALL.md#skill-only)操作。
- **减少数据传输。** 文档搜索和表格汇总都在本地运行。查询费率时不会发送任务内容。Codex 仍会根据你的账号设置处理提示词和你共享的摘录。聊天审计仅在你提出请求时运行。

[安装与卸载](INSTALL.md) · [本地工具](task-orchestrator/references/tools.md) · [核验清单](task-orchestrator/references/checks.md) · [离线测试](https://github.com/RTDF8/task-orchestrator/tree/main/tests)

## 许可证

[BSD Zero Clause (0BSD)](LICENSE) · 你可以出于任何目的使用、修改和分发本项目，包括商业用途，无需署名。第三方依赖项仍适用各自的许可证。
