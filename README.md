# 具身人工智能 · Track 1 · LeRobot SO-101

四人共享一个 MuJoCo 桌面场景和一套评测口径。Lift、Stack 用右臂，Sort 用双臂。中期报告给出三个任务的全状态专家、RGB 控制器和 ridge 基线在同一批仿真布局上的表现，并单列课程真机示范上的离线误差。

**中期提交**　下载一页英文 PDF，提交至网络学堂「Project Midterm Report」。报告按约定使用 A/B/C/D，包含选题与分工、已实现方法、初步结果和剩余工作时间表。课程截止时间为北京时间 2026 年 12 月 2 日 23:59。[中期报告 PDF](reports/midterm.pdf) · [课程要求](docs/course.md)

**12/30 课堂展示**　幻灯片（内嵌仿真视频与中文讲稿）、实验图表、相关工作草稿与复现记录见 [presentation/README.md](presentation/README.md)。展示材料基于中期结果和 12/30 本机复现；真机尝试仍为 0 次。

## 从新机器开工

先安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)，克隆课程仓库。在仓库根目录运行以下命令。仿真和已训练的模型都随仓库提供，首次同步需要联网，日常开发无需 GPU、数据集或机械臂。

```sh
git clone https://github.com/Liyikang626/embodied-so101-track1.git
cd embodied-so101-track1
uv sync --locked
uv run --locked python -m project.check
```

最后应看到三个任务分别输出 `(1, 6)`、`(1, 6)`、`(1, 12)`，以及 `OK`。环境使用 Python 3.12；依赖由 uv.lock 锁定。已在 Apple Silicon Mac 实测。Linux、Windows 使用相同命令，首次运行请把系统与验收输出贴到自己的 PR。

## 公共接口已就绪

B、C、D 从最新 main 新建各自分支。专家继续使用 `act(env, observation)`。视觉策略通过 `get_action(observation)` 只接收 RGB、指令与关节状态。下列示例用已附的 ridge 权重完成一次端到端验证；将 lift 换为 stack 或 sort 即可运行相应任务。日常专家开发只需上面的基础检查。

```sh
uv run --locked python -m project.check --vision
uv run --locked python -m project.evaluate --task lift --visual-policy ridge --seed 1000 --episodes 1
```

相机渲染需要可用的 OpenGL 后端。在无显示器的 Linux 上，有 EGL 驱动时可为视觉命令设置 `MUJOCO_GL=egl`。关节顺序、可调用的转换函数、如何接自己的策略，以及实机待确认项见 [A 的接口交接](tasks/platform/local.md)。

## 领任务

| 成员 | 负责到什么程度 | 从这里开始 |
|---|---|---|
| A（你） | 公用环境、数据与真机接口、统一评测、集成；让队友独立复现 | [A 的任务卡](tasks/platform.md) |
| B | Lift 从抓取到举升；产出轨迹、策略评测，同时负责抓取方法文献 | [B 的任务卡](tasks/lift/README.md) |
| C | Stack 从抓取到稳定放置；产出轨迹、误差分析，负责自定义任务消融设计 | [C 的任务卡](tasks/stack/README.md) |
| D | Sort 从双臂协调到分色归位；产出轨迹、策略评测和自定义场景原型 | [D 的任务卡](tasks/sort/README.md) |

把这句发给自己的 agent 即可启动：**「我是成员 B（替换为自己的字母）。读 AGENTS.md 和我的任务卡，从第一个可执行步骤开始，跑验收，提交我负责的代码和实验记录。」** A/B/C/D 在 PDF 中的顺序和此表一致。

## 复现中期报告

在仓库根目录运行下面的命令即可重新生成 `reports/midterm.pdf`。生成器读取已归档的每项离线结果，以及 60 个任务布局上三种策略的逐回合成败和步数。每项使用种子 1000–1019，全部尝试都计入分母。[初步仿真记录](results/midterm-simulation.csv)

```sh
uv run --locked python scripts/report.py
```

