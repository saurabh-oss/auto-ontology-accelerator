# Video 0: Agents can answer. Can they act?

**Working title on screen:** Agents can answer. Can they act?
**Subtitle:** What an ontology is, what NVIDIA Auto Ontology does with one, and the decision layer this project adds
**Running time:** about 7:34 (1067 words of narration)
**Viewer:** a technical leader who has heard "ontology" and "semantic layer" but has not seen either project. Their question is: what problem is this, is it mine, and why would I use this rather than build it?
**The one thing they should remember:** an ontology tells an agent what the data means; acting on it needs three more things: a certified number, the owner's written limits, and a record of how people ruled. This project adds those three around NVIDIA Auto Ontology, unmodified.

This is the first of three videos. Video 1 (`../employee-experience/SCRIPT.md`) follows an onboarding agent through a real run. Video 2, on a semantic layer on Databricks, is still to be revised. This one has no terminal output: it explains, and points at the other two for proof.

Read `../STYLE.md` first. Asset paths below are relative to `video-kit/`. Every figure in the narration is in the table at the end, with its source.

## Scene list

| Scene | Starts at | Length | Words |
| --- | --- | --- | --- |
| I1. One question, four answers | 0:00 | 34 s | 78 |
| I2. What an ontology is | 0:34 | 54 s | 127 |
| I3. Why agents need one | 1:28 | 38 s | 88 |
| I4. What NVIDIA Auto Ontology does | 2:06 | 63 s | 149 |
| I5. From answers to actions | 3:09 | 55 s | 130 |
| I6. What this project adds | 4:04 | 110 s | 261 |
| I7. Why an enterprise would use it | 5:54 | 76 s | 181 |
| I8. Close | 7:10 | 23 s | 53 |
| **Whole video** | | **7:34** | **1067** |

Times assume 145 words a minute and a pause of a second and a half between scenes. They are computed from the narration below, so they move if the narration is edited; your recorded voice will change them again, and the video is cut to your recording.

## The scenes

### I1. One question, four answers

**Time:** starts 0:00, runs about 34 seconds (78 words)

> Ask a simple question of a company's data. How many customers do we have?
>
> In our sample data there are four honest answers. Two thousand five hundred accounts in the CRM. One thousand six hundred and four with any deal at all. One thousand two hundred and eighty-two with a signed deal. Eight hundred and fifty-six new customers won.
>
> None of these is a data error. Each one is a decision somebody made about what a word means.

**Picture**
1. Black, then the question types itself on the paper background: "How many customers do we have?"
2. Motion graphic `MG-I1`: four numbers appear one at a time as each is spoken, each with its definition under it.
3. On "a decision somebody made", cut to `shared/site/site-same-word.png`, slow push-in.

**Text on screen:** "Synthetic data: a fictional company" (first time numbers appear), then "Same word. Four correct numbers."

**Notes:** no project name yet. Start on the problem.

### I2. What an ontology is

**Time:** starts 0:34, runs about 54 seconds (127 words)

> An ontology is where those decisions are written down. It is the agreed map between the words people use and the data machines store.
>
> Data is stored for machines. Tables and columns get short, cryptic names. People ask about revenue, customers and overdue tasks.
>
> For every business word, an ontology answers six questions. What does it mean? Where does it live? What is it connected to? How is it calculated? Where did this answer come from? And can I trust it?
>
> Think of your first week in a new job. You can open every spreadsheet, but nobody has told you that an active customer excludes trials, or that revenue only counts once a deal is signed. An AI agent starts every single question as that new hire.

**Picture**
1. `shared/site/site-decoder-1-cryptic.png`: hold on the cryptic table and column names.
2. Motion graphic `MG-I2`: the six questions, stacked, each appearing as it is spoken.
3. `shared/site/site-section-basics.png`: highlight the "first week in a new job" box as the last paragraph is spoken.

**Text on screen:** "Ontology: the agreed map between business words and data"

### I3. Why agents need one

**Time:** starts 1:28, runs about 38 seconds (88 words)

> People handle this by asking a colleague. An agent does not ask. It picks a meaning, writes a query that runs, and gives a confident answer.
>
> Here is one from our sample data. A natural-looking query for one campaign's return on ad spend gives thirteen point five five. The correct figure is three point five four. The query ran without an error. It joined daily spend to conversions row by row, and counted the same spend many times over.
>
> Nothing in the answer tells you it is wrong.

