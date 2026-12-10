<!-- Paste everything below this line into a new Claude session opened in the repository folder. -->

I'd like you to produce a finished explainer video from material that is already prepared in this repository, under `video-kit/`. Everything that goes on screen has been captured and written; the work is to assemble it, animate it and time it well.

## What the video is

It explains an open-source project, Auto Ontology Accelerator, to someone who is putting a semantic layer over Unity Catalog on Databricks. Its argument is that their metric layer stays the source of truth, and that this project adds two things beside it: tests around each definition, and a check that an agent about to act used the definition. It runs about nine minutes. A second video on a different topic uses the same kit; this session is only for the semantic-layer one.

It will be shown to a senior leader who owns that semantic layer and will be listening for two things: whether this competes with what he is building, and whether any of it has run on Databricks. It does not compete, and it has not run there. The video earns his trust by showing real output and by saying plainly what is a sketch, so nothing on screen may be invented, and the Databricks section must never look like something that was run.

## Where everything is

- `video-kit/semantic-layer/SCRIPT.md` is the source of truth: for each scene, the narration, the pictures in order, the words on screen, and notes. It ends with the B-roll list, the motion graphics with their exact figures, and a table saying where every fact comes from.
- `video-kit/STYLE.md` covers the look (colours and typefaces taken from the project website), pacing, how to treat each kind of picture, the labels that must appear, and what not to do.
- `video-kit/ASSETS.md` describes every picture. `video-kit/shared/manifest.json` is the same list for a program.
- `video-kit/semantic-layer/frames/` holds the terminal and file frames. `terminal/` beside it holds the text of each terminal capture and `commands.tsv`, the commands as typed. Use the text to find which line a highlight belongs on.
- `video-kit/semantic-layer/sketch/` holds the two Databricks sketch files. They were written from Databricks' documentation and have not been run.
- `video-kit/shared/ui/`, `shared/site/` and `shared/diagrams/` hold product screens, website frames and diagrams. Each diagram has its mermaid source beside it as `.mmd`.
- `video-kit/README.md` explains how the material was captured, if you need to judge what a frame is evidence of.

Frames are 3840x2160, twice the size of the video frame, so there is room to push in without losing sharpness.

## What I want back

Put everything under `video-kit/out/semantic-layer/`:

1. `semantic-layer.mp4`: 1920x1080, 30 frames a second, H.264, with captions burned in.
2. `captions.srt` and `narration.txt`, the narration split by scene with each scene's start time, so a voice can be recorded against it.
3. The source you rendered from, with a one-line command to render again, so I can change a line and re-render.
4. A short report: the approach and tools you chose, the final running time, every place you departed from the script and why, anything you could not do, and each B-roll slot with its timecode.

## How I'd approach it

Start by checking what this machine can do: ffmpeg, Node, Python, a headless browser, any text-to-speech. The material is stills, highlights, simple motion graphics and captions, so composing scenes in code and rendering them frame by frame suits it better than a timeline editor would. Choose what works here and tell me what you chose.

Three things I can already tell you:

- **Voice.** If you have no way to generate narration audio, do not improvise one. Time each scene to its narration at about 145 words a minute, burn in the captions, and deliver the video without a voice track. I will record the narration against `narration.txt`. Leave music out as well; I will add it.
- **B-roll.** You probably cannot generate footage. Where the script calls for a B-roll shot, use the motion graphic it names as the alternative, or hold the previous picture, and list the slot in your report so I can drop footage in later. Do not put placeholder cards in the video.
- **Diagrams.** Redrawing a diagram as a build is welcome, as long as every box, arrow and label matches its `.mmd` source and nothing is added.

## What has to hold

- **The frames are evidence, so use them as they are.** Do not retype terminal output, SQL or code as new text, because a retyped figure can drift from what was printed. The one exception is typing a command from `commands.tsv` before cutting to its frame.
- **Every figure on screen is one the script or a capture contains.** If you want a number that is not there, leave it out and tell me.
- **Highlights must land on the right line.** Look at each frame before placing a highlight; do not estimate from line counts, because long lines wrap. After placing them, render a still at each highlighted moment and look at it.
- **"Sketch. Not run by this project." stays on screen for the whole of scene B9,** from its first frame to its last, including the diagram. A viewer who joins at that scene must not conclude the project runs on Databricks.
- **The other labels in `STYLE.md` appear where it says:** "Synthetic data: a fictional company", "Simulated: writes a line to a file", and the end-card line that this is an independent project not affiliated with NVIDIA or Databricks. The web UI is NVIDIA's own, unmodified; caption it "NVIDIA Auto Ontology, as published" the first time it appears.
- **Scene B5 puts two figures on screen that are not in the screenshot** (83.4% and "rank 37 of 48"). They come from `semantic-layer/terminal/b08-chat-answer-check.txt`. Show them on a separate card labelled "Checked against the warehouse", never drawn into the screenshot as if the product had displayed them.
- **Scene B7 shows a weakness on purpose.** A model-written query passed the check while computing a different number. Do not soften it, shorten it or cut it for time. The note in that scene says which part of the second terminal frame to leave out and why.
- **This is a production task on finished captures.** Please do not run the project's scripts or touch the running stack, do not change files outside `video-kit/out/`, and do not commit or push. In particular do not run `scripts/approve.ps1` or `scripts/demo.ps1`.

If something in the script cannot be staged as written, or looks wrong against the asset it names, keep the facts and change the staging, then say so in the report. If a fact looks wrong, stop and ask me before working around it.

## Checking the result

Before the full render, render one still per scene and compare each with the script. After the full render, check the running time, read the captions against the narration, and look at a frame from each highlighted moment and each required label. In the report, say which of these checks you ran and what you found, including anything that is still approximate.
