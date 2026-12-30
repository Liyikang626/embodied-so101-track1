"""Rebuild the talk from the editable PowerPoint layout, Markdown and media.

The layout archive keeps the native tables, original video actions, theme and
shape positions. It contains no videos, images or spoken script. Use --save-layout
after editing slide text/layout in PowerPoint, before rebuilding the package.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.dom.minidom import parseString
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
LAYOUT = ROOT / "scripts" / "classroom-layout.zip"
RUN = ROOT / "reproduction" / "mac-564fe3e"
MEDIA = {
    "image1.png": "figures/scene_sort.png",
    "image2.png": "figures/sim_vs_real_lift_front.png",
    "image3.png": "figures/calib_pose.png",
    "image4.png": "figures/scene_lift.png",
    "image5.png": "figures/scene_stack.png",
    "image6.png": "figures/fig_pipeline.png",
    "image7.png": "figures/fig_results.png",
    "image8.png": "video/lift_expert_poster.png",
    "image9.png": "video/lift_compare_poster.png",
    "routes.png": "../tasks/custom/results/custom_routes_schematic.png",
    "media1.mp4": "video/lift_expert_seed1000.mp4",
    "media2.mp4": "video/lift_expert_vs_ridge_seed1000.mp4",
}


def check_results():
    """Stop if a new experiment would contradict the talk's frozen numbers."""
    for task, expert, rgb in [("lift", 20, 20), ("stack", 15, 1), ("sort", 9, 2)]:
        for path, expected in [
            (RUN / f"expert-{task}.json", expert),
            (RUN / f"policy-{task}.json", rgb),
            (ROOT.parent / f"results/platform/ridge-{task}.json", 0),
        ]:
            rows = json.loads(path.read_text())["episodes"]
            if ([r["seed"] for r in rows] != list(range(1000, 1020))
                    or sum(r["success"] for r in rows) != expected):
                raise ValueError(f"Review the results and script before rebuilding: {path}")
    rows = json.loads((RUN / "custom.json").read_text())["episodes"]
    expected = {"replan": 8, "aware_straight": 1, "fixed_order": 1}
    if (Counter(r["method"] for r in rows if r["success"]) != expected
            or Counter(r["method"] for r in rows) != dict.fromkeys(expected, 22)):
        raise ValueError("Custom results changed. Review both versions of the talk.")


def note_lines(folder, count):
    sections = (folder / "speaker-notes.md").read_text(encoding="utf-8").split("\n## ")[1:]
    if len(sections) != count:
        raise ValueError(f"Expected {count} sections in speaker-notes.md")
    for i, section in enumerate(sections, 1):
        title, text = section.strip().split("\n", 1)
        if not title.startswith(f"{i:02}"):
            raise ValueError(f"Unexpected slide heading: {title}")
        body, source = text.strip().split("\n\n> ")
        yield f"ppt/notesSlides/notesSlide{i}.xml", body.split("\n\n") + [source]


def link_notes_master(parts):
    """Keynote needs an explicit notesMasterId even when the relationship exists."""
    rels = parseString(parts["ppt/_rels/presentation.xml.rels"])
    master, = [rel for rel in rels.getElementsByTagName("Relationship")
               if rel.getAttribute("Type").endswith("/notesMaster")]
    key = "ppt/presentation.xml"
    doc = parseString(parts[key])
    refs = doc.getElementsByTagName("p:notesMasterId")
    if refs:
        if len(refs) != 1 or refs[0].getAttribute("r:id") != master.getAttribute("Id"):
            raise ValueError("Inconsistent notes master relationship")
        return
    group = doc.createElement("p:notesMasterIdLst")
    ref = doc.createElement("p:notesMasterId")
    ref.setAttribute("r:id", master.getAttribute("Id"))
    group.appendChild(ref)
    slides = doc.getElementsByTagName("p:sldMasterIdLst")[0]
    slides.parentNode.insertBefore(group, slides.nextSibling)
    parts[key] = doc.toxml(encoding="utf-8")


def write_zip(output, parts):
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, delete=False) as tmp:
        with ZipFile(tmp, "w", ZIP_DEFLATED) as archive:
            for name, data in parts.items():
                archive.writestr(name, data)
    Path(tmp.name).replace(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save-layout", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--full", action="store_true", help="Rebuild the 16-slide reference version")
    args = parser.parse_args()
    check_results()
    folder = ROOT / "full" if args.full else ROOT
    deck = folder / "slides.pptx"
    layout = folder / "classroom-layout.zip" if args.full else LAYOUT
    with ZipFile(deck if args.save_layout else layout) as package:
        parts = {k: package.read(k) for k in package.namelist()}
    link_notes_master(parts)
    for name, source in MEDIA.items():
        if not args.full and name in {"image2.png", "image3.png", "image6.png"}:
            continue
        key = f"ppt/media/{name}"
        data = (ROOT / source).read_bytes()
        if args.save_layout:
            if parts.pop(key) != data:
                raise ValueError(f"Media changed or renumbered: {name}")
        else:
            parts[key] = data
    for path, lines in note_lines(folder, 16 if args.full else 9):
        doc = parseString(parts[path])
        runs = [t for t in doc.getElementsByTagName("a:t")
                if t.firstChild and t.firstChild.data not in ("Notes", "Sources")]
        if len(runs) != len(lines):
            raise ValueError(f"Keep the same paragraph count and notes format in {path}")
        for index, (node, line) in enumerate(zip(runs, lines)):
            node.firstChild.data = f"{{line{index}}}" if args.save_layout else line
        parts[path] = doc.toxml(encoding="utf-8")
    write_zip(layout if args.save_layout else (args.out or deck), parts)


if __name__ == "__main__":
    main()