**Picture**
1. B-roll `BR-I1` (a person at a desk turning to ask a colleague), 3 seconds, under the first sentence. Optional.
2. `shared/site/site-trap-1.png` ("Join fan-out"): highlight the wrong figure, then the certified one.
3. Motion graphic `MG-I3`: "13.55×" in red, "3.54×" in green, one second of silence after both are on screen.

**Text on screen:** "A query that runs is not a query that is right."

### I4. What NVIDIA Auto Ontology does

**Time:** starts 2:06, runs about 63 seconds (149 words)

> Writing an ontology by hand means interviews, spreadsheets and constant upkeep. NVIDIA Auto Ontology is an open-source library that drafts one automatically, from the databases themselves.
>
> It reads the catalog: tables, columns, keys and sample values. A model names the business terms, describes each column, infers the joins, and flags personal data. Then experts test the draft, correct it, and certify what they trust. Experts review instead of write.
>
> When a question comes in, the agent looks up the terms and certified formulas it needs, writes SQL that is checked against the catalog, and returns the answer with its SQL and steps, so a person can verify it. Any agent can use it, through MCP, a command line or an API.
>
> On our sample warehouse, with a free API key, it turned eight cryptic tables into eight business terms, fifty-seven column descriptions and seven joins, in about thirteen minutes.

**Picture**
1. `shared/site/site-decoder-1-cryptic.png`, then cut to `shared/site/site-decoder-2-ontology.png` on "names the business terms": the same table before and after.
2. `shared/ui/ui-02-glossary.png`, slow push-in. Caption: "NVIDIA Auto Ontology, as published".
3. `shared/ui/ui-graph-2-terms.png` on "infers the joins".
4. `shared/ui/ui-term-campaign-certified.png` on "certify what they trust": highlight the `[certified: marketing_kpis.yaml]` marks.
5. `shared/ui/ui-chat-4-answer-top.png` on "returns the answer with its SQL": highlight the SQL block only. Caption: "The answer comes back with its SQL".
6. Motion graphic `MG-I4`: "8 tables → 8 terms · 57 column descriptions · 7 joins · about 13 minutes".

**Text on screen:** "NVIDIA Auto Ontology: open source, Apache-2.0"

**Notes:** the chat answer in step 5 is the one discussed in Video 2 as incomplete (it left out a campaign). Here it is shown only for the SQL beside the answer; do not show its result table or say the answer was right.

### I5. From answers to actions

**Time:** starts 3:09, runs about 55 seconds (130 words)

> That solves meaning, for questions. But agents are now asked to act: to move budget, raise a ticket, change something in another system. Auto Ontology is read-only by design. Anything that acts is left to you.
>
> And the moment an answer is about to become an action, three new questions arrive. Is the number the agent acted on the certified one? Who allowed it to do this, and up to what limit? And afterwards, can anyone show why it happened?
>
> The first question is not academic. With the ontology in place, our agent found the right tables every time. But once, it reworded a certified formula and dropped the rule that only signed deals count. It reported five point five three, where the certified answer is four point zero five.

**Picture**
1. `shared/site/site-section-why.png`: the left card ("What you already get") at full brightness, the right card dimmed. On "Anything that acts is left to you", bring up the "Then an agent wants to act" tag.
2. Motion graphic `MG-I5`: the three questions, stacked: "Is the number certified?" / "Who allowed it, and up to what?" / "Can anyone show why?"
3. `shared/site/site-levels-2.png` ("+ NVIDIA Auto Ontology"): highlight the example line with 5.53 and 4.05.

**Text on screen:** "Answers are read-only. Actions are not."

### I6. What this project adds

**Time:** starts 4:04, runs about 110 seconds (261 words)

> This project is built for that stretch. We call it a decision layer for enterprise agents. It wraps NVIDIA Auto Ontology exactly as published, and adds four things.
>
> First, one door. Every agent gets its own named identity, never an administrator, and every request passes a gateway that checks who is calling and how much they have used, and writes it to an audit log.
>
> Second, certified numbers. Each KPI is written as complete SQL with the value it must produce, and the wrong but plausible queries it must not be confused with. Thirteen definitions and six traps are checked on every change, with no model involved. When an agent proposes an action, the gateway compares the figures it rests on with the certified result, and checks that its SQL keeps every certified rule.
>
> Third, the owner's limits, as tested code. What an agent may do alone is written by the business owner in a policy file, with scenarios that must be allowed, escalated or refused. Three actions, fifty-four checks, and a limit that no scenario trips fails the build. Anything outside the limits waits for a named approver, at a command line or on an approval page. Nothing approves its own proposal, and the same action is decided once, however often the agent runs.
>
> Fourth, autonomy that is earned. A new action starts in shadow mode: people rule on everything, while the gateway records what it would have done. A scorecard shows how often people agreed, and a new limit can be replayed against that history before anyone widens it.

