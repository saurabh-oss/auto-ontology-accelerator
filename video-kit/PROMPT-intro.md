<!-- Paste everything below this line into a new Claude session opened in the repository folder. -->

I'd like you to produce a finished explainer video from material that is already prepared in this repository, under `video-kit/`. Everything that goes on screen has been captured and written, and I have recorded the narration; the work is to assemble it, animate it and time it to my voice.

## What the video is

It is the first of three videos about an open-source project, Auto Ontology Accelerator. It explains, for a technical leader who has not seen either project, what an ontology is, why AI agents need one, what NVIDIA Auto Ontology does, what this project adds on top of it, and why an enterprise would use it. It has no terminal output; the second video (`video-kit/employee-experience/`) shows a real run. It runs about seven and a half minutes, or as long as my recording. This session is only for this first video.

The viewer is sceptical of agent demos. The video earns their trust by being specific and by saying plainly what is not done, so nothing on screen may be invented, and the paragraph about the project's limits in scene I7 is given the same pace as everything else.

## Where everything is

- `video-kit/intro/SCRIPT.md` is the source of truth: for each scene, the narration, the pictures in order, the words on screen, and notes. It ends with the B-roll list, the motion graphics with their exact words and figures, and a table saying where every fact comes from.
- `video-kit/STYLE.md` covers the look (colours and typefaces taken from the project website), pacing, how to treat each kind of picture, the labels that must appear, and what not to do.
- `video-kit/ASSETS.md` describes every picture. `video-kit/shared/manifest.json` is the same list for a program.
- `video-kit/shared/ui/`, `shared/site/`, `shared/approvals/` and `shared/diagrams/` hold NVIDIA Auto Ontology's screens, website frames, the gateway's approval page and diagrams. Each diagram has its mermaid source beside it as `.mmd`.
- `video-kit/audio/intro/` holds my recording of the narration: one file per scene, named by the scene's id (`I1`, `I2`, ...), or one file for the whole video. The words are in `video-kit/intro/NARRATION.md`.
- `video-kit/README.md` explains how the material was captured, if you need to judge what a frame is evidence of.

Frames are 3840x2160, twice the size of the video frame, so there is room to push in without losing sharpness.

## What I want back

Put everything under `video-kit/out/intro/`:

1. `intro.mp4`: 1920x1080, 30 frames a second, H.264, with my narration and captions burned in.
2. `captions.srt`, timed to my recording, and `narration.txt`, the narration split by scene with each scene's start time in the finished video.
3. The source you rendered from, with a one-line command to render again, so I can change a line and re-render.
4. A short report: the approach and tools you chose, the final running time, every place you departed from the script and why, anything you could not do, and each B-roll slot with its timecode.

## How I'd approach it

Start by checking what this machine can do: ffmpeg, Node, Python, a headless browser. The material is stills, highlights, simple motion graphics and captions, so composing scenes in code and rendering them frame by frame suits it better than a timeline editor would. Choose what works here and tell me what you chose.

Three things I can already tell you:

- **Voice.** Use my recording and cut each scene to it: a scene lasts as long as its recording plus a short pause, whatever the script's estimate says. Time the captions to the words as I say them; where I said something slightly different from the script, the captions follow the script unless the meaning changed, and the report lists every such place. Do not generate or alter a voice. If the folder is empty, stop and ask me. Leave music out; I will add it.
- **B-roll.** You probably cannot generate footage. Where the script calls for a B-roll shot, hold the previous picture or use the motion graphic it names, and list the slot in your report so I can drop footage in later. Do not put placeholder cards in the video.
- **Diagrams and motion graphics.** Redrawing a diagram as a build is welcome, as long as every box, arrow and label matches its `.mmd` source and nothing is added. This video leans on motion graphics more than the others; build them from the exact words and figures in the script's table, in the style in `STYLE.md`.

## What has to hold

- **The frames are evidence, so use them as they are.** Do not retype what a screen shows as new text, because a retyped figure can drift.
- **Every figure on screen is one the script contains.** If you want a number that is not there, leave it out and tell me.
- **Highlights must land on the right thing.** Look at each frame before placing a highlight. After placing them, render a still at each highlighted moment and look at it.
- **The labels in `STYLE.md` appear where it says:** "Synthetic data: a fictional company" the first time numbers appear, "NVIDIA Auto Ontology, as published" the first time its screens appear, and the end-card line that this is an independent project not affiliated with NVIDIA or Databricks.
- **Two frames come with conditions.** The chat answer (`ui-chat-4-answer-top.png`) is shown only for the SQL beside the answer; do not show its result table or suggest the answer was right. The approval page (`shared/approvals/approvals-queue.png`) is from a test run; show it with its caption and do not zoom in on its figures.
- **This is a production task on finished material.** Please do not run the project's scripts or touch the running stack, do not change files outside `video-kit/out/`, and do not commit or push.

If something in the script cannot be staged as written, or looks wrong against the asset it names, keep the facts and change the staging, then say so in the report. If a fact looks wrong, stop and ask me before working around it.

## Checking the result

Before the full render, render one still per scene and compare each with the script. After the full render, check the running time, read the captions against the narration, check that sound and picture stay in step to the end, and look at a frame from each highlighted moment and each required label. In the report, say which of these checks you ran and what you found, including anything that is still approximate.
