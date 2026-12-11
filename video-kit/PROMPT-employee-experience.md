<!-- Paste everything below this line into a new Claude session opened in the repository folder. -->

I'd like you to produce a finished explainer video from material that is already prepared in this repository, under `video-kit/`. Everything that goes on screen has been captured and written; the work is to assemble it, animate it and time it well.

## What the video is

It explains an open-source project, Auto Ontology Accelerator, to someone building AI agents that act across HR, IT, identity and learning systems. It follows one sample workflow, an onboarding agent, from the problem through a real run to the limits of what has been proven. It runs about ten minutes, or as long as my recording of the narration. It is the second of three videos: an introduction (`video-kit/intro/`) comes before it and a video on a semantic layer on Databricks after it. They share this kit; this session is only for the employee-experience one.

It will be shown to a senior director who is deciding whether their team should spend time on the project. They have seen plenty of agent demos and distrust them. The video earns their trust by showing real output and by being exact about what is a dry run or synthetic, so nothing on screen may be invented, and the scene about the project's limits matters as much as any other.

## Where everything is

- `video-kit/employee-experience/SCRIPT.md` is the source of truth: for each scene, the narration, the pictures in order, the words on screen, and notes. It ends with the B-roll list, the motion graphics with their exact figures, and a table saying where every fact comes from.
- `video-kit/STYLE.md` covers the look (colours and typefaces taken from the project website), pacing, how to treat each kind of picture, the labels that must appear, and what not to do.
- `video-kit/ASSETS.md` describes every picture. `video-kit/shared/manifest.json` is the same list for a program.
- `video-kit/employee-experience/frames/` holds the terminal and file frames. `terminal/` beside it holds the text of each terminal capture and `commands.tsv`, the commands as typed. Use the text to find which line a highlight belongs on.
- `video-kit/shared/ui/`, `shared/site/`, `shared/approvals/` and `shared/diagrams/` hold product screens, website frames, the gateway's approval page and diagrams. Each diagram has its mermaid source beside it as `.mmd`.
- `video-kit/audio/employee-experience/` holds my recording of the narration: one file per scene, named by the scene's id (`A1`, `A2`, ...), or one file for the whole video. The words are in `video-kit/employee-experience/NARRATION.md`.
- `video-kit/README.md` explains how the material was captured, if you need to judge what a frame is evidence of.

Frames are 3840x2160, twice the size of the video frame, so there is room to push in without losing sharpness.

## What I want back

Put everything under `video-kit/out/employee-experience/`:

1. `employee-experience.mp4`: 1920x1080, 30 frames a second, H.264, with captions burned in.
2. `captions.srt`, timed to my recording, and `narration.txt`, the narration split by scene with each scene's start time in the finished video.
3. The source you rendered from, with a one-line command to render again, so I can change a line and re-render.
4. A short report: the approach and tools you chose, the final running time, every place you departed from the script and why, anything you could not do, and each B-roll slot with its timecode.

## How I'd approach it

Start by checking what this machine can do: ffmpeg, Node, Python, a headless browser, any text-to-speech. The material is stills, highlights, simple motion graphics and captions, so composing scenes in code and rendering them frame by frame suits it better than a timeline editor would. Choose what works here and tell me what you chose.

Three things I can already tell you:

- **Voice.** Use my recording in `video-kit/audio/employee-experience/` and cut each scene to it: a scene lasts as long as its recording plus a short pause, whatever the script's estimate says. Time the captions to the words as I say them; where I said something slightly different from the script, the captions follow the script unless the meaning changed, and the report lists every such place. Do not generate or alter a voice. If the folder is empty, stop and ask me. Leave music out; I will add it.
- **B-roll.** You probably cannot generate footage. Where the script calls for a B-roll shot, use the motion graphic it names as the alternative, or hold the previous picture, and list the slot in your report so I can drop footage in later. Do not put placeholder cards in the video.
- **Diagrams.** Redrawing a diagram as a build is welcome, as long as every box, arrow and label matches its `.mmd` source and nothing is added.

## What has to hold

- **The frames are evidence, so use them as they are.** Do not retype terminal output or code as new text, because a retyped figure can drift from what was printed. The one exception is typing a command from `commands.tsv` before cutting to its frame.
- **Every figure on screen is one the script or a capture contains.** If you want a number that is not there, leave it out and tell me.
- **Highlights must land on the right line.** Look at each frame before placing a highlight; do not estimate from line counts, because long lines wrap. After placing them, render a still at each highlighted moment and look at it.
- **The labels in `STYLE.md` appear where it says:** "Synthetic data: a fictional company", "Dry run: the gateway records the ticket it would send", and the end-card line that this is an independent project not affiliated with NVIDIA or Databricks.
- **The approval page frame is from a different run.** `shared/approvals/approvals-queue.png` shows a marketing request from a test run. Show it only where the script says, with its caption, and do not zoom in on its figures.
- **Two captures must not be mixed up in scene A10.** The website panel shows an earlier run of four proposals; the terminal shows this run of six. The script's note explains how to keep them apart.
- **This is a production task on finished captures.** Please do not run the project's scripts or touch the running stack, do not change files outside `video-kit/out/`, and do not commit or push. In particular do not run `scripts/approve.ps1` or `scripts/demo.ps1`.

If something in the script cannot be staged as written, or looks wrong against the asset it names, keep the facts and change the staging, then say so in the report. If a fact looks wrong, stop and ask me before working around it.

## Checking the result

Before the full render, render one still per scene and compare each with the script. After the full render, check the running time, read the captions against the narration, and look at a frame from each highlighted moment and each required label. In the report, say which of these checks you ran and what you found, including anything that is still approximate.