**Picture**
1. `shared/diagrams/architecture-overview.png`, redrawn as a build: NVIDIA Auto Ontology first, labelled "unmodified", then the gateway in front of it, then the agents and the approver.
2. "One door": `shared/site/site-gateway-2.png` ("Spoofed identity"), captioned "Project website: the identity check".
3. "Certified numbers": `shared/site/site-policy-drift.png`: highlight the line naming the missing filter.
4. "The owner's limits": `shared/site/site-section-policy.png`, then `shared/approvals/approvals-queue.png` on "on an approval page". Caption on the approval page: "The gateway's approval page (from a test run)".
5. "Earned": `shared/site/site-earn-live.png`, then `shared/site/site-earn-candidate.png`.
6. Motion graphic `MG-I6` builds through the scene, one line per point: "One door" / "Certified numbers" / "The owner's limits, tested" / "Autonomy earned from a record".

**Text on screen:** the `MG-I6` lines, then "13 definitions · 6 traps" and "3 actions · 54 checks" as they are spoken.

**Notes:** the approval page frame shows a marketing request, made in a test run by a test account; its figures are not discussed in the narration, so do not zoom in on them. The two `site-earn` frames show the website's recorded example; do not put a number from them on screen.

### I7. Why an enterprise would use it

**Time:** starts 5:54, runs about 76 seconds (181 words)

> Why use this rather than build it? Because this stretch is the same for every team, and it is the part a security review and a business owner will ask about first.
>
> The reusable unit is a workflow contract. A workflow is four small files a business owner can read: a KPI pack, a policy, a short agent, and a contract that ties them together and is rehearsed on every change. Our second workflow, for employee onboarding, was added this way, with no change to the gateway.
>
> NVIDIA's project stays untouched and pinned to one version, so its improvements stay yours to take. This runs on one machine with Docker, and has run on a Kubernetes test cluster from a Helm chart installed beside NVIDIA's own. The gateway has a hundred and ninety-three tests, and can send its traces to any OpenTelemetry collector.
>
> And it says plainly what it is: a proof of concept. The data is synthetic, actions stop at a dry run, and nothing has run on Databricks yet. A file in the repository lists what is still open.

**Picture**
1. `shared/site/site-contract-1.png` to `site-contract-4.png`, cutting on "a KPI pack, a policy, a short agent, and a contract".
2. Motion graphic `MG-I7`: four file shapes slide in behind one gateway shape, labelled with the onboarding workflow's real paths: `semantic-packs/employee_experience.yaml`, `policies/people_actions.yaml`, `agents/onboarding_unblocker_agent.py`, `workflows/onboarding_unblocker.yaml`.
3. `shared/site/site-section-quickstart.png` on "one machine with Docker".
4. `shared/site/site-honest-status.png`, slow pan across both columns, on the last paragraph.

**Text on screen:** "A workflow is four files. The gateway does not change." then "docs/GAPS.md: what is still open"

**Notes:** the limits are said in the same voice as the strengths. Do not speed up for the last paragraph.

### I8. Close

**Time:** starts 7:10, runs about 23 seconds (53 words)

> So: Auto Ontology gives an agent a map of what your data means. This project adds the rules of the road, and a driving record.
>
> The next video follows one agent through a real run, across HR, IT, identity and learning systems. Another shows where this sits beside a semantic layer on Databricks.

**Picture**
1. Motion graphic `MG-I8`: a map icon labelled "NVIDIA Auto Ontology: what the data means", then beside it "This project: the rules of the road, and a driving record".
2. End card.

**Text on screen (end card):**
- Agents propose. Proof and policy decide.
- github.com/saurabh-oss/auto-ontology-accelerator
- saurabh-oss.github.io/auto-ontology-accelerator
- An independent open-source project. Not affiliated with NVIDIA or Databricks.

## A shorter cut (about three and a half minutes)

Keep I1, I5, I6 and I8. Carry one line from each dropped scene into the scene after it:

- At the start of I5, add: "An ontology is the agreed map between business words and data. NVIDIA Auto Ontology drafts one from your databases, lets experts certify it, and answers questions with the SQL shown."
- In I6, keep the first paragraph and the first sentence of each of the four points, and drop the rest of each.

