# 课堂展示材料 · 2026-12-30

针对课程 12/30 课堂展示（10 分：动机、相关工作、装置与方法、实验图表、机器人或仿真视频、优缺点及改进、团队贡献）准备的全套材料。幻灯片为英文，讲稿（speaker notes）为中文，并已写入 `slides.pptx` 每页的备注栏。

## 交付内容

| 文件 | 说明 |
|---|---|
| `slides.pptx` | 15 页 16:9 幻灯片，内嵌两段 MP4 仿真视频（点击播放），每页含中文备注 |
| `slides.pdf` | PowerPoint 导出的 PDF 预览（视频位置显示封面帧） |
| `speaker-notes.md` | 中文逐页讲稿与时间轴（约 13 分钟 + 提问） |
| `related-work.md` | 相关工作综述草稿：方法 / 输入 / 监督 / 指标 / 局限 / 与本组关系（对应课程 2 分的自定义方向综述，B 为署名主笔） |
| `video/lift_expert_seed1000.mp4` | Lift 特权专家 seed 1000 的三视角仿真视频（11.7 s，0.5× 慢放，含实时高度曲线） |
| `video/lift_expert_vs_ridge_seed1000.mp4` | 同一起点、同一 seed 下专家 vs RGB ridge 对比视频（6.0 s） |
| `video/lift_expert_poster.png`、`video/lift_compare_poster.png` | 视频封面帧（视频末帧） |
| `figures/fig_results.png` | 离线 MAE 与闭环成功数双面板图 |
| `figures/fig_pipeline.png` | 评测流水线示意图 |
| `figures/scene_lift.png`、`scene_stack.png`、`scene_sort.png` | 三个任务 seed 1000 初始状态俯视图 |
| `figures/sim_vs_real_lift_front.png`、`calib_pose.png` | 来自仓库 `results/platform/views.jpg` 的裁剪（录制/仿真正面对照、标定叠加） |
| `reproduction/` | 本机复现日志（`reproduction.log`）及 live 评测 JSON（Lift 专家 20/20、ridge 三任务 seed 1000 均 0/1） |
| `scripts/` | 一键重建脚本：`make_videos.py`、`make_figures.py`、`make_slides.py`、`export_pdf.ps1` |
| `preview/` | 由 PowerPoint 导出的逐页 PNG，便于快速检查版面 |

## 幻灯片结构（15 页）

1. 封面（标题、作者、日期）
2. 动机（真机只见 RGB + 关节 + 指令；问题；自定义方向；核心结果预览）
3. 相关工作（三条技术线对照表 + 本组定位）
4. 装置与仿真台（SO-101、标定、相机；录制 vs 仿真对照图）
5. 三个任务与成功判据（截图 + 判据 + 统一评测）
6. 统一评测协议（流水线图 + 三个原则）
7. 三类策略（特权专家 / 几何 RGB 控制器 / ridge 基线）
8. 结果图表（离线 MAE vs 闭环成功）
9. 完整结果表（与 NeurIPS 版中期报告数字一致）
10. 仿真视频：Lift 专家 seed 1000（内嵌视频）
11. 对比视频：同起点专家 vs ridge（内嵌视频；附 Stack/Sort 失败案例说明）
12. 优缺点（诚实列出仿真假设、0 次真机、0/60 ridge、长时间保持限制等）
13. 改进方向与 1/6 前的时间表
14. 团队贡献（A/B/C/D 姓名、职责、记录）
15. 三点总结 + 致谢/提问

## 如何重建

所有脚本都在仓库根目录下用 uv 环境运行（不改动 `uv.lock`）。本目录已同步到仓库的 `presentation/`，在仓库根目录执行：

```sh
uv run --locked python presentation/scripts/make_videos.py          # 两段视频 + 封面帧（约 4–5 分钟）
uv run --locked --with matplotlib python presentation/scripts/make_figures.py  # 图表与静态截图
uv run --locked --with python-pptx python presentation/scripts/make_slides.py  # slides.pptx + speaker-notes.md
powershell -File presentation\scripts\export_pdf.ps1               # slides.pdf + preview PNG（需要本机 PowerPoint）
```

（若在项目外层的 `presentation/` 运行，把 `presentation/scripts/...` 换成 `../presentation/scripts/...` 即可，脚本会自动定位仓库根目录；只重建某一项可加 `--only expert|compare|all`。）

## 数据与事实来源

- 所有实验数字取自仓库：`results/*.json`、`results/midterm-simulation.csv`、`tasks/lift/results/` 与 README 对照表；没有改动任何数字。
- 两段视频为本机真实仿真渲染（MuJoCo 3.17.0，仓库锁定依赖，Windows 11 / Python 3.12）：专家与 ridge 均从 `Bench.reset(seed=1000)` 开始，逐控制步推进物理后渲染，慢放 0.5×（25 fps）。视频复算的每一步都由二次仿真断言与第一次一致（高度差 < 1e-9）。
- 本机复现结果（`reproduction/reproduction.log`）：`project.check --vision` 通过；单元测试 4 + Lift 10 项全部通过；Lift 专家 seeds 1000–1019 为 **20/20**；ridge 三个任务 seed 1000 均为 0/1（300 步超时）。
- 诚实标注：本仓库快照中只有 Lift 专家与 ridge 策略的代码；Stack/Sort 的专家与几何 RGB 控制器结果取自 `results/midterm-simulation.csv` 与中期报告，其实现不在本快照内。幻灯片中明确写了 "simulation only · no physical trials yet"。

## 展示之后仍待完成（不属于今天展示前的工作）

- 真机时段：确认零位/转向与相机安装，记录全部尝试与视频；
- 自定义任务（障碍 + 两种颜色映射指令）实现与评测（固定顺序 vs 按指令重规划）；
- 学习型 RGB 策略（动作分块/扩散/ACT 等）与更多随机化实验；
- 2027-01-06 前提交期末报告与完整 ZIP（源码、报告、权重、配置、资产、运行说明），不接受迟交。