默认署名为 A/B/C/D。`--members` 接受按 A、B、C、D 顺序排列的四个名字，`--out` 可指定另一份 PDF 的位置。

### 重新拟合课程示范基线

如需从原始示范重新拟合 ridge，可使用以下独立流程。数据准备脚本会下载并校验约 830 MiB 的课程归档，已有归档时可传入 `--zip 路径`。拟合输出位于 `runs/`。

```sh
uv run --locked python scripts/prepare_data.py
uv run --locked python -m project.baseline
```

| 测量 | Lift | Stack | Sort |
|---|---:|---:|---:|
| 真机示范训练 / 测试条数 | 40 / 10 | 80 / 20 | 80 / 20 |
| 保持姿态，离线 MAE ↓ | 2.988 | 2.589 | 2.926 |
| 仅本体状态，离线 MAE ↓ | **1.943** | 2.002 | 2.440 |
| 本体状态 + 正面 RGB，离线 MAE ↓ | 1.955 | **1.931** | **2.405** |
| 保持姿态，仿真成功次数 / 尝试次数 | 0/5 | 0/5 | 0/5 |
| 视觉 ridge，仿真成功次数 / 尝试次数 | 0/20 | 0/20 | 0/20 |
| 全状态专家，仿真成功次数 / 尝试次数 | 20/20 | 18/20 | 19/20 |
| 几何 RGB 控制，仿真成功次数 / 尝试次数 | 20/20 | 19/20 | 19/20 |

离线 MAE 以课程原始关节单位衡量记录动作的拟合误差。截至中期，组内实体机器人尝试为 0 次。原始逐任务结果保留了测试 episode、采样数和回归配置。[离线结果](results) · [ridge 闭环结果](results/platform) · [基线权重](checkpoints) · [仿真接口约定](docs/interfaces.md)

## 12/30 复现状态与新增实现

以下结果均为 12/30 在本仓库重新实现并用 `project.evaluate` 在统一种子（seeds 1000–1019，20 回合，全部尝试计入）实测，JSON 存于各任务目录。与中期 CSV 中的旧数字不一致之处以这里为准：中期报告保留为历史记录，其中 Stack/Sort 专家与几何 RGB 控制器的实现不在仓库快照内，未能复现其旧数字。

| 任务 | 全状态专家（本次实现） | 几何 RGB 可部署策略（只读 RGB + 关节状态 + prompt） | ridge（既有基线） |
|---|---:|---:|---:|
| Lift | 20/20（`tasks/lift/expert.py`，任务卡原有） | **20/20**（`tasks/lift/policy.py`） | 0/20 |
| Stack | **15/20**（`tasks/stack/expert.py`；开发 0–19 为 16/20，额外 2000–2019 为 14/20） | **2/20**（`tasks/stack/policy.py`） | 0/20 |
| Sort | **8/20**（`tasks/sort/expert.py`，闭爪桌面推入而非抓取放置；附双臂参与证据） | **2/20**（`tasks/sort/policy.py`） | 0/20 |

- 实验记录：[tasks/stack/results/README.md](tasks/stack/results/README.md) · [tasks/sort/README.md](tasks/sort/README.md) · [tasks/vision/README.md](tasks/vision/README.md)
- 自定义方向（障碍 + 两种颜色映射指令的双臂分拣，`tasks/custom/`）：冻结种子 2000–2021 上 11 种障碍布局 × 2 指令 = 22 回合/方法，按指令 A* 重规划 `replan` **9/22（40.9%）**、正确映射直线 `aware_straight` 2/22（9.1%）、固定顺序 `fixed_order` 1/22（4.5%）。见 [tasks/custom/README.md](tasks/custom/README.md)。
- 相关工作综述草稿：[docs/related-work.md](docs/related-work.md)。课堂展示材料：[presentation/README.md](presentation/README.md)。
- 真机仍为 0 次尝试（本学期不做）；期末报告与完整 ZIP 尚未完成。
