"""Time each scene of a video script from its narration, and write the narration to record.

For each SCRIPT.md given (default: every */SCRIPT.md in video-kit), this
  - counts the words in each scene's narration (the lines starting with "> "),
  - writes a "**Time:**" line under each scene heading and the scene table,
    at 145 words a minute plus a pause of a second and a half per scene,
  - writes NARRATION.md beside it: only the words to be spoken, scene by scene,
    with each scene's id, so a recording can be made and named per scene.

Run it again after editing the narration. From the repository folder:
  docker run --rm -v "${PWD}:/w" -w /w python:3.12-slim python video-kit/tools/script_timing.py
"""
import re
import sys
from pathlib import Path

WPM, PAUSE = 145, 1.5
KIT = Path(__file__).resolve().parent.parent


def clock(seconds):
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def process(path):
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"\n\*\*Time:\*\* [^\n]*\n", "", text)
    parts = re.split(r"(?m)^(### ([A-Z]\d+)\. (.+))$", text)
    # parts: [before, heading, id, title, body, heading, id, title, body, ...]
    scenes, start = [], 0.0
    for i in range(1, len(parts), 4):
        body = parts[i + 3]
        cut = re.search(r"(?m)^## ", body)          # the last scene ends where the next section starts
        spoken = [line[2:] for line in (body[:cut.start()] if cut else body).splitlines() if line.startswith("> ")]
        words = len(" ".join(spoken).split())
        length = words / WPM * 60 + PAUSE
        scenes.append({"id": parts[i + 1], "title": parts[i + 2], "words": words, "start": start, "length": length,
                       "spoken": [line for line in (body[:cut.start()] if cut else body).splitlines()
                                  if line.startswith(">")]})
        parts[i + 3] = f"\n\n**Time:** starts {clock(start)}, runs about {round(length)} seconds ({words} words)" + body
        start += length
    text = parts[0] + "".join(parts[i] + parts[i + 3] for i in range(1, len(parts), 4))
    total_words = sum(s["words"] for s in scenes)
    table = ["| Scene | Starts at | Length | Words |", "| --- | --- | --- | --- |"]
    table += [f"| {s['id']}. {s['title']} | {clock(s['start'])} | {round(s['length'])} s | {s['words']} |" for s in scenes]
    table.append(f"| **Whole video** | | **{clock(start)}** | **{total_words}** |")
    text = re.sub(r"(?m)^\| Scene \| Starts at.*\n(?:\|.*\n)*", "__SCENE_TABLE__\n", text)
    text = text.replace("__SCENE_TABLE__", "\n".join(table))
    text = re.sub(r"about (__TOTAL_TIME__|\d+:\d\d) \((__TOTAL_WORDS__|\d+) words of narration\)",
                  f"about {clock(start)} ({total_words} words of narration)", text)
    path.write_bytes(text.encode("utf-8"))

    title = re.search(r"(?m)^# (.+)$", text).group(1)
    out = [f"# Narration: {title}", "",
           f"The words to record, scene by scene: {total_words} words, about {clock(start)} at {WPM} words a minute.",
           "Generated from SCRIPT.md by tools/script_timing.py; edit SCRIPT.md, not this file.", "",
           "Record each scene as its own file named by its id (for example `"
           + scenes[0]["id"] + ".wav`), or one file with a short pause between scenes.", ""]
    for s in scenes:
        out += [f"## {s['id']}. {s['title']}", "", f"*About {round(s['length'])} seconds.*", ""]
        out += [line[2:] if line.startswith("> ") else "" for line in s["spoken"]]
        out.append("")
    (path.parent / "NARRATION.md").write_bytes(("\n".join(out).rstrip() + "\n").encode("utf-8"))
    print(f"{path.relative_to(KIT)}: {len(scenes)} scenes, {total_words} words, about {clock(start)}")


for p in [Path(a) for a in sys.argv[1:]] or sorted(KIT.glob("*/SCRIPT.md")):
    if "semantic-layer" in str(p) and len(sys.argv) == 1:
        continue                                    # not revised yet; leave its hand-written times alone
    process(p)
