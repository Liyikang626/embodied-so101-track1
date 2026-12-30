# 课堂展示材料 · 2026-12-30

针对课程 12/30 课堂展示（10 分：动机、相关工作、装置与方法、实验图表、机器人或仿真视频、优缺点及改进、团队贡献）准备的全套材料。幻灯片为英文，讲稿（speaker notes）为中文，并已写入 `slides.pptx` 每页的备注栏。

## 交付内容

| 文件 | 说明 |
|---|---|
| `slides.pptx` | 16 页 16:9 幻灯片（已更新为 12/30 新实现结果），内嵌两段 MP4 仿真视频（点击播放），每页含中文备注与讲者标注 |
| `slides.pdf` | PowerPoint 导出的 PDF 预览（视频位置显示封面帧） |
| `speaker-notes.md` | 中文逐页讲稿与时间轴（约 13.5 分钟 + 提问，每页标讲者） |
| `division-of-labor.md` | 三人分工方案（D 缺席）：讲者分工、会前时间表、各人准备清单、Q&A 速查 |
| `related-work.md` | 相关工作综述草稿：方法 / 输入 / 监督 / 指标 / 局限 / 与本组关系（对应课程 2 分的自定义方向综述，B 为署名主笔） |
| `video/lift_expert_seed1000.mp4` | Lift 特权专家 seed 1000 的三视角仿真视频（11.7 s，0.5× 慢放，含实时高度曲线） |
| `video/lift_expert_vs_ridge_seed1000.mp4` | 同一起点、同一 seed 下专家 vs RGB ridge 对比视频（6.0 s） |
| `video/lift_expert_poster.png`、`video/lift_compare_poster.png` | 视频封面帧（视频末帧） |
| `figures/fig_results.png` | 离线 MAE 与闭环成功数双面板图（闭环数已更新为 12/30 实测：专家 20/15/8、RGB 20/2/2、ridge 0/0/0） |
| `figures/fig_pipeline.png` | 评测流水线示意图 |
| `figures/scene_lift.png`、`scene_stack.png`、`scene_sort.png` | 三个任务 seed 1000 初始状态俯视图 |
| `figures/sim_vs_real_lift_front.png`、`calib_pose.png` | 来自仓库 `results/platform/views.jpg` 的裁剪（录制/仿真正面对照、标定叠加） |
| `figures/custom_routes_schematic.png`、`custom_scene_overhead.png` | 自定义障碍 + 指令任务的 A* 绕障路径示意与场景俯视（来自 `tasks/custom/results/`） |
| `reproduction/` | 本机复现日志（`reproduction.log`）及 live 评测 JSON（Lift 专家 20/20、ridge 三任务 seed 1000 均 0/1） |
| `scripts/` | 一键重建脚本：`make_videos.py`、`make_figures.py`、`make_slides.py`、`export_pdf.ps1` |
| `preview/` | 由 PowerPoint 导出的逐页 PNG，便于快速检查版面 |

## 幻灯片结构（16 页）

1. 封面（标题、作者、日期）
2. 动机（真机只见 RGB + 关节 + 指令；问题；自定义方向已评测；12/30 核心结果预览 43/60、24/60、0/60）
3. 相关工作（三条技术线对照表 + 本组定位）
4. 装置与仿真台（SO-101、标定、相机；录制 vs 仿真对照图）
5. 三个任务与成功判据（截图 + 判据 + 统一评测）
6. 统一评测协议（流水线图 + 三个原则）
7. 三类策略（特权专家 / 几何 RGB 控制器 / ridge 基线；更新为 12/30 实现细节）
8. 结果图表（离线 MAE vs 闭环成功；12/30 实测：专家 43/60、几何 RGB 24/60、ridge 0/60；注明中期旧数字未能复现）
9. 完整结果表（12/30 实测：专家 20/15/8、RGB 20/2/2、ridge 0/0/0）
10. 自定义方向：障碍 + 双指令分拣结果（replan 9/22 · 40.9% vs aware_straight 2/22 vs fixed_order 1/22；A* 路径示意）
11. 仿真视频：Lift 专家 seed 1000（内嵌视频）
12. 对比视频：同起点专家 vs ridge（内嵌视频；附 Stack seed 1010 / Sort seed 1002 新失败说明）
13. 优缺点（诚实列出抓取保持瓶颈、中期数字未复现、RGB Stack/Sort 2/20、Sort 推入、仅仿真等）
14. 改进方向与 1/6 前的时间表（本学期不做真机）
15. 团队贡献（A/B/C/D 姓名、职责、记录；注明 D 今天缺席、由 C 代讲）
16. 三点总结 + 致谢/提问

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

- 幻灯片中的闭环结果已全部更新为 12/30 在仓库内的可复现实现（统一 seeds 1000–1019、每任务 20 回合、全部尝试计入）：专家 Lift 20/20、Stack 15/20、Sort 8/20（共 43/60）；几何 RGB 策略 Lift 20/20、Stack 2/20、Sort 2/20（共 24/60）；ridge 0/60；自定义任务冻结种子 2000–2021 上 replan 9/22（40.9%）vs aware_straight 2/22（9.1%）vs fixed_order 1/22（4.5%）。结果 JSON 在 `repo/results/vision/`、`repo/results/midterm-simulation.csv`（仅离线 MAE 仍沿用）以及各 `repo/tasks/*/README.md` / `results/`。
- 离线 MAE 仍来自仓库 `results/{lift,stack,sort}.json`；没有改动任何数字。
- **诚实标注**：中期 CSV 与中期报告中的旧数字（全状态专家 57/60、几何 RGB 58/60）对应的实现不在仓库快照内，12/30 无法复现；幻灯片第 2、8、9、13 页均明确写出了这一差异。
- 两段视频为本机真实仿真渲染（MuJoCo 3.17.0，仓库锁定依赖，Windows 11 / Python 3.12）：专家与 ridge 均从 `Bench.reset(seed=1000)` 开始，逐控制步推进物理后渲染，慢放 0.5×（25 fps）。视频复算的每一步都由二次仿真断言与第一次一致（高度差 < 1e-9）。
- 本机复现（`reproduction/reproduction.log`）：`project.check --vision` 通过；单元测试 4 + Lift 10 项全部通过；Lift 专家 seeds 1000–1019 为 **20/20**；ridge 三个任务 seed 1000 均为 0/1（300 步超时）。12/30 各新增实现在 `repo/README.md` 的「12/30 复现状态与新增实现」一节有对照表。

## 展示之后仍待完成（不属于今天展示前的工作）

- 抓取保持：楔形夹爪稳定携带约 25–35 步是所有任务的共同瓶颈（改进方向）；
- 更强策略：动作分块/扩散/ACT 等学习型 RGB 策略 + 腕相机；更多随机化与留出种子（如 3000–3019）；
- 自定义任务：解决交叉布局干涉、提升在线重规划效果，降低臂–墙接触；
- 真机按本学期决定不做；
- 2027-01-06 前提交期末报告与完整 ZIP（源码、报告、权重、配置、资产、运行说明），不接受迟交。