## B-roll

Each description works as a prompt for a video generator or as a stock search. Follow the rules in `../STYLE.md`: no invented screens, no recognisable people, no logos.

| Id | Used in | Shot | Length |
| --- | --- | --- | --- |
| `BR-I1` | I3, optional | Over the shoulder of a person at a desk turning toward a colleague out of frame, as if to ask something. Faces not visible. Any screen in frame is out of focus and unreadable. | 3 s |
| `BR-I2` | I5, optional | A hand hovering over a large physical switch on a plain panel, not pressing it. Neutral colours, no labels. | 3 s |

## Motion graphics

| Id | Used in | What it shows | Exact words and figures |
| --- | --- | --- | --- |
| `MG-I1` | I1 | Four numbers, each with its definition | 2,500 "accounts in the CRM" / 1,604 "with any deal, even a forecast" / 1,282 "with a signed deal" / 856 "new customers won" |
| `MG-I2` | I2 | Six questions, stacked | What does it mean? / Where is it? / What is it connected to? / How is it calculated? / Where did it come from? / Can I trust it? |
| `MG-I3` | I3 | Wrong beside certified | "ROAS for one campaign: 13.55× (a query that runs). Certified: 3.54×." |
| `MG-I4` | I4 | What Auto Ontology produced here | "8 tables → 8 terms · 57 column descriptions · 7 joins · about 13 minutes on a free key" |
| `MG-I5` | I5 | Three questions, stacked | Is the number certified? / Who allowed it, and up to what? / Can anyone show why? |
| `MG-I6` | I6 | Four lines, built one at a time | One door / Certified numbers / The owner's limits, tested / Autonomy earned from a record |
| `MG-I7` | I7 | Four files behind one gateway | The four paths listed in I7 |
| `MG-I8` | I8 | Map, and rules of the road | "NVIDIA Auto Ontology: what the data means" / "This project: the rules of the road, and a driving record" |

## Facts used, and where each comes from

| Statement in the narration | Source |
| --- | --- |
| Customers: 2,500 / 1,604 / 1,282 / 856 | `docs/CONCEPTS.md` section 2; `shared/site/site-same-word.png` |
| The six questions; the new-hire analogy | `docs/CONCEPTS.md` section 1; `shared/site/site-section-basics.png` |
| ROAS 13.55 against certified 3.54, from a row-by-row join | `docs/CONCEPTS.md` section 4, level 1; `shared/site/site-trap-1.png`; `employee-experience/terminal/a01-verify-packs.txt` (13.552 against 3.5386) |
| What Auto Ontology does: reads the catalog, drafts terms, columns, joins, flags personal data; experts certify; SQL checked against the catalog; answer with SQL and steps; MCP, CLI and API; Apache-2.0 | `docs/CONCEPTS.md` section 3; `upstream/auto-ontology/README.md` at the pinned commit |
| 8 tables, 8 terms, 57 column descriptions, 7 joins, about 13 minutes on a free key | `docs/CONCEPTS.md` section 3; README "What has been verified" |
| Read-only by design | README "What it adds" table |
| Reworded formula: 5.53 against certified 4.05 | `docs/CONCEPTS.md` section 4, level 2; `shared/site/site-levels-2.png` |
| 13 definitions and 6 traps | `employee-experience/terminal/a01-verify-packs.txt` |
| 3 actions, 54 checks; every limit tripped | `employee-experience/terminal/a02-verify-policies.txt` (last line) |
| Answers compared with the certified result; SQL checked against certified rules | README "What it adds"; `employee-experience/terminal/a02-verify-policies.txt` ("disagrees with the certified metric", "without the certified filter(s)") |
| Approval page | `shared/approvals/approvals-queue.png`; `docs/PRODUCTION.md`, "The approval page" |
| Decided once; shadow mode; scorecard; replay | `employee-experience/terminal/a09-run-again.txt`, `a10-scorecard.txt`, `a12-replay.txt` |
| Second workflow added with no gateway change | README "Why it is called an accelerator"; `docs/DEMO.md` |
| Pinned upstream, unmodified | `upstream.lock`; `CLAUDE.md` rule 1 |
| Kubernetes test cluster, Helm chart beside NVIDIA's | README status note; `docs/KUBERNETES.md` |
| 193 gateway tests; OpenTelemetry | README "What has been verified" |
| Synthetic data, dry-run actions, nothing run on Databricks | README status note; `docs/GAPS.md` |
