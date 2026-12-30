"""Build the classroom presentation deck for 30 December 2026.

Usage:
    uv run --locked --with python-pptx python ../presentation/scripts/make_slides.py

Output:
    presentation/slides.pptx  (16:9, embedded videos, Chinese speaker notes)
    presentation/speaker-notes.md (the same notes as a standalone script)
"""

from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

SCRIPT = Path(__file__).resolve()
PRESENTATION = SCRIPT.parents[1]
_base = SCRIPT.parents[2]
REPO = _base / "repo" if (_base / "repo" / "project").is_dir() else _base
FIG = PRESENTATION / "figures"
VID = PRESENTATION / "video"
OUT = PRESENTATION / "slides.pptx"

FONT = "Segoe UI"
INK = RGBColor(0x17, 0x2E, 0x39)
TEAL = RGBColor(0x00, 0x6E, 0x69)
TEAL_SOFT = RGBColor(0xE6, 0xF1, 0xEF)
TEAL_MID = RGBColor(0x9B, 0xD0, 0xCA)
MUTED = RGBColor(0x49, 0x61, 0x6A)
LINE = RGBColor(0xD6, 0xE0, 0xDE)
BG_SOFT = RGBColor(0xF4, 0xF8, 0xF7)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
GREEN = RGBColor(0x16, 0x76, 0x48)
GREEN_SOFT = RGBColor(0xDB, 0xEF, 0xE3)
RUST = RGBColor(0xB0, 0x62, 0x2A)
RUST_SOFT = RGBColor(0xFA, 0xEC, 0xE0)
NAVY = RGBColor(0x2B, 0x4A, 0x58)
NAVY_SOFT = RGBColor(0xE3, 0xEA, 0xEE)

SLIDE_W, SLIDE_H = 13.333, 7.5

prs = Presentation()
prs.slide_width = Inches(SLIDE_W)
prs.slide_height = Inches(SLIDE_H)
BLANK = prs.slide_layouts[6]


# --------------------------------------------------------------------------- #
# primitives
# --------------------------------------------------------------------------- #

def set_bg(slide, color):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def tb(slide, x, y, w, h, text="", size=14, color=INK, bold=False, italic=False,
       font=FONT, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.0):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = spacing
    run = p.add_run()
    run.text = text
    f = run.font
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    f.name = font
    f.color.rgb = color
    return box


