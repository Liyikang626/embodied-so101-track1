# C · Stack 与稳定性分析

**你负责的结果** 是右臂把红块放在绿块中央，松爪后保持稳定。两块起于右区。目录 tasks/stack/ 由你维护。可以用人工设置的测试姿态验证计分器，同时从头实现完整轨迹。

```sh
uv run --locked python -m project.evaluate --task stack --seed 0 --episodes 2
uv run --locked python -m project.evaluate --task stack --policy tasks.stack.expert:act --seed 1000 --episodes 20 --out runs/stack-expert.json
```

当前 main 已含 A 的校准适配器。初次开发可运行 `git switch -c stack/expert`，从已有环境开始写本任务的专家；先独立用 `uv run --locked python -m project.evaluate --task stack --visual-policy ridge --seed 1000 --episodes 1` 验证公共视觉链路。新视觉策略用 `--visual-policy tasks.stack.policy:Policy`；参数协议见 [交接页](../platform/local.md)。

第一条现在可运行。第二条验收你新增的 expert.py。先为对齐叠放、横向偏移、红块悬空、绿块未落桌和夹爪未释放各做一个判例。实现抓红 → 抬高 → 在绿块正上方对准 → 缓慢下降 → 张爪撤离 → 等待稳定；记录 xy 偏差、接触和连续稳定步数。B 的抓取函数可后接，先用已知放置姿态调试后半段。

**12/3–9 首个 PR** 提交判例、完整专家、至少一份轨迹、20 个种子的原始结果和一个误差随时间图。目标 >10/20。报告至少区分抓取失败、落点偏差、撤离时碰倒，以明确下一轮改什么。

**12/10–16** 与 A 对接视觉策略，固定种子比较专家/视觉成功数，并对放置偏移或观察噪声做灵敏度实验。真机时负责 Stack 的实际事件记录与失败视频。自定义方向由你设计对照：同一起点、相同指令比较固定顺序与重规划，统计成功率、步数、碰撞率，给 D 一份可直接运行的评测配置。

## 专家实现与复现

`tasks/stack/expert.py:act` 已实现右臂 Stack 特权专家（抓红 → 腕滚对齐位移方向 → 挤压 → 短促抬升 → 速率斜坡平移至绿块上方 → 静置 → 缓降 → 释放撤离）。方法、复现命令、逐种子结果、失败分类与下一步见 [实验记录](results/README.md)。

- 统一验收命令：`uv run --locked python -m project.evaluate --task stack --policy tasks.stack.expert:act --seed 1000 --episodes 20 --out runs/stack-expert.json`
- 实测：开发 0–19 为 16/20，统一验收 1000–1019 为 15/20，额外 2000–2019 为 14/20（合计 45/60）；超过 >10/20 的课程门槛。超参数在 0–15/16–19 与 1000–1019 上选择、2000–2019 末期用于确认落点补偿，因此 15/20 偏乐观，留出复测（3000–3019）尚未做。
- 已知局限：夹爪垫面成 V 形楔角，方块仅被顶部两棱夹住，悬空约 25 步后可能滑脱；平移中失手 7 例、释放后偏移超 6 mm 5 例、滑落 3 例（三个种子集合合计 15 例失败）。
- 专家会临时改写 `tasks.lift.expert` 的 reorient 常量（仅 `wrist_roll` 偏移与时长），接管时在 `finally` 中恢复原值；不修改任何公共文件，物理状态只经 `env.step` 改变。
