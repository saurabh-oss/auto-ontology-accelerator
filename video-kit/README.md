# Video kit

Everything needed to make two explainer videos about this project: the scripts, the pictures, and a prompt for the session that will assemble each video.

| Video | For | Script | Prompt | Length |
| --- | --- | --- | --- | --- |
| 1. An onboarding agent that has to earn its autonomy | Someone building agents that act across HR, IT, identity and learning systems | [employee-experience/SCRIPT.md](employee-experience/SCRIPT.md) | [PROMPT-employee-experience.md](PROMPT-employee-experience.md) | about 9 minutes |
| 2. The step after the semantic layer | Someone putting a semantic layer over Unity Catalog on Databricks | [semantic-layer/SCRIPT.md](semantic-layer/SCRIPT.md) | [PROMPT-semantic-layer.md](PROMPT-semantic-layer.md) | about 9 minutes |

Each script also gives a five-minute cut.

## What is in here

```text
video-kit/
├── README.md                     this page
├── STYLE.md                      look, pacing, labels that must appear, what not to do (both videos)
├── ASSETS.md                     every picture, what it shows, where it came from
├── PROMPT-employee-experience.md the prompt for the session that builds video 1
├── PROMPT-semantic-layer.md      the prompt for the session that builds video 2
├── employee-experience/
│   ├── SCRIPT.md                 narration, shot list, on-screen text, B-roll, motion graphics, sources
│   ├── terminal/                 text of each command's output, and commands.tsv
│   └── frames/                   terminal and file frames, 3840x2160
├── semantic-layer/
│   ├── SCRIPT.md
│   ├── terminal/
│   ├── frames/
│   └── sketch/                   the two Databricks sketch files (not run)
├── shared/
│   ├── ui/                       NVIDIA Auto Ontology's web interface, from the running stack
│   ├── site/                     the project website, every section and interactive state
│   ├── diagrams/                 architecture and sequence diagrams, with their mermaid source
│   ├── rehearsal-record/         the decision ledger, audit log and action log behind the captures
│   └── manifest.json             ASSETS.md as data
└── tools/                        the two scripts that rendered the frames
```

140 pictures in all.

## Making a video

1. Read the script and change anything you would say differently. The narration is written to be spoken; say it aloud once.
2. Open a new Claude session in the repository folder, choose the Fable model, and paste the contents of the prompt file.
3. The session writes its result to `video-kit/out/<video>/`: the video with captions burned in, a caption file, the narration by scene with start times, the source it rendered from, and a report.
4. Record the narration against `narration.txt`, or generate it with a voice tool, and lay it under the video. Add a quiet music bed.
5. Add B-roll if you want it. Each script lists the shots with descriptions that work as prompts for a video generator or as stock searches, and the session's report gives the timecode of each slot. The videos work without it.

The prompts tell the session not to invent a voice or footage. If you would like it to try a text-to-speech tool you have installed, say so when you paste the prompt.

## How the material was captured

All of it was captured on 10 December 2026 from the stack running on this machine, at commit `3f5614c`.

**Terminal output is real.** Each file in `terminal/` is what the command printed. Two things to know:

- The agent runs, rulings and scorecards went through a second copy of the gateway with an empty ledger, started from the same image and the same policy files as the live one. The live ledger still held earlier rehearsals, and emptying it (`scripts\demo.ps1 reset`) is yours to run. Inside the tools container the name `aoa-gateway` pointed at the copy, so the output reads exactly as it will on your screen. The copy has been removed. Its record is in `shared/rehearsal-record/`.
- The approval and the rejection in video 1 (`a06`, `a07`) were made by Claude, as the approver account, on that throwaway ledger, because you asked for the demo to be run. Nothing was ruled on in the live ledger.

Lines that Docker prints while starting a container ("Container ... Running") were left out.

**Terminal frames are renderings, not photographs.** Each `term-*.png` is the captured text set in a PowerShell-style window with the command as you would type it. The typeface is a fixed-width font from the rendering container, not Cascadia from your terminal. If you want frames from your own screen, run the commands in `commands.tsv` after a reset and take screenshots; the script's shot list still applies.

**File frames are the repository's files** with their real line numbers. The two frames with an amber "Sketch" badge are the files in `semantic-layer/sketch/`, which have not been run.

**Web UI frames are real.** A headless browser signed in to the local Auto Ontology as the local admin and opened each page. The chat answer is a live model answer and took 86 seconds. It left one conversation in that account's chat history, which you will see when you open the chat yourself.

**Website frames** come from `site/index.html` as it was published on 10 December 2026. The website has since gained a "Why an accelerator" section and the two use cases; run `tools/capture_site.py` again if you want frames of the page as it is now.

**Diagrams** are rendered from the mermaid blocks in `README.md`, `docs/DEMO.md`, `docs/WORKFLOWS.md` and `docs/ENTERPRISE_ADOPTION.md`.

## Three things the captures showed that are worth knowing

They are in the semantic-layer script because they are honest and they make the argument, but you should decide whether you want them in a video.

1. **The chat answered half the question** (scene B5). Asked for the top campaigns by ROAS and the ones over their budget cap, it returned the top ten with the certified filters in place, a budget column of zeros, and not the one campaign that is over its cap. `semantic-layer/terminal/b08-chat-answer-check.txt` has the check.
2. **A model-written query passed the evidence check while computing a different number** (scene B7). The marketing agent, asking Auto Ontology live, reported the earlier ROAS as 2.26 where the certified figure is 4.05, and a $4,276.77 shift ran unattended. The certified filters were present, so the guard passed. This is open gap R1 in `docs/GAPS.md`, seen in a real run.
3. **That live run took 5 minutes 41 seconds** for three questions on the free model tier. `docs/DEMO.md` already advises `-Evidence certified-sql` for a live demonstration; this is the reason.

## What was not captured

- Anything on Databricks. Nothing in this project has run there.
- Your own terminal window. See "Terminal frames are renderings" above.
- `scripts\demo.ps1 reset`. It has still not been run by anyone.
- Screen recordings. Everything is a still; motion comes from the edit.
- Narration audio, music and B-roll footage.

## Rendering frames again

After a new capture, or a change to a file shown on screen, from the repository folder:

```powershell
docker run --rm --ipc=host `
  -v "${PWD}:/w:ro" -v "${PWD}/video-kit:/k" `
  -v "${PWD}/video-kit/tools/render_frames.py:/render.py:ro" `
  mcr.microsoft.com/playwright/python:v1.49.0-noble `
  bash -c "pip install -q playwright==1.49.0; python /render.py"
```

`render_frames.py` rebuilds the terminal frames from `terminal/*.txt`, the file frames and the diagrams. `capture_site.py` rebuilds `shared/site/` the same way. Both write a partial manifest into `shared/`; `ASSETS.md` and `shared/manifest.json` were assembled by hand-run scripts and are not regenerated.

## Status

This folder is not committed. It is about 58 MB, most of it pictures, so decide whether it belongs in the repository, in a release, or outside git before adding it.
