# B · Lift 抓取实验（2026-12-02）

作者：B（Codex 辅助实现）。独立自动复核已完成；另一位组员的跨机复核待签。

冻结源码：[8591713](https://github.com/LeafSeek/embodied-so101-track1/commit/859171354785e7d268b50add2fb74bdb85795e77)。Windows 11，Python 3.12.14，MuJoCo 3.17.0，NumPy 2.5.5，Gymnasium 1.4.0，依赖遵循原 `uv.lock`。本次改动仅在 `tasks/lift/`，公共场景、物理参数、初态分布及成功判据沿用 main。

## 方法与结果

先用阻尼最小二乘 IK 对准红块，以实际关节姿态为锚点，执行两段转腕、内收轨迹。IK 预抓取与下降后在第 170 步切换，后两段分别为 37、70 步。参数搜索只使用开发 seed 0：随机种子 82 的第四个候选通过独立 reset＋完整动作重放。`search-result.json` 复现原始候选；随后仅用开发种子 0–19 选择末段 0.95 内收及 0.025 rad 额外闭爪，精确顺序与全部比较见 `tail-refinement.json`。

| 评测 | 种子 / 配置 | 成功 / 尝试 | 记录 |
|---|---|---:|---|
| 专家开发 | 0–19 | 20/20 | [JSON](expert-development.json) |
| 专家统一验收 | 1000–1019 | 20/20 | [JSON](expert-evaluation.json) |
| 冻结后最终评测 | 2000–2019 | 20/20 | [JSON](expert-final.json) |
| 额外随机验证 | 3000–3499 | 500/500 | [全部回合](stress.json) |
| 额外边界验证 | 合法初始区 5×5 网格，单独统计 | 25/25 | [配置及回合](stress.json) |
| 保持姿态对照 | 1000–1019 | 0/20 | [JSON](hold.json) |
| A 的 ridge 视觉基线复现 | 1000–1019 | 0/20 | [JSON](ridge-reproduction.json) |
| 固定垂直抬升消融 | 1000–1019 | 0/20 | [JSON](vertical-ablation.json) |

成功逐回合同时检查双侧夹爪实际接触与旋转方块最低点 ≥0.05 m；每回合上限 300 步。统一验收在 240–242 步结束，通用 `project.evaluate` 与轨迹记录器的种子、步数和成功标记逐项相同。原场景的空中无接触、单侧接触、低高度及旋转方块反例均被测试拒绝。

开发集微调使最短连续有效夹持由 9 帧变为 26 帧，平均有效帧由 35.15 变为 39.55，峰值关节速度由 1.8690 降为 1.7756 rad/s，末段终点退出关节限位。额外 4000–4024 的延长运行诊断为 25/25 完成举升，连续有效 8–45 帧；第 300 步仍保持夹持为 0/25。下游任务应在举升完成后接管控制，长期静止保持仍是后续工作；完整结果见 [持续夹持诊断](holding-diagnostic.json)。

## 复现

在仓库根目录执行；重跑文件写入 `runs/`。

```sh
uv sync --locked
uv run --locked python -m project.check --vision
uv run --locked python -m unittest discover -s tests
uv run --locked python -m unittest tasks.lift.test_expert
uv run --locked python -m project.evaluate --task lift --policy tasks.lift.expert:act --seed 1000 --episodes 20 --out runs/lift-expert.json
uv run --locked python -m tasks.lift.record --seed 1000 --episodes 20 --out runs/lift-traces.json --frames
uv run --locked python -m tasks.lift.record --replay tasks/lift/results/expert-evaluation-seed1000.npz
uv run --locked python -m tasks.lift.search --out runs/lift-search.json
uv run --locked python -m tasks.lift.record --policy vertical_act --seed 1000 --episodes 20 --out runs/lift-vertical.json
```

最终源码输出见 [validation-final.log](validation-final.log)，完整初次验证及视觉对照输出见 [validation.log](validation.log)，仅含已跟踪文件的干净源码检出复测见 [clean-checkout.log](clean-checkout.log)。14 项单元测试、三任务 RGB 与动作接口检查均通过。专家轨迹 NPZ 不依赖 pickle，含每步动作、qpos、qvel、时间、双侧接触和最低点，重放通过 `reset`＋`step`，状态最大绝对误差为 0。文件校验值及源码对应关系见 [manifest.json](manifest.json)。额外验证的运行头提交早于发布提交，其记录的源码 SHA-256 与冻结源码相同；双臂隔离修复还通过了 [20 条单臂完整轨迹的逐点一致性检查](default-lift-equivalence.json)。

额外诊断源码保存在 [diagnostic-sources.zip](diagnostic-sources.zip)，解压到仓库根目录后可运行 `uv run --locked python -m runs.stress_final` 或 `uv run --locked python -m runs.sustained_final`；微调比较的完整源码及原始结果嵌在 `tail-refinement.json`。

## 成功与失败画面

统一验收 seed 1000 的真实成功帧，侧视图显示离桌高度：

![成功侧视图](expert-evaluation-seed1000-success-side.png)

同一初态、固定垂直抬升消融的失败帧，属于失败对照：

![垂直抬升失败对照](vertical-ablation-seed1000-failure-side.png)

两条最小轨迹分别为 [成功 NPZ](expert-evaluation-seed1000.npz) 与 [失败 NPZ](vertical-ablation-seed1000.npz)。接触力审计通过实际动作重放取得，见 [成功接触](contacts-success.json) 和 [垂直对照接触](contacts-vertical.json)。本轮最终专家无失败回合；失败按接触丢失、高度不足、不可达、夹空保留记录，绝不丢弃尝试。

## 给 C/D 的接口交接

`GraspIK(env, side=...)` 使用独立 `MjData`，不会改动物理现场。`LiftExpert(env, side="left", cube="green")` 可在回合中途创建，以创建时刻为阶段原点；`controller.action(env)` 返回模型顺序的完整关节目标并保留另一臂目标。每次 reset 后重新创建控制器。Stack/Sort 的放置、协调和任务成功率由各自任务继续验证；本轮结果为可读取物体真值的仿真专家。下一位接手者：C/D 复用抓取模块，A 复核 Windows 复现和接口记录；组员签署跨机复核后再记入贡献表。