def bullets(slide, x, y, w, h, items, size=14.5, color=INK, gap=7, spacing=1.06, marker="•  "):
    """items: list of strings or (bold_lead, rest)."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, item in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.line_spacing = spacing
        p.space_after = Pt(gap)
        marker_run = p.add_run()
        marker_run.text = marker
        marker_run.font.size = Pt(size)
        marker_run.font.bold = True
        marker_run.font.name = FONT
        marker_run.font.color.rgb = TEAL
        if isinstance(item, tuple):
            lead, rest = item
            r1 = p.add_run()
            r1.text = lead
            r1.font.size = Pt(size)
            r1.font.bold = True
            r1.font.name = FONT
            r1.font.color.rgb = color
            r2 = p.add_run()
            r2.text = rest
            r2.font.size = Pt(size)
            r2.font.name = FONT
            r2.font.color.rgb = color
        else:
            r = p.add_run()
            r.text = item
            r.font.size = Pt(size)
            r.font.name = FONT
            r.font.color.rgb = color
    return box


def card(slide, x, y, w, h, fill=WHITE, line=LINE, radius=0.055, line_w=1.0):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.adjustments[0] = radius
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line
        shape.line.width = Pt(line_w)
    shape.shadow.inherit = False
    return shape


def pill(slide, x, y, text, fill=TEAL_SOFT, color=TEAL, size=11.5, bold=True, pad_x=0.14, h=0.34):
    """Auto width pill anchored at left x."""
    width = 0.09 * len(text) * size / 11.5 + 2 * pad_x
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(width), Inches(h))
    shape.adjustments[0] = 0.5
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.fill.background()
    shape.shadow.inherit = False
    tf = shape.text_frame
    tf.word_wrap = False
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = FONT
    run.font.color.rgb = color
    return width


def add_image_fit(slide, path, x, y, w, h, frame=True, align="center"):
    iw, ih = Image.open(path).size
    scale = min(w / iw, h / ih)
    pw, ph = iw * scale, ih * scale
    px = x + (w - pw) / 2 if align == "center" else x
    py = y + (h - ph) / 2
    slide.shapes.add_picture(str(path), Inches(px), Inches(py), Inches(pw), Inches(ph))
    if frame:
        outline = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(px), Inches(py), Inches(pw), Inches(ph))
        outline.fill.background()
        outline.line.color.rgb = LINE
        outline.line.width = Pt(1)
        outline.shadow.inherit = False
    return px, py, pw, ph


def content_slide(eyebrow, title, page, title_size=27):
    slide = prs.slides.add_slide(BLANK)
    set_bg(slide, WHITE)
    tb(slide, 0.55, 0.30, 9, 0.28, eyebrow.upper(), size=11.5, color=TEAL, bold=True)
    tb(slide, 0.55, 0.56, 12.25, 0.62, title, size=title_size, color=INK, bold=True)
    rule = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.56), Inches(1.22), Inches(0.9), Pt(3.4))
    rule.fill.solid()
    rule.fill.fore_color.rgb = TEAL
    rule.line.fill.background()
    rule.shadow.inherit = False
    tb(slide, 0.55, 7.14, 8, 0.24, "Embodied Artificial Intelligence 2026 · Track 1 · SO-101", size=9, color=MUTED)
    tb(slide, 11.5, 7.14, 1.28, 0.24, f"{page:02d}", size=9, color=MUTED, align=PP_ALIGN.RIGHT)
    return slide


def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


NOTES = {}


def style_cell(cell, text, size=13, color=INK, bold=False, fill=WHITE,
               align=PP_ALIGN.CENTER, italic=False):
    cell.fill.solid()
    cell.fill.fore_color.rgb = fill
    cell.margin_left = cell.margin_right = Inches(0.06)
    cell.margin_top = cell.margin_bottom = Inches(0.03)
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf = cell.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = align
    # clear existing runs/paragraphs
    for r in list(p.runs):
        r._r.getparent().remove(r._r)
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.name = FONT
    run.font.color.rgb = color


# --------------------------------------------------------------------------- #
# 01 · title
# --------------------------------------------------------------------------- #
slide = prs.slides.add_slide(BLANK)
set_bg(slide, INK)
# accent block
bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.16), Inches(SLIDE_H))
bar.fill.solid()
bar.fill.fore_color.rgb = TEAL
bar.line.fill.background()
bar.shadow.inherit = False

tb(slide, 0.8, 0.78, 6.8, 0.3, "EMBODIED ARTIFICIAL INTELLIGENCE 2026 · TRACK 1 · FINAL PRESENTATION",
   size=11.5, color=TEAL_MID, bold=True)
tb(slide, 0.8, 1.42, 7.2, 1.9, "Visual Control of\nSO-101 Manipulation", size=44, color=WHITE, bold=True, spacing=0.98)
line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.82), Inches(3.62), Inches(1.3), Pt(3.6))
line.fill.solid()
line.fill.fore_color.rgb = TEAL_MID
line.line.fill.background()
line.shadow.inherit = False
tb(slide, 0.8, 3.86, 7.0, 0.75,
   "From privileged simulation experts to RGB-only closed-loop control — and the gap between offline fit and task success.",
   size=16, color=RGBColor(0xD4, 0xE2, 0xE2), spacing=1.08)
tb(slide, 0.8, 5.22, 7.0, 0.36,
   "Yikang Li (A)  ·  Hongde Hao (B)  ·  Lixi Ye (C)  ·  Luotian Huang (D)",
   size=15.5, color=WHITE, bold=True)
tb(slide, 0.8, 5.68, 7.0, 0.32, "30 December 2026  ·  MuJoCo simulation only — no physical trials yet",
   size=12.5, color=TEAL_MID)
# right: scene still in a card-like frame
px, py, pw, ph = add_image_fit(slide, FIG / "scene_sort.png", 7.95, 1.5, 4.85, 3.64, frame=False)
frame = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(px - 0.08), Inches(py - 0.08),
                               Inches(pw + 0.16), Inches(ph + 0.16))
frame.adjustments[0] = 0.04
frame.fill.background()
frame.line.color.rgb = RGBColor(0x3E, 0x5A, 0x66)
frame.line.width = Pt(1)
frame.shadow.inherit = False
tb(slide, 7.95, 5.42, 4.85, 0.3, "SO-101 dual-arm Sort scene · MuJoCo · seed 1000",
   size=11, color=TEAL_MID, align=PP_ALIGN.CENTER)
strip = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(7.95), Inches(5.95), Inches(4.85), Inches(0.42))
strip.adjustments[0] = 0.5
strip.fill.solid()
strip.fill.fore_color.rgb = RGBColor(0x1F, 0x3E, 0x4A)
strip.line.fill.background()
strip.shadow.inherit = False
stf = strip.text_frame
stf.word_wrap = False
stf.margin_left = stf.margin_right = stf.margin_top = stf.margin_bottom = 0
stf.vertical_anchor = MSO_ANCHOR.MIDDLE
sp = stf.paragraphs[0]
sp.alignment = PP_ALIGN.CENTER
srun = sp.add_run()
srun.text = "3 tasks  ·  20 shared starts  ·  3 policies  ·  60 episodes each"
srun.font.size = Pt(10.8)
srun.font.bold = True
srun.font.name = FONT
srun.font.color.rgb = WHITE
NOTES[1] = ("【0:00–0:30】开场。各位老师、同学好，我们是 Track 1 的 SO-101 小组：A Yikang Li、B Hongde Hao、"
            "C Lixi Ye、D Luotian Huang。今天展示的题目是 Visual Control of SO-101 Manipulation。"
            "一句话概括：我们在同一个 MuJoCo 台面上，比较读物体真值的专家、只用 RGB 的几何控制器和"
            "只用 RGB 与关节状态的 ridge 策略，看看“离线误差小”是否等于“闭环能成功”。"
            "先说明：目前所有结果都来自仿真，真机尝试为 0 次，后面会讲原因和计划。")

# --------------------------------------------------------------------------- #
# 02 · motivation
# --------------------------------------------------------------------------- #
slide = content_slide("Motivation", "Can a low-cost arm act from pixels and joints alone?", 2)
blocks = [
    ("Deployment reality",
     "At run time a policy sees RGB images, joint state and a task prompt — never the object poses that a privileged demonstrator reads."),
    ("Our question",
     "Do pixels + proprioception suffice on three SO-101 tasks (lift, stack, two-arm sort)? And does lower offline error predict higher closed-loop success?"),
    ("Custom direction",
     "Add a fixed barrier and two color-to-zone instructions to the dual-arm sort: long-horizon, instruction following and obstacle routing. Specified, not yet evaluated."),
]
y = 1.55
for i, (head, body) in enumerate(blocks):
    card(slide, 0.55, y, 7.25, 1.52, fill=WHITE, line=LINE)
    tb(slide, 0.82, y + 0.18, 0.55, 0.4, f"0{i + 1}", size=22, color=TEAL_MID, bold=True)
    tb(slide, 1.42, y + 0.18, 6.1, 0.34, head, size=16.5, color=INK, bold=True)
    tb(slide, 1.42, y + 0.55, 6.15, 0.86, body, size=13, color=MUTED, spacing=1.07)
    y += 1.68

card(slide, 8.15, 1.55, 4.63, 4.84, fill=INK, line=None)
tb(slide, 8.45, 1.78, 4.0, 0.3, "HEADLINE RESULT · CLOSED LOOP", size=10.5, color=TEAL_MID, bold=True)
stats = [
    ("57 / 60", "Privileged scripted expert", "reads object poses and contacts", RGBColor(0xD7, 0xE4, 0xE9)),
    ("58 / 60", "Geometric RGB control", "hand-written · no learned parameters", TEAL_MID),
    ("0 / 60", "Ridge regression", "front RGB + joint state · lower MAE than a hold baseline", RGBColor(0xF0, 0xB4, 0x86)),
]
y = 2.22
for big, label, sub, accent in stats:
    tb(slide, 8.45, y, 4.05, 0.55, big, size=31, color=accent, bold=True)
    tb(slide, 8.45, y + 0.55, 4.05, 0.3, label, size=13.5, color=WHITE, bold=True)
    tb(slide, 8.45, y + 0.84, 4.05, 0.28, sub, size=10.5, color=RGBColor(0xA9, 0xBF, 0xC2))
    y += 1.3
tb(slide, 8.45, 6.02, 4.05, 0.26, "20 shared layouts per task · seeds 1000–1019", size=9.5, color=TEAL_MID)
NOTES[2] = ("【0:30–1:40】动机。真机部署时策略只能拿到 RGB、关节状态和指令，拿不到物体位姿；"
            "而专家示范可以读真值。因此我们问两个问题：第一，RGB+本体状态够不够完成三个任务？"
            "第二，离线 MAE 低是否等于闭环成功率高？右边是结论预览：专家 57/60，几何 RGB 58/60，"
            "ridge 0/60——ridge 的离线误差甚至比保持姿态基线还低。自定义方向是在双臂分拣上加固定障碍和"
            "两种颜色映射指令，目前只完成了任务定义，尚未评测。")

# --------------------------------------------------------------------------- #
# 03 · related work
# --------------------------------------------------------------------------- #
slide = content_slide("Related work", "Three strands of prior work — and where this project sits", 3)
rows, cols = 5, 4
x, y, w = 0.55, 1.52, 12.25
table_shape = slide.shapes.add_table(rows, cols, Inches(x), Inches(y), Inches(w), Inches(4.55))
table = table_shape.table
table.first_row = True
table.horz_banding = False
widths = [2.05, 2.85, 3.15, 4.2]
for i, cw in enumerate(widths):
    table.columns[i].width = Inches(cw)
table.rows[0].height = Inches(0.42)
for r in range(1, rows):
    table.rows[r].height = Inches(1.02)
head = ["Line of work", "Representative work", "Input & supervision", "Limitation · relation to us"]
for c, text in enumerate(head):
    style_cell(table.cell(0, c), text, size=12, color=WHITE, bold=True, fill=INK,
               align=PP_ALIGN.LEFT)
body = [
    ["End-to-end visuomotor imitation",
     "ACT / ALOHA (Zhao et al., RSS 2023); Diffusion Policy (Chi et al., RSS 2023)",
     "RGB cameras + joint state; 50–200 human teleoperation demos per task; success rate over trials",
     "Strong on fine manipulation, but task-specific data and heavier inference than our CPU ridge baseline. Our LeRobot v3.0 demos follow the same tele-operation recipe."],
    ["Generalist & vision-language-action policies",
     "Octo (RSS 2024); OpenVLA (CoRL 2024)",
     "RGB + language instructions; large-scale robot-data pretraining; success after fine-tuning",
     "Needs large data and compute; our barrier + instruction sort is a small-scale, fully local analogue of instruction-conditioned control."],
    ["Analytic visual servoing & pick-place",
     "Chaumette & Hutchinson, IEEE RAM 2006–07; Transporter Networks (CoRL 2020)",
     "Image / RGB-D features → 3-D control, no or few demos; convergence or success rate",
     "Sensitive to calibration and occlusion. This is the basis of our calibrated front camera and the hand-written geometric RGB controller (58/60)."],
    ["Instruction-conditioned long-horizon manipulation",
     "CLIPort (CoRL 2021); CALVIN (IEEE RA-L 2022)",
     "RGB-D + language; demonstrations; success over long task sequences",
     "Our custom task adopts this evaluation idea — two color mappings and a barrier — but the task is specified, not yet evaluated."],
]
for r, row in enumerate(body, start=1):
    fill = WHITE if r % 2 else BG_SOFT
    for c, text in enumerate(row):
        style_cell(table.cell(r, c), text, size=10.4, color=INK if c != 0 else INK,
                   bold=(c == 0), fill=fill, align=PP_ALIGN.LEFT)
card(slide, 0.55, 6.2, 12.25, 0.7, fill=TEAL_SOFT, line=None)
tb(slide, 0.82, 6.33, 11.75, 0.5,
   "Our position: matched seeds, explicit success criteria and a privileged upper bound let us test each family on exactly the same 60 layouts. "
   "Survey context: Ravichandar et al., Annual Review of Control, Robotics, and Autonomous Systems (2020).",
   size=11.5, color=INK, spacing=1.05)
NOTES[3] = ("【1:40–2:50】相关工作分三条线：第一是端到端视觉模仿，ACT/ALOHA 和 Diffusion Policy，"
            "用 50–200 条遥操作示范，效果好但数据与推理成本高；第二是通用/视觉语言动作模型，如 Octo、OpenVLA，"
            "需要大规模预训练，我们的指令分拣是它的小规模本地版本；第三是解析视觉伺服与抓取放置方法，"
            "它是我们标定相机和几何 RGB 控制器的直接基础。指令条件长时序方向我们参考 CLIPort 和 CALVIN 的评测思路。"
            "我们的差异点是：同一批 60 个布局、同一套判据下比较三类方法。"
            "更完整的文献表（输入、监督、指标、局限、与本组关系）已整理在 related-work.md 草稿中。")

# --------------------------------------------------------------------------- #
# 04 · device & simulator
# --------------------------------------------------------------------------- #
slide = content_slide("Device & simulator", "A shared MuJoCo bench built around the SO-101", 4)
bullets(slide, 0.55, 1.55, 6.35, 5.3, [
    ("Device: ", "low-cost SO-101, six joints per arm (5 arm + gripper); URDF from the course reference package; LeRobot follower calibration for joint ranges."),
    ("Table & zones: ", "1.20 m × 0.60 m; left / middle / right tape zones; cubes are 30 mm, 20 g boxes."),
    ("Physics: ", "MuJoCo 2 ms step, 20 ms control (50 Hz), 300-step limit; actions are clipped joint-position targets in radians, left arm first."),
    ("Cameras: ", "front 480×640 with the recorded lens distortion; one wrist camera per arm."),
    ("Calibration: ", "checkerboard RMS 0.14–0.27 px; fitted corner error 0.80–1.07 px (held-out corner 7.83 px); front pose from four tape crossings."),
], size=14, gap=10)
# right column: images
add_image_fit(slide, FIG / "sim_vs_real_lift_front.png", 7.2, 1.5, 5.6, 2.42)
tb(slide, 7.2, 3.95, 5.6, 0.28, "Lift front view — recorded (left) vs simulated (right), seed 1000",
   size=10.5, color=MUTED, align=PP_ALIGN.CENTER)
add_image_fit(slide, FIG / "calib_pose.png", 7.2, 4.36, 5.6, 2.42)
tb(slide, 7.2, 6.8, 5.6, 0.28, "Calibration overlay — nominal (left) vs fitted pose (right)",
   size=10.5, color=MUTED, align=PP_ALIGN.CENTER)
NOTES[4] = ("【2:50–4:00】装置与仿真环境。每个机械臂是 SO-101，六自由度，URDF 来自课程参考包，"
            "关节范围用 LeRobot follower 的标定。桌面 1.2×0.6 米，分左中右三个胶带区。物理步长 2 毫秒、"
            "控制 20 毫秒，也就是 50 Hz，最多 300 步，动作是限幅后的关节位置目标。相机有正面 480×640 加畸变、"
            "以及每个臂的腕相机。右边是记录帧与仿真帧的对照，以及正面相机标定叠加：棋盘格 RMS 0.14–0.27 像素，"
            "四个拟合角点误差 0.8–1.07 像素，留出的第五个点 7.83 像素。需要强调质量、摩擦、伺服和相机安装位姿仍是仿真假设。")

# --------------------------------------------------------------------------- #
# 05 · three tasks
# --------------------------------------------------------------------------- #
slide = content_slide("Tasks & criteria", "Three tasks, one explicit success test each", 5)
cards = [
    ("Lift", "lift.png", "Right arm lifts the red cube.",
     "Red cube bottom ≥ 5.0 cm above the table while both jaws contact the cube."),
    ("Stack", "stack.png", "Red cube stacked on the green cube.",
     "Centre offset ≤ 6 mm, height difference ≈ 3 cm, red off the gripper, stable for 10 control steps."),
    ("Sort", "sort.png", "Dual-arm colour sorting.",
     "Red fully in the right zone, green in the left zone, stable for 10 steps; both arms must take part."),
]
x = 0.55
for name, image, subtitle, criterion in cards:
    card(slide, x, 1.52, 3.97, 4.55, fill=WHITE, line=LINE)
    add_image_fit(slide, FIG / f"scene_{name.lower().replace('lift','lift').replace('stack','stack').replace('sort','sort')}.png",
                  x + 0.22, 1.74, 3.53, 2.65)
    tb(slide, x + 0.24, 4.5, 3.5, 0.36, name, size=19, color=INK, bold=True)
    tb(slide, x + 0.24, 4.88, 3.5, 0.3, subtitle, size=11.5, color=MUTED, bold=True)
    tb(slide, x + 0.24, 5.2, 3.5, 0.78, criterion, size=11.5, color=INK, spacing=1.05)
    x += 4.13
card(slide, 0.55, 6.25, 12.25, 0.62, fill=BG_SOFT, line=None)
tb(slide, 0.82, 6.38, 11.8, 0.4,
   "Evaluation: seeds 1000–1019 · same 20 layouts per task for every method · all attempts counted · 300-step limit = failure · stills are seed 1000.",
   size=11.5, color=INK)
NOTES[5] = ("【4:00–4:50】三个任务和成功判据。Lift：右臂抓起红块，底面离桌至少 5 厘米，且两侧夹爪都接触。"
            "Stack：红块叠在绿块上，水平中心偏差不超过 6 毫米、高度差约 3 厘米，松开后稳定 10 个控制步。"
            "Sort：双臂分别把红块放到右区、绿块放到左区，稳定 10 步，而且两臂都要参与。"
            "每个方法都在同样的 20 个初始布局上评测，seed 1000–1019，所有尝试都计入分母，300 步未成功算失败。")

# --------------------------------------------------------------------------- #
# 06 · one protocol
# --------------------------------------------------------------------------- #
slide = content_slide("Evaluation protocol", "One protocol for every method", 6)
add_image_fit(slide, FIG / "fig_pipeline.png", 0.55, 1.42, 12.25, 2.92, frame=False)
cols = [
    ("Matched starts", "Every method — expert, geometric RGB controller and ridge — is scored on the same 20 seeds per task: 60 episodes each, identical initial layouts and physics."),
    ("Honest outcomes", "All attempts count. A 300-step time-out is a failure. Success requires the task's stability condition, not a lucky frame."),
    ("Two lenses", "Offline MAE: frame error → mean per test episode → mean over episodes. Closed-loop: successes / 20. Low offline error alone is not enough."),
]
x = 0.55
for head, body in cols:
    card(slide, x, 4.55, 3.97, 1.72, fill=WHITE, line=LINE)
    tb(slide, x + 0.22, 4.72, 3.5, 0.32, head, size=15.5, color=INK, bold=True)
    tb(slide, x + 0.22, 5.08, 3.53, 1.1, body, size=11.5, color=MUTED, spacing=1.07)
    x += 4.13
tb(slide, 0.55, 6.45, 12.25, 0.4,
   "Closed-loop evaluation runs the real MuJoCo step loop with the same reset seeds; parameters were selected on development seeds 0–19, never on the evaluation seeds.",
   size=11.5, color=MUTED, italic=True)
NOTES[6] = ("【4:50–5:35】评测协议。所有方法走同一条流水线：共享 MuJoCo 台面 → 观测 → 策略 → 限幅关节目标 → 统一评测。"
            "三个原则：同样的 20 个种子、全部尝试计数、300 步超时即失败。我们同时看两个指标：离线 MAE 和闭环成功率，"
            "并强调参数只在开发种子 0–19 上选择，没有在评测种子 1000–1019 上调参。")

# --------------------------------------------------------------------------- #
# 07 · three policies
# --------------------------------------------------------------------------- #
slide = content_slide("Methods", "Three policies — and what each is allowed to see", 7)
policies = [
    (NAVY, "Privileged scripted\nexpert", "upper bound · not deployable", [
        "Reads joint positions, object poses and contacts.",
        "Damped-least-squares IK with clipped joint targets; pre-grasp → grasp → lift / release.",
        "Lift adds a contact-preserving wrist rotation; a pure vertical lift slips (0/20 ablation).",
        "Stack and Sort controllers are built on the same grasp module (C, D).",
    ]),
    (TEAL, "Geometric RGB\ncontroller", "deployable · no learned parameters", [
        "Segments the red and green cubes in the calibrated front image.",
        "Maps cube pixels through the camera to the table plane.",
        "Sends bounded joint targets; Stack also uses the right wrist view for final placement.",
        "Hand-written; no training data, no learned weights.",
    ]),
    (RUST, "Ridge regression\nbaseline", "deployable · trained on course demos", [
        "LeRobot v3.0 demos at 30 Hz, every 10th frame: 40/10 episodes (Lift), 80/20 (Stack, Sort).",
        "Input: 8×6 front RGB (144 values) + joint state; predicts Δq; one head per task; λ = 10.",
        "741 / 2,047 / 2,728 training frames for Lift / Stack / Sort.",
    ]),
]
x = 0.55
for color, title, tag, items in policies:
    card(slide, x, 1.52, 3.97, 4.72, fill=WHITE, line=LINE)
    strip = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(1.52), Inches(3.97), Inches(0.13))
    strip.adjustments[0] = 0.4
    strip.fill.solid()
    strip.fill.fore_color.rgb = color
    strip.line.fill.background()
    strip.shadow.inherit = False
    tb(slide, x + 0.24, 1.78, 3.5, 0.8, title.replace("\n", " "), size=17.5, color=INK, bold=True, spacing=1.0)
    pill(slide, x + 0.24, 2.66, tag, fill=BG_SOFT, color=color, size=10.5, h=0.32)
    bullets(slide, x + 0.24, 3.14, 3.5, 2.95, items, size=11.8, gap=7)
    x += 4.13
card(slide, 0.55, 6.42, 12.25, 0.5, fill=TEAL_SOFT, line=None)
tb(slide, 0.82, 6.52, 11.8, 0.32,
   "Deployable policies receive only RGB images, joint state and the task prompt. The privileged expert reads object poses, so it bounds what is achievable — it is not a deployment result.",
   size=11.5, color=INK)
NOTES[7] = ("【5:35–6:55】三类方法。第一类是高特权专家：直接读关节、物体位姿和接触，用阻尼最小二乘 IK 走预抓取、"
            "抓取、抬升或放置。Lift 的关键是抓稳后转腕再回撤；纯垂直抬升会滑脱，消融只有 0/20。Stack 和 Sort 由 C、D 实现。"
            "第二类是几何 RGB 控制器：在标定的正面图里分割红绿方块，映射回桌面平面，再发限幅关节目标；Stack 放置时用右腕相机。"
            "它没有任何学习参数，但很强。第三类是 ridge 回归：课程 LeRobot 示范 30 Hz 每 10 帧抽样，输入 8×6 的 RGB 加关节状态，"
            "预测关节增量，λ=10，按轨迹划分 40/10、80/20、80/20。")

# --------------------------------------------------------------------------- #
# 08 · results charts
# --------------------------------------------------------------------------- #
slide = content_slide("Results", "Offline fit does not predict closed-loop success", 8)
add_image_fit(slide, FIG / "fig_results.png", 0.55, 1.42, 12.25, 4.25, frame=False)
stats = [
    ("57 / 60", "Privileged expert", "20/20 · 18/20 · 19/20", NAVY, NAVY_SOFT),
    ("58 / 60", "Geometric RGB control", "20/20 · 19/20 · 19/20 · no learning", TEAL, TEAL_SOFT),
    ("0 / 60", "Ridge regression", "lower MAE than hold on every task", RUST, RUST_SOFT),
]
x = 0.55
for big, label, sub, color, soft in stats:
    card(slide, x, 5.82, 3.97, 1.08, fill=soft, line=None)
    tb(slide, x + 0.22, 5.95, 1.55, 0.55, big, size=25, color=color, bold=True)
    tb(slide, x + 1.72, 5.95, 2.1, 0.3, label, size=12.5, color=INK, bold=True)
    tb(slide, x + 1.72, 6.26, 2.15, 0.5, sub, size=10, color=MUTED, spacing=1.0)
    x += 4.13
tb(slide, 0.55, 6.96, 12.25, 0.2, "Left: offline MAE on held-out demonstrations ↓ · Right: closed-loop successes out of 20 shared layouts ↑",
   size=9.5, color=MUTED)
NOTES[8] = ("【6:55–7:50】核心结果。左图离线 MAE：每个任务三根柱子是 hold、仅本体、本体+RGB。"
            "右图闭环成功数：专家、几何 RGB、ridge。三个数字：专家 57/60，几何 RGB 58/60，ridge 0/60。"
            "注意 ridge 的离线 MAE 在三个任务上都低于 hold，在 Stack、Sort 还是三种特征里最好的，但一次都没成功。"
            "这正是我们想传达的：离线误差小不代表闭环能完成任务，必须用闭环成功率选策略。")

# --------------------------------------------------------------------------- #
# 09 · full table
# --------------------------------------------------------------------------- #
slide = content_slide("Results · full table", "Offline error and closed-loop success, all methods", 9)
tab_x, tab_y = 0.55, 1.6
table_shape = slide.shapes.add_table(5, 8, Inches(tab_x), Inches(tab_y), Inches(12.25), Inches(2.75))
table = table_shape.table
table.first_row = True
table.horz_banding = False
widths = [1.35, 1.25, 1.35, 1.45, 1.7, 1.3, 1.55, 1.3]
for i, cw in enumerate(widths):
    table.columns[i].width = Inches(cw)
table.rows[0].height = Inches(0.46)
table.rows[1].height = Inches(0.4)
for r in (2, 3, 4):
    table.rows[r].height = Inches(0.6)

# header row 1 with merges
style_cell(table.cell(0, 0), "Task", 12.5, WHITE, True, INK)
style_cell(table.cell(0, 1), "Train / test episodes", 11, WHITE, True, INK)
for c in (2, 3, 4):
    style_cell(table.cell(0, c), "Offline MAE ↓  (native joint units)" if c == 2 else "", 11, WHITE, True, INK)
for c in (5, 6, 7):
    style_cell(table.cell(0, c), "Closed-loop success ↑  (out of 20)" if c == 5 else "", 11, WHITE, True, INK)
table.cell(0, 2).merge(table.cell(0, 4))
table.cell(0, 5).merge(table.cell(0, 7))
for c, text in enumerate(["Hold", "State only", "State + RGB", "Expert", "RGB control", "Ridge"]):
    style_cell(table.cell(1, c + 2), text, 12, INK, True, BG_SOFT)
style_cell(table.cell(1, 0), "", 12, INK, False, BG_SOFT)
style_cell(table.cell(1, 1), "", 12, INK, False, BG_SOFT)
data = [
    ["Lift", "40 / 10", "2.988", "1.943", "1.955", "20/20", "20/20", "0/20"],
    ["Stack", "80 / 20", "2.589", "2.002", "1.931", "18/20", "19/20", "0/20"],
    ["Sort", "80 / 20", "2.926", "2.440", "2.405", "19/20", "19/20", "0/20"],
]
for r, row in enumerate(data, start=2):
    fill = WHITE if r % 2 == 0 else BG_SOFT
    for c, text in enumerate(row):
        color = INK
        bold = c == 0
        if c == 5 and text.startswith("0/"):
            color = RUST
            bold = True
        if c in (2, 3, 4) and c == 4:
            bold = True
        style_cell(table.cell(r, c), text, 14 if c == 0 else 13.5, color, bold, fill,
                   align=PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER)

card(slide, 0.55, 4.7, 12.25, 1.05, fill=TEAL_SOFT, line=None)
tb(slide, 0.85, 4.85, 11.7, 0.8,
   ("Read the table: ridge has the lowest offline MAE on Stack and Sort and beats the hold baseline on all three tasks, yet completes 0 of 60 episodes closed-loop. "
    "The hand-written geometric controller has no learned parameters and solves 58 of 60."),
   size=14, color=INK, spacing=1.1)
bullets(slide, 0.55, 5.95, 12.25, 1.0, [
    "Offline MAE: per-frame joint error → mean over each test episode → mean over the 10 / 20 held-out episodes; lower is better.",
    "Closed-loop: successes / 20 on the shared layouts (seeds 1000–1019, 300-step limit, all attempts counted); higher is better.",
], size=11.5, color=MUTED, gap=3)
NOTES[9] = ("【7:50–8:20】完整表格供提问时参考。左边离线 MAE，右边闭环成功数。"
            "几个细节：Lift 上仅本体比加 RGB 略好（1.943 对 1.955）；Stack 和 Sort 上 RGB 提升离线拟合；"
            "但 ridge 全部 0/20。专家与几何控制器各自按任务给出 57/60 和 58/60，其中几何控制器在 Stack 上还多成功一次。")

# --------------------------------------------------------------------------- #
# 10 · video 1: lift expert
# --------------------------------------------------------------------------- #
slide = content_slide("Simulation video", "Lift expert, seed 1000: grasp, reorient, lift", 10)
video1 = VID / "lift_expert_seed1000.mp4"
poster1 = VID / "lift_expert_poster.png"
slide.shapes.add_movie(str(video1), Inches(0.55), Inches(1.52), Inches(8.62), Inches(4.85),
                       poster_frame_image=str(poster1), mime_type="video/mp4")
tb(slide, 0.55, 6.45, 8.62, 0.3, "▶  Click the video to play · 11.7 s · 25 fps (0.5× real time) · overhead / front / side views synced",
   size=10.5, color=MUTED)
bullets(slide, 9.45, 1.55, 3.35, 5.2, [
    ("Synced views: ", "overhead, front camera (the policy input) and a side close-up."),
    ("Phases: ", "approach → descend → close → reorient wrist → retract & lift."),
    ("Success at step 241: ", "cube bottom 5.4 cm ≥ 5.0 cm with bilateral contact."),
    ("Robustness: ", "20/20 on seeds 1000–1019 (reproduced here); 500/500 extra IID seeds; 25/25 boundary grid."),
    ("Ablation: ", "pure vertical lift 0/20 — the cube slips without the wrist reorientation."),
], size=12, gap=9)
NOTES[10] = ("【8:20–9:20】播放仿真视频（点击播放）。左边三路同步画面：俯视、正面相机（策略输入）、侧面特写；"
             "下方是阶段、步数、红块底面高度和实时曲线。专家从接近、下降、合爪，到第 170 步开始转腕，再回撤抬升，"
             "第 241 步底面高度 5.4 厘米、双侧接触，判定成功。这个结果在本机复现为 20/20，另有 500/500 额外随机种子和"
             "25/25 边界网格；但纯垂直抬升消融是 0/20，说明转腕保持接触是关键。注意它读物体位姿，只是上界。")

# --------------------------------------------------------------------------- #
# 11 · video 2: expert vs ridge
# --------------------------------------------------------------------------- #
slide = content_slide("Comparison video", "Same start, same seed: expert vs RGB ridge", 11)
video2 = VID / "lift_expert_vs_ridge_seed1000.mp4"
poster2 = VID / "lift_compare_poster.png"
slide.shapes.add_movie(str(video2), Inches(0.55), Inches(1.52), Inches(8.62), Inches(4.85),
                       poster_frame_image=str(poster2), mime_type="video/mp4")
tb(slide, 0.55, 6.45, 8.62, 0.3, "▶  Click the video to play · 6.0 s · 25 fps (0.5× real time) · same seed 1000, same initial layout",
   size=10.5, color=MUTED)
bullets(slide, 9.45, 1.55, 3.35, 5.4, [
    ("Expert: ", "reads object poses; succeeds at step 241."),
    ("Ridge: ", "sees only 8×6 front RGB + joint state; times out at 300 on every seed (0/60) despite MAE 1.955 < 2.988 for hold."),
    ("Why: ", "a one-step regression drifts once its own errors feed the next observation."),
    ("Failure notes: ", "Stack seed 1010 lifted red but timed out (final alignment / release); Sort seed 1002 only one cube reached its goal (second pick or arm interference)."),
], size=11.8, gap=9)
NOTES[11] = ("【9:20–10:20】对比视频：同一个 seed 1000、同一起点，左专家右 ridge。专家第 241 步成功；ridge 一直走到 300 步超时。"
             "ridge 只看到 8×6 的前视 RGB 和关节状态，离线误差 1.955 还低于保持姿态的 2.988，但闭环 0/60。原因是单步回归"
             "把上一步误差带进下一步观测，越走越偏。失败案例：Stack seed 1010 抓起红块但超时，问题在最后对准或松爪；"
             "Sort seed 1002 只有一块落到目标区，可能是第二次抓取或双臂干涉。")

# --------------------------------------------------------------------------- #
# 12 · strengths & weaknesses
# --------------------------------------------------------------------------- #
slide = content_slide("Assessment", "What works, what does not — honestly", 12)
card(slide, 0.55, 1.52, 6.02, 4.42, fill=WHITE, line=LINE)
pill(slide, 0.82, 1.7, "STRENGTHS", fill=GREEN_SOFT, color=GREEN, size=11.5, h=0.34)
bullets(slide, 0.82, 2.2, 5.5, 3.6, [
    ("Reproducible shared bench: ", "deterministic resets and explicit criteria; check --vision and 14 unit tests pass; Lift 20/20 reproduced on a second Windows machine."),
    ("Calibrated sensing: ", "0.14–0.27 px checkerboard RMS, 0.80–1.07 px corner fit error (7.83 px on the held-out corner)."),
    ("Matched seeds expose what offline metrics hide: ", "57/60 expert, 58/60 geometric RGB, 0/60 ridge."),
    ("A strong analytic reference: ", "the hand-written geometric RGB controller solves 58/60 with no learned parameters."),
    ("Robust Lift expert: ", "20/20 evaluation, 500/500 extra IID seeds, 25/25 boundary grid."),
], size=12.3, gap=8)

card(slide, 6.78, 1.52, 6.02, 4.42, fill=WHITE, line=LINE)
pill(slide, 7.05, 1.7, "WEAKNESSES", fill=RUST_SOFT, color=RUST, size=11.5, h=0.34)
bullets(slide, 7.05, 2.2, 5.5, 3.6, [
    ("Simulation only: ", "no physical robot trials yet (0 attempts); mass, friction, servo and camera pose remain assumptions."),
    ("Ridge fails closed-loop (0/60): ", "single-step RGB regression is not enough."),
    ("Experts are privileged: ", "they read object poses, so they are an upper bound, not a deployment result."),
    ("Short grasp retention: ", "extended Lift runs hold for 8–45 continuous steps; 0/25 still holding at step 300."),
    ("Coverage gaps: ", "barrier + instruction sort is specified but not evaluated; self-collision within an arm is disabled; only 20 seeds per task."),
], size=12.3, gap=8)
card(slide, 0.55, 6.12, 12.25, 0.66, fill=TEAL_SOFT, line=None)
tb(slide, 0.82, 6.24, 11.8, 0.44,
   "So what: the simulation evidence is reproducible and the analytic RGB controller sets a strong reference — the missing pieces are a deployable learned policy, the custom-task evaluation and physical trials.",
   size=11.5, color=INK, spacing=1.05)
NOTES[12] = ("【10:20–11:20】优缺点。优点：共享台面可复现，测试全部通过，Lift 20/20 在本机复现；相机标定精度高；"
             "同种子对比暴露了离线指标的陷阱；几何 RGB 控制器无需学习就很强；Lift 专家在额外 500 个随机种子和边界网格上依然稳定。"
             "缺点也要讲清楚：没有真机尝试，质量、摩擦、伺服和安装位姿都是假设；ridge 闭环全失败；专家读真值不能部署；"
             "长时间抓取保持有限，扩展实验中第 300 步仍夹住为 0/25；自定义障碍+指令任务还没评测，单臂内自碰撞关闭，只有 20 个评测种子。")

# --------------------------------------------------------------------------- #
# 13 · improvements & roadmap
# --------------------------------------------------------------------------- #
slide = content_slide("Improvements & plan", "What we would change — and the path to 6 January", 13)
bullets(slide, 0.55, 1.55, 6.55, 5.35, [
    ("Better policy class: ", "action-chunked / diffusion or ACT-style RGB policy; add the wrist camera; select by closed-loop success, not offline MAE."),
    ("Robustness: ", "domain randomization (lighting, camera pose, friction), more seeds, cross-machine replay."),
    ("Custom task: ", "implement the barrier + two color-to-zone instructions; compare fixed order vs instruction-conditioned replanning on unseen layouts; log success, steps and collisions."),
    ("Real robot: ", "confirm joint zero / turn direction and camera mount; short replay to check units; log every attempt and video."),
], size=13.5, gap=12)

card(slide, 7.35, 1.52, 5.45, 5.18, fill=BG_SOFT, line=None)
tb(slide, 7.62, 1.72, 4.9, 0.35, "PATH TO THE FINAL SUBMISSION", size=11.5, color=TEAL, bold=True)
plan = [
    ("30 Dec", "Class presentation (today)"),
    ("31 Dec – 2 Jan", "Real-robot session if a slot is assigned; log trials and videos"),
    ("2 – 4 Jan", "Learned RGB policy experiments; custom barrier + instruction evaluation"),
    ("5 Jan", "Freeze results; reconcile simulation and station evidence; videos"),
    ("6 Jan", "Final report + ZIP (source, report, weights, configs, assets, run instructions) — no late submission"),
]
y = 2.18
for date, text in plan:
    dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(7.66), Inches(y + 0.06), Inches(0.13), Inches(0.13))
    dot.fill.solid()
    dot.fill.fore_color.rgb = TEAL
    dot.line.fill.background()
    dot.shadow.inherit = False
    tb(slide, 7.92, y - 0.02, 1.55, 0.3, date, size=11, color=TEAL, bold=True)
    tb(slide, 7.92, y + 0.25, 4.6, 0.55, text, size=11.5, color=INK, spacing=1.03)
    y += 0.88
NOTES[13] = ("【11:20–12:00】改进与下一步。方法上，用 ACT/扩散等动作分块策略替换单步 ridge，加入腕相机，用闭环成功率选模型；"
             "工程上做光照、相机位姿、摩擦的随机化和更多种子；自定义任务要真正实现障碍和两种颜色映射指令，比较固定顺序与按指令重规划；"
             "真机方面先核对零位、转向、相机安装，做短回放。右边是到 1 月 6 日的时间表：今天展示，随后争取真机时段，1 月 2–4 日补实验，"
             "1 月 5 日冻结结果，1 月 6 日提交期末报告和 ZIP，且不接受迟交。")

# --------------------------------------------------------------------------- #
# 14 · team contributions
# --------------------------------------------------------------------------- #
slide = content_slide("Team contributions", "Who did what", 14)
team = [
    ("A", "Yikang Li", "Platform, calibration & evaluation", [
        "MuJoCo bench, joint mapping, camera calibration, visual-policy interface",
        "Unified seeds, metrics and the midterm / NeurIPS-format report",
        "Cross-task integration and this presentation build",
    ], TEAL, TEAL_SOFT, "Records: project/ · results/platform/ · reports/"),
    ("B", "Hongde Hao", "Lift & reusable grasp control", [
        "Lift expert (IK + contact-preserving wrist reorientation), reusable grasp module",
        "Replayable trajectories, failure frames and parameter-search records",
        "Custom-direction literature review (lead author)",
    ], NAVY, NAVY_SOFT, "Records: tasks/lift/ · expert 20/20 · stress 500/500"),
    ("C", "Lixi Ye", "Stack & stability analysis", [
        "Stack controller: grasp red → align over green → slow release → verify 10 stable steps",
        "Paired comparisons, release-stability and failure analysis (seed 1010)",
        "Fixed-order vs replanning ablation design for the custom task",
    ], TEAL, TEAL_SOFT, "Records: Stack 18/20 · failure case seed 1010"),
    ("D", "Luotian Huang", "Dual-arm Sort & custom direction", [
        "Dual-arm Sort controller; two-arm coordination and colour-zone placement",
        "Failure classification (seed 1002) and the barrier + instruction sort design",
        "Instruction following and obstacle-routing prototype plan",
    ], RUST, RUST_SOFT, "Records: Sort 19/20 · failure case seed 1002"),
]
x = 0.55
for letter, name, role, items, color, soft, evidence in team:
    card(slide, x, 1.52, 2.93, 4.6, fill=WHITE, line=LINE)
    badge = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x + 0.22), Inches(1.74), Inches(0.58), Inches(0.58))
    badge.fill.solid()
    badge.fill.fore_color.rgb = color
    badge.line.fill.background()
    badge.shadow.inherit = False
    btf = badge.text_frame
    btf.margin_left = btf.margin_right = btf.margin_top = btf.margin_bottom = 0
    btf.vertical_anchor = MSO_ANCHOR.MIDDLE
    bp = btf.paragraphs[0]
    bp.alignment = PP_ALIGN.CENTER
    br = bp.add_run()
    br.text = letter
    br.font.size = Pt(20)
    br.font.bold = True
    br.font.name = FONT
    br.font.color.rgb = WHITE
    tb(slide, x + 0.95, 1.78, 1.85, 0.32, name, size=14.5, color=INK, bold=True)
    tb(slide, x + 0.95, 2.1, 1.9, 0.28, role, size=9.8, color=MUTED, bold=True)
    tb(slide, x + 0.22, 2.58, 2.5, 1.5, " ", size=8)
    bullets(slide, x + 0.22, 2.58, 2.52, 2.95, items, size=10.6, gap=7, marker="▪  ")
    rule = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x + 0.22), Inches(5.55), Inches(2.49), Pt(1))
    rule.fill.solid()
    rule.fill.fore_color.rgb = LINE
    rule.line.fill.background()
    rule.shadow.inherit = False
    tb(slide, x + 0.22, 5.66, 2.52, 0.4, evidence, size=9.3, color=MUTED, spacing=1.03)
    x += 3.1
card(slide, 0.55, 6.3, 12.25, 0.56, fill=BG_SOFT, line=None)
tb(slide, 0.82, 6.42, 11.8, 0.34,
   "Shared: midterm and NeurIPS-format reports · every member reviewed the seeds, criteria and numbers · final report and ZIP due 6 January 2027.",
   size=11.2, color=INK)
NOTES[14] = ("【12:00–12:40】团队分工。A Yikang Li：公共平台、标定、接口、统一评测、集成和报告；"
             "B Hongde Hao：Lift 专家和可复用抓取模块、可重放轨迹、参数搜索记录，以及自定义方向综述主笔；"
             "C Lixi Ye：Stack 控制器、释放稳定性与配对比较、失败分析，以及固定顺序与重规划的消融设计；"
             "D Luotian Huang：双臂 Sort、双臂协调、指令跟随与障碍路由设计。共同部分：两份报告，所有成员都复核过种子、判据和数字。")

# --------------------------------------------------------------------------- #
# 15 · takeaways
# --------------------------------------------------------------------------- #
slide = prs.slides.add_slide(BLANK)
set_bg(slide, INK)
bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.16), Inches(SLIDE_H))
bar.fill.solid()
bar.fill.fore_color.rgb = TEAL
bar.line.fill.background()
bar.shadow.inherit = False
tb(slide, 0.8, 0.55, 8, 0.3, "TAKEAWAYS", size=11.5, color=TEAL_MID, bold=True)
tb(slide, 0.8, 0.88, 11.8, 0.6, "Three things to remember", size=30, color=WHITE, bold=True)
takeaways = [
    ("01", "Privileged experts bound what is possible: 57/60 — and a hand-written RGB controller nearly matches them with 58/60."),
    ("02", "Offline error misleads: ridge beats the hold baseline on every task, yet succeeds in 0 of 60 closed-loop episodes."),
    ("03", "Next: action-chunked learned RGB policies, physical trials, and the barrier + instruction sort to test long-horizon, instruction-conditioned control."),
]
y = 1.95
for number, text in takeaways:
    card(slide, 0.8, y, 11.73, 1.16, fill=RGBColor(0x1F, 0x3E, 0x4A), line=None)
    tb(slide, 1.08, y + 0.22, 1.0, 0.7, number, size=30, color=TEAL_MID, bold=True)
    tb(slide, 2.15, y + 0.2, 10.1, 0.8, text, size=15.5, color=WHITE, spacing=1.08, anchor=MSO_ANCHOR.MIDDLE)
    y += 1.32
tb(slide, 0.8, 6.3, 8.0, 0.5, "Thank you — questions?", size=24, color=WHITE, bold=True)
tb(slide, 0.8, 6.86, 11.8, 0.3,
   "Yikang Li · Hongde Hao · Lixi Ye · Luotian Huang   |   Embodied Artificial Intelligence 2026 · Track 1 · 30 December 2026",
   size=10.5, color=TEAL_MID)
NOTES[15] = ("【12:40–13:00】三点总结。第一，特权专家给出上界 57/60，手写 RGB 控制器 58/60，几乎追平；"
             "第二，离线误差会骗人，ridge 每个任务都比保持基线好，闭环却 0/60；"
             "第三，接下来做动作分块的学习型 RGB 策略、真机尝试，以及带障碍和指令的分拣任务。谢谢大家，欢迎提问。")

for index, slide in enumerate(prs.slides, start=1):
    notes(slide, NOTES[index])

prs.core_properties.title = "Visual Control of SO-101 Manipulation"
prs.core_properties.author = "Yikang Li, Hongde Hao, Lixi Ye, Luotian Huang"
prs.core_properties.subject = "Embodied Artificial Intelligence 2026 · Track 1 · final presentation, 30 December 2026"
prs.save(OUT)
print("wrote", OUT, f"({OUT.stat().st_size / 1e6:.2f} MB, {len(prs.slides)} slides)")

# speaker notes markdown
titles = [
    "Title", "Motivation", "Related work", "Device & simulator", "Tasks & criteria",
    "Evaluation protocol", "Methods: three policies", "Results: charts", "Results: full table",
    "Simulation video: Lift expert", "Comparison video: expert vs ridge",
    "Strengths & weaknesses", "Improvements & plan", "Team contributions", "Takeaways",
]
lines = ["# Classroom presentation speaker notes", "",
         "English slides, Chinese script. Target: about 13 minutes plus Q&A. Timestamps are cumulative.", ""]
for i, title in enumerate(titles, start=1):
    lines += [f"## Slide {i:02d} · {title}", "", NOTES[i], ""]
(PRESENTATION / "speaker-notes.md").write_text("\n".join(lines), encoding="utf-8")
print("wrote", PRESENTATION / "speaker-notes.md")
