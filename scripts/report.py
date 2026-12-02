"""Build the standalone Track 1 midterm PDF from the checked-in measurements."""

import argparse
import csv
import json
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


ROOT = Path(__file__).resolve().parents[1]
TASKS = ("lift", "stack", "sort")
METHODS = ("expert", "vision", "ridge")
ROLES = (
    ("A", "Platform, calibration, sensor interface and reproducible evaluation"),
    ("B", "Lift, reusable grasp control and the custom literature review"),
    ("C", "Stack stability, paired comparisons and failure analysis"),
    ("D", "Dual-arm Sort, instruction following and obstacle routing"),
)
INK = colors.HexColor("#172e39")
TEAL = colors.HexColor("#006e69")
MUTED = colors.HexColor("#49616a")
LIGHT = colors.HexColor("#eaf3f0")


def result_rows():
    """Count all paired attempts, including timeouts, and attach the offline MAE."""
    with (ROOT / "results/midterm-simulation.csv").open(encoding="utf-8", newline="") as stream:
        episodes = list(csv.DictReader(stream))
    expected_seeds = list(range(1000, 1020))
    if len(episodes) != len(TASKS) * len(expected_seeds):
        raise ValueError("Unexpected number of task layouts in the preliminary evidence")
    rows = []
    for task in TASKS:
        offline = json.loads((ROOT / "results" / f"{task}.json").read_text(encoding="utf-8"))
        runs = [row for row in episodes if row["task"] == task]
        if sorted(int(row["seed"]) for row in runs) != expected_seeds:
            raise ValueError(f"Expected each of the 20 preliminary seeds exactly once for {task}")
        scores = []
        for method in METHODS:
            wins = 0
            for row in runs:
                outcome = row[f"{method}_success"]
                steps = int(row[f"{method}_steps"])
                if (outcome not in ("true", "false") or not 1 <= steps <= 300
                        or (outcome == "false" and steps != 300)):
                    raise ValueError(f"Invalid {task}/{method} episode at seed {row['seed']}")
                wins += outcome == "true"
            scores.append(f"{wins}/{len(runs)}")
        rows.append([
            task.title(),
            f"{offline['train_episodes']} / {len(offline['test_episodes'])}",
            f"{offline['episode_macro_mae']['state_rgb']:.3f}",
            *scores,
        ])
    return rows


