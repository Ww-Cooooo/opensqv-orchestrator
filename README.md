# OpenSQV Orchestrator

**多智能体协同开发与交叉验证框架**

[English](README.en.md) · [安装测试版](https://github.com/Ww-Cooooo/opensqv-orchestrator/releases/tag/v0.1.0-beta.4) · [协作指引](skills/opensqv-orchestrator/SKILL.md) · [MIT 许可](LICENSE)

让一个 AI 写下它准备怎样证明程序有错，再让它看到另一个 AI 的实现。双方据此开发、交换审查，并在修复后用同样的输入复测交付版本。

OpenSQV Orchestrator 是一套可安装的 Agent Skill。它帮助作者组织这些工作，模型调用和访问隔离由宿主或作者提供。框架不绑定模型厂商，也不需要常驻服务。

## 开始使用

从预发行版下载 `opensqv-orchestrator-v0.1.0-beta.4.zip`，或取本仓库的 [skills/opensqv-orchestrator](skills/opensqv-orchestrator/) 整个目录。解压后，将包含 `SKILL.md` 的 `opensqv-orchestrator` 文件夹放入宿主的技能目录。保留其中的 `references` 和 `scripts`。刷新技能或新开会话，按名称调用。

**首次设置**可以在本地 Codex 里直接说：

> 用 $opensqv-orchestrator 帮我配置协作。我有 Gemini 会员，平时只用网页，不想额外花钱。

首次配置会先问你还能用哪些 AI，已有搭档就继续用。只有网页或直连不通时，可以从对话里复制题面，自己贴到网页，再带回答案。只想在本地做也可以。

想下次继续用同一个搭档，可以说“帮我记住这个项目用反重力的 Gemini 4 Neon 中档”。只有明确要求才在仓库外保存偏好，随时可查、改、清除。保存不会授权外发。直连时保留原版脚本与校验文件，自动定位只查 `PATH`。

在 Codex 中，可将技能文件夹放在 `~/.agents/skills/` 下。新会话里点名使用。安装本身不会扫描账号、发起调用或启用公约。对话和网页交接无需 Python。可选的本机工具需要 Python 3.10+。直接连接支持已核对的官方 Antigravity CLI 及个人方案的 Gemini 额度。其他厂商可使用已获准的宿主通道或网页交接。

[首次使用与恢复](skills/opensqv-orchestrator/references/setup.md) · [检查、试用和清除设置](skills/opensqv-orchestrator/references/connection.md)

**日常协作**可以从一个实际问题开始。

> 用 OpenSQV Orchestrator 帮我检查色板导出功能。请从用户的角度找一个现有测试可能漏掉的情况，实际运行，说明验证了哪个版本。

**采用公约的新项目**可以在开工时明确约定。

> 这个插件按开源作品质量验证公约开发。请使用 OpenSQV Orchestrator，先让另一方只看业务约定，保存自己的示例和预期。分工开发、互审改动，交付前复测并列出未完成的检查。

| 使用场景 | 实际分工 |
| --- | --- |
| 明确且低风险的日常改动 | 可以由一方完成并验证 |
| 重要设计或关键行为 | 分别理解原始需求，安排未参与相应成果主创的一方验证 |
| [公约协作](skills/opensqv-orchestrator/references/covenant.md) | 新开发由 2–3 个 AI 实际参与。先隔离出题，后交换实现与测试。互审后再次改动时，复核最终版本受影响的部分 |

当宿主无法调度多个模型时，可按[人工交接说明](skills/opensqv-orchestrator/references/handoff.md)传递题面。只有一个 AI 时可以自测，应明确记录协作尚未完成。不同窗口仍可能共享文件，访问边界无法确认时要说明。

## 跑一个能失败的例子

色板中的 `alpha=0` 表示完全透明，只有缺少字段时才应取 255。这个[合成练习](examples/palette/brief.md)给出了两份实现和同一组检查。用 Python 3.10 或更新版本，在仓库根目录运行以下命令，无需安装依赖。

```sh
python -B examples/palette/check.py
```

错误对照把 0 改成了 255，`transparent` 这一题应该失败。正确实现应该全部通过。只有两件事都成立，练习才返回 0。若要练习独立出题，先只交付题面，保留出题者的判断后再开放示例代码。

## 核对实际交付版本

可选的[文件核对工具](skills/opensqv-orchestrator/references/review-set.md)为指定文件保存 SHA-256。下面的命令在当前目录新建一份清单，随后核对实现和测试。请独立保存原清单，后续评审使用新的文件名。

```sh
python -B skills/opensqv-orchestrator/scripts/review_set.py freeze review.json code=examples/palette/palette.py cases=examples/palette/check.py
python -B skills/opensqv-orchestrator/scripts/review_set.py check review.json code=examples/palette/palette.py cases=examples/palette/check.py
```

`MATCH` 只说明所列文件内容一致。它无法证明其他文件没有改动，也无法证明测试运行过、出题过程独立或作品已经获得认证。分工记录、行为实测和独立复验各有自己的证据。

## 测试与反馈

```sh
python -B -m unittest discover -s tests -v
```

自动测试在本地运行，不调用付费模型。另做连接试用时，需先确认授权和计费。色板练习只验证这一次的题目和回执，未验证项目代码、模型身份或访问隔离。

欢迎提交能重现问题的最小合成示例，注明版本、操作、预期和实际结果。请移除项目私密数据、凭据、个人信息和原始对话。
