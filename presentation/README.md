# SO-101 五分钟课堂展示 · 2026 年 12 月 30 日

使用 [9 页 PowerPoint](slides.pptx) 和[中文讲稿](speaker-notes.md)。主讲约 4 分 30 秒，含两段内嵌视频，留 30 秒机动。讲稿已同步到备注。若到第 5 页时超过 2 分 30 秒，可跳过第一段，直接在第 6 页播放对照视频。

[备用 PDF](slides.pdf) 在视频位置显示静态封面。9 页放映版使用白底黑字和 Arial 字体，PDF 和预览使用 Liberation Sans。答疑可用 [16 页完整版](full/slides.pptx)、[完整讲稿](full/speaker-notes.md) 和[完整 PDF](full/slides.pdf)。

| 页码 | 时间 | 内容 |
|---|---|---|
| 1–3 | 0:00–1:25 | 问题、装置和任务、三种控制方法与相关工作 |
| 4 | 1:25–2:10 | 离线误差与仿真成功率 |
| 5–6 | 2:10–2:55 | 点击播放 [Lift 举升](video/lift_expert_seed1000.mp4) 和 [专家与岭回归对照](video/lift_expert_vs_ridge_seed1000.mp4) |
| 7 | 2:55–3:45 | 指令、绕障路线与三种方法的结果 |
| 8–9 | 3:45–4:30 | 团队贡献、持续夹持的局限和下一步 |

## 数字来源

[本次复测](reproduction/mac-564fe3e/) 使用版本 564fe3e，macOS 26.6 arm64，Python 3.12.16，MuJoCo 3.17.0。专家和几何 RGB 在种子 1000–1019 上重跑，每个任务 20 次，300 步超时算失败。部分布局参与开发。真机尝试 0 次。课程真机示范用于离线训练，三项重训的 offline MAE 和权重均与仓库记录一致。岭回归闭环使用 [原归档](../results/platform/)，本次未重跑。

| 任务 | 全状态专家 | 几何 RGB | 岭回归 |
|---|---:|---:|---:|
| Lift | 20/20 | 20/20 | 0/20 |
| Stack | 15/20 | 1/20 | 0/20 |
| Sort | 9/20（推块） | 2/20（抓取搬运） | 0/20 |
| 合计 | 44/60 | 23/60 | 0/60 |

自定义任务在 11 种布局上各测试两条指令，所有方法读取仿真真值，起点限制在两臂共同可达区。A* 方案成功 8/22（未见布局 3/8），按指令直线和固定顺序各 1/22。碰撞后触发重规划的 3 次均失败。路线图来自 [规划示意](../tasks/custom/results/custom_routes_schematic.png)，线条表示规划路径。

[逐回合对照](reproduction/mac-564fe3e/comparison.csv) 中 archived 是版本 564fe3e 的原始记录，local 是本机首轮，repeat 是同机复测，空白表示未复测。186 行里有 6 个成败标记与归档不同。复测的 126 回合成败和步数与首轮一致，不重复计入分母。旧版中期数字只用于历史记录。

## 重建与验证

在仓库根目录执行。幻灯片文案和版式保存在 scripts/classroom-layout.zip 中，讲稿、图片和 MP4 在重建时从各自的文件读入。使用原始 PowerPoint 的播放动作和时间设置。默认命令会更新 slides.pptx，可加 --out runs/check.pptx 另存。

```sh
uv sync --locked
uv run --locked --with matplotlib python presentation/scripts/make_figures.py --charts-only
uv run --locked python presentation/scripts/make_slides.py
```

加 `--full` 可重建 full/ 中的 16 页版本。如需在 PowerPoint 中修改版式，保留所选版本的页数和媒体对应关系。备份后可用 `uv run --locked python presentation/scripts/make_slides.py --save-layout` 同步版式。只修改讲稿时保留各页的段落数量和引用，不需要此步骤。更新讲稿后重建幻灯片，再导出 PDF 和预览。Windows PowerPoint 可用 `powershell -File presentation/scripts/export_pdf.ps1` 导出。

复测命令会写入 runs，不覆盖演示数据。

```sh
mkdir -p runs/talk
for task in lift stack sort
do
  uv run --locked python -m project.evaluate --task "$task" --policy "tasks.$task.expert:act" --seed 1000 --episodes 20 --out "runs/talk/expert-$task.json"
  uv run --locked python -m project.evaluate --task "$task" --visual-policy "tasks.$task.policy:Policy" --seed 1000 --episodes 20 --out "runs/talk/policy-$task.json"
done
uv run --locked python -m tasks.custom.evaluate --out runs/talk/custom.json
```