def build_midterm(output, members):
    fonts = Path(reportlab.__file__).resolve().parent / "fonts"
    pdfmetrics.registerFont(TTFont("Body", str(fonts / "Vera.ttf")))
    pdfmetrics.registerFont(TTFont("BodyBold", str(fonts / "VeraBd.ttf")))
    pdfmetrics.registerFontFamily("Body", normal="Body", bold="BodyBold")
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))

    output.parent.mkdir(parents=True, exist_ok=True)
    document = SimpleDocTemplate(
        str(output), pagesize=A4, leftMargin=45, rightMargin=45, topMargin=36, bottomMargin=33,
        title="Track 1 midterm report · Visual control of SO-101 manipulation",
        subject="Embodied Artificial Intelligence · 2 December 2026",
        author="Course team A/B/C/D · Prepared by Codex", invariant=1,
    )
    story = []

    def paragraph(value, size=10.3, leading=14.2, bold=False, color=INK, after=0):
        style = ParagraphStyle("body", fontName="BodyBold" if bold else "Body", fontSize=size,
                               leading=leading, textColor=color, spaceAfter=after,
                               allowWidows=0, allowOrphans=0)
        return Paragraph(value, style)

    def heading(value):
        story.extend([Spacer(1, 4), paragraph(value, 12.1, 15.3, True, TEAL, 3)])

    def table(headers, rows, widths, size):
        cells = [[paragraph(h, size, size + 2.8, True, colors.white) for h in headers]]
        cells.extend([paragraph(escape(v), size, size + 2.8) for v in row] for row in rows)
        grid = Table(cells, colWidths=widths, hAlign="LEFT")
        grid.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), INK),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [LIGHT, colors.white]),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 3.2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
        ]))
        story.extend([grid, Spacer(1, 4)])

    story.append(paragraph("EMBODIED ARTIFICIAL INTELLIGENCE 2026   /   TRACK 1 MIDTERM   /   02 DEC",
                           8.3, 11, True, TEAL, 5))
    story.append(paragraph("Visual control of SO-101 manipulation", 21.4, 26.3, True, after=5))
    story.append(paragraph(
        "We study whether RGB and joint feedback suffice for a right-arm lift, a stable red-on-green "
        "stack and two-arm color sorting. Our custom task asks the robot to follow either color-to-zone "
        "instruction while clearing a fixed barrier.", after=5))

    heading("Team and responsibilities")
    for (role, responsibility), name in zip(ROLES, members):
        label = f"<b>{role}</b>"
        if name != role:
            displayed_name = escape(name)
            if any(ord(char) > 255 for char in name):
                displayed_name = f'<font name="STSong-Light">{displayed_name}</font>'
            label += f" ({displayed_name})"
        story.append(paragraph(f"{label} &nbsp; {escape(responsibility)}", 9.5, 12.2, after=1.2))
    story.append(paragraph(
        "A–D identify the course roles. Codex implemented the simulation controllers, ran the experiments "
        "and prepared this report. The course supplied the robot assets and demonstration data.",
        9.0, 12.4, color=MUTED, after=5))

    heading("Implemented methods and preliminary results")
    story.append(paragraph(
        "The seeded Gymnasium environments import the course SO-101 geometry into MuJoCo. Experts use "
        "object poses and gripper contacts to grasp, transfer and release the cubes. The RGB controller "
        "locates the cubes from the front camera, uses the right wrist view for Stack, and sends bounded "
        "joint-position targets. The ridge baseline predicts the recorded command from the same frame’s "
        "front image and joint state.", 9.7, 13.2, after=5))
    table(["Task", "Train / test", "RGB ridge MAE", "Expert", "RGB control", "Ridge"],
          result_rows(), [59, 79, 100, 76, 88, 74], 9.1)
    story.append(paragraph(
        "The archived ridge fit uses the physical demonstration split shown above. Mean absolute error (MAE) "
        "is measured in native joint units. The three right columns count simulated successes out "
        "of all 20 matched starts (seeds 1000–1019, 300-step limit). We have run zero physical robot trials.",
        9.0, 12.1, color=MUTED, after=5))

    story.append(paragraph(
        "The RGB controller lifted the red cube on Stack seed 1010, then timed out before completing "
        "the stack. On Sort seed 1002, only one cube reached its goal. These layouts give us specific "
        "release and second-pick sequences to inspect.", 9.7, 13.2, after=5))

    heading("Remaining work and milestones")
    table(["When", "Owner and deliverable"], [
        ["Dec 3–9", "A checks the interface on a second machine. B/C/D replay one success and one timeout per task and document discrepancies."],
        ["Dec 10–16", "B checks grasp retention, C checks release stability, and D compares both instructions and barrier contacts. A verifies the frozen settings."],
        ["Week 14, tentative", "A confirms the course station and its feedback format. If a station slot is assigned, B/C/D log each trial and outcome during the 30-minute session."],
        ["Dec 17–30", "All roles reconcile simulation and available station evidence, prepare videos and present the results on Dec 30."],
        ["Jan 1–6, 2027", "B/C/D review results, assets and contributions. A verifies the final ZIP before the team submits it on Jan 6."],
    ], [112, 373], 8.8)
    story.append(paragraph("Course materials &nbsp; Project Announcement, §1 · Track 1 Real-World Details, §§2–4",
                           8.2, 10.5, color=MUTED))
    document.build(story)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--members", nargs=4, default=list("ABCD"), metavar=("A", "B", "C", "D"))
    parser.add_argument("--out", type=Path, default=ROOT / "reports/midterm.pdf")
    args = parser.parse_args()
    build_midterm(args.out, args.members)
    print(args.out)


if __name__ == "__main__":
    main()
