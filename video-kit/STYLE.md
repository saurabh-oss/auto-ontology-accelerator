# How the videos should look, sound and be cut

This applies to all three videos. Each script adds only what is specific to it.

## The viewer

A senior technical leader who decides whether a team should spend time on this. They know what an AI agent, a data warehouse and a semantic layer are. They have not seen this project, and they are sceptical of agent demos because most of them stop before anything is at stake.

They should finish the video able to repeat the idea in one sentence, and knowing exactly what has and has not been proven.

## Tone

- Plain and specific. A colleague explaining what they built, not a launch film.
- Numbers and names over adjectives. "Eleven overdue tasks in the identity system", not "significant backlog".
- The limits are stated in the same voice as the strengths, and never hurried.
- No hype words, no countdown energy, no "revolutionary". No jokes at anyone's expense.

## Format

| | |
| --- | --- |
| Frame | 1920x1080, 30 frames a second, 16:9 |
| Sound | One narrator, calm, about 145 words a minute. Quiet instrumental bed under it, no vocals, lowered further while a terminal is on screen |
| Captions | The narration as subtitles, always on. Many viewers watch without sound |
| Length | Each script gives its own running time and a shorter cut |

## Look

The project website sets the look. Use its colours and typefaces so the video, the website and the README read as one thing.

| Use | Value |
| --- | --- |
| Background | `#fbfaf6` (warm paper), panels `#ffffff`, tinted bands `#f4f2ea` |
| Text | `#131820`, secondary `#3a4350`, muted `#667085` |
| Accent (allowed, verified, certified) | `#0b8f63`, deep `#066247`, soft `#dff5ea` |
| Waits for a person (ESCALATE) | `#b45309` on `#fdf0d5` |
| Refused (DENY) or wrong answer | `#c62828` on `#fde8e6` |
| Secondary accent | `#4f46e5` on `#e8e7ff` |
| Headings | Space Grotesk, 600 or 700 |
| Body and captions | Inter, 400 to 600 |
| Code, commands, numbers from a terminal | JetBrains Mono |
| Corners and shadows | 16 px radius, soft shadow, thin `#e6e2d6` borders |

Dark frames (terminal `#0c0c0c`, editor `#1e1e1e`) sit on the paper background as a window with rounded corners and a shadow, or fill the screen. Do not recolour them.

## The four kinds of picture, and how to treat each

**1. Terminal frames** (`*/frames/term-*.png`). These are the proof. Each is a rendering of real output; the text is beside it in `terminal/`.

- Give the viewer time to read: at least 4 seconds for a short capture, longer when the narration points at a line.
- Point at one thing at a time. Dim the rest of the frame to about 35% and leave the line being discussed at full brightness, or draw a thin accent-coloured box around it. The script says which line.
- A command may be shown being typed, using the text in `commands.tsv`, before cutting to the frame with its output. Do not animate output that was not printed.
- For captures with several pages, either cut between pages or scroll the `-full` picture slowly. Never scroll faster than someone can read.
- Do not crop so tightly that the prompt and command disappear. The command is part of the evidence.

**2. Files on screen** (`*/frames/code-*.png`). The repository's own files with their real line numbers. Same rule: highlight the lines being read aloud, dim the rest.

**3. Product screens** (`shared/ui/*.png` and `shared/site/*.png`). Show them in a simple browser frame on the paper background, or full screen. Slow push-ins and pans are fine. The web UI is NVIDIA's, unmodified; the first time it appears, caption it "NVIDIA Auto Ontology, as published".

**4. Diagrams** (`shared/diagrams/*.png`, with their source in `.mmd`). These may be redrawn as animation in the video's own style, building one box at a time as the narration names it. Keep every box, arrow and label that is in the source, and add none.

## On-screen text

- A scene has at most one headline and one supporting line on screen at a time.
- Lower-third labels name what is being shown: the command, the file name, or "Project website".
- Every figure on screen is one that appears in this kit. If a figure is not in a script, a terminal capture or the asset index, it does not go in the video.
- Three badges recur and should look the same every time: `AUTO_EXECUTE` (accent green), `ESCALATE` (amber), `DENY` (red). They are the gateway's own words; do not rename them.

## Labels that must appear

| When | Label on screen |
| --- | --- |
| Any sketch frame (`code-sketch-*`) and the whole Databricks section built on them | "Sketch. Not run by this project." for as long as it is on screen |
| The first time an action is "carried out" in videos 0 and 1 | "Dry run: the gateway records the ticket it would send" |
| The first time an action is "carried out" in video 2 (captures of 10 December 2026) | "Simulated: writes a line to a file" |
| The first time the warehouse or its numbers appear | "Synthetic data: a fictional company" |
| Any B-roll that could be mistaken for the product | Do not use it. See below |
| End card | The repository address, the website address, and "An independent open-source project. Not affiliated with NVIDIA or Databricks." |

## B-roll

B-roll is for breathing space and for ideas that have no screen: four systems nobody owns, a queue of requests, a definition written down. It is never a substitute for evidence.

- Real-world texture or abstract motion only: desks, doors, labels, paper, light. No invented screens, dashboards or chat windows, because the viewer cannot tell them from the product.
- No recognisable people, no company logos, no readable text that is not ours.
- Short: 3 to 6 seconds a shot, and never under a sentence that states a result.
- If the footage is generated, say nothing that implies it was filmed at a real company.

Each script lists its B-roll with a description that works as a prompt for a video generator or as a stock-footage search.

## Motion graphics

Simple cards built from the facts in the scripts: a headline, a number, a three-step flow. Paper background, ink text, one accent. They build in under a second and hold still while the narrator speaks. Each script describes its own and gives the exact words and figures.

## Pacing

- Open on the problem within the first 20 seconds. The project's name can wait until the idea has landed.
- One idea per scene. When the narration moves on, the picture moves on.
- Leave about a second of silence after each of these: a wrong number beside a right one, a decision badge, and the list of limits.
- The limits scene is not a disclaimer to rush. Give it the same pace as the rest.

## Things not to do

- Do not invent output, numbers, quotes, customers or results.
- Do not show a decision id, a time or a figure that differs from the capture it comes from.
- Do not present the Databricks part as something that has been run.
- Do not imply endorsement by NVIDIA or Databricks.
- Do not add a call to "sign up" or "book a demo". The close is the repository address.
