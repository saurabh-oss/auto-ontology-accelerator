# Video 1: An onboarding agent that has to earn its autonomy

**Working title on screen:** Agents propose. Proof and policy decide.
**Subtitle:** A decision layer for agents that act across employee systems
**Running time:** about 9:47 (1371 words of narration)
**Viewer:** someone building agents that act across HR, IT, identity and learning systems. Their question is: how do I let an agent act across these systems without it doing damage, and how do I scale that to many workflows?
**The one thing they should remember:** the agent proposes; a gateway decides from a tested definition and the owner's written limits; and the agent is given more freedom only from a record of how people ruled.

This is the second of three videos. Video 0 (`../intro/SCRIPT.md`) explains what an ontology is, what NVIDIA Auto Ontology does and what this project adds; this one assumes it, recaps it in one scene (A3), and shows a real run. It also works on its own.

Read `../STYLE.md` first. Asset paths below are relative to `video-kit/`. Every figure in the narration comes from the captures in `employee-experience/terminal/`, made on 11 December 2026 (see `../README.md`).

## Scene list

| Scene | Starts at | Length | Words |
| --- | --- | --- | --- |
| A1. Cold open: four systems, no owner | 0:00 | 29 s | 66 |
| A2. The three questions | 0:29 | 37 s | 86 |
| A3. What it is built on | 1:06 | 27 s | 61 |
| A4. The design: one door, three files | 1:33 | 45 s | 104 |
| A5. Proof: what "overdue" means | 2:17 | 54 s | 127 |
| A6. Policy: the owner's limits, as tested code | 3:11 | 79 s | 187 |
| A7. The agent runs | 4:30 | 49 s | 115 |
| A8. A person rules | 5:19 | 52 s | 123 |
| A9. Run it again | 6:12 | 48 s | 113 |
| A10. Earning autonomy | 7:00 | 59 s | 139 |
| A11. How it was built | 7:59 | 49 s | 114 |
| A12. What this is, honestly | 8:48 | 40 s | 92 |
| A13. Close | 9:27 | 20 s | 44 |
| **Whole video** | | **9:47** | **1371** |

Times assume 145 words a minute and a pause of a second and a half between scenes. They are computed from the narration below, so they move if the narration is edited; your recorded voice will change them again, and the video is cut to your recording.

## The scenes

### A1. Cold open: four systems, no owner

**Time:** starts 0:00, runs about 29 seconds (66 words)

> A new hire starts on Monday. Their laptop is ordered in the IT service desk. Their accounts are created in the identity system. Their training is assigned in the learning system. Their paperwork sits in the HR system.
>
> Four systems, and nobody owns all four. So when a first week goes wrong, it is rarely one team's fault, and it is rarely anyone's job to notice.

**Picture**
1. B-roll `BR-A1` (the empty desk), 4 seconds.
2. Motion graphic `MG-A1`: four tiles appear one at a time as each system is named: IT service desk, Identity, Learning, HR system. No numbers yet.
3. On "nobody owns all four", a dashed outline is drawn around all four tiles with the label "Owner: ?".

**Text on screen:** "Four systems. No single owner."

**Notes:** no project name, no logo. Start on the situation.

### A2. The three questions

**Time:** starts 0:29, runs about 37 seconds (86 words)

> That is a good job for an AI agent. It can look across all four systems every hour and never get bored.
>
> But noticing is the easy half. The moment the agent wants to do something about it, three questions arrive. Is the number it acted on right? Who said it was allowed to? And afterwards, can anyone show why it happened?
>
> This video follows one agent through all three, in a real run. The idea fits in one line: agents propose; proof and policy decide.

**Picture**
1. `MG-A1` continues: a small agent marker sweeps across the four tiles.
2. Motion graphic `MG-A2`: the three questions appear one under another, each as it is spoken.
3. Title card: "Agents propose. Proof and policy decide." Then `shared/site/site-00-hero.png` in a browser frame for 3 seconds.

**Text on screen:** the three questions, in these words: "Is the number right?" / "Who allowed it?" / "Can anyone show why?"

### A3. What it is built on

**Time:** starts 1:06, runs about 27 seconds (61 words)

> Underneath is NVIDIA Auto Ontology, used exactly as published. From our sample HR tables, with their cryptic column names, it drafted the business terms: Employee Master, Onboarding Task, Enrollment, and the joins between them.
>
> That tells an agent what the tables mean. It does not tell the agent what it is allowed to do. That is the part this project adds.

**Picture**
1. `shared/ui/ui-graph-2-terms.png`: highlight the left cluster, Employee Master and the terms joined to it. Caption: "NVIDIA Auto Ontology, as published".
2. `shared/ui/ui-term-onboarding-task.png` for 3 seconds.
3. `shared/diagrams/architecture-overview.png`: dim everything except the box labelled NVIDIA Auto Ontology, then bring up what surrounds it on "the part this project adds".

**Text on screen:** "Synthetic data: a fictional company" (first time data appears)

### A4. The design: one door, three files

**Time:** starts 1:33, runs about 45 seconds (104 words)

> Here is the whole design. The four systems of record load into a warehouse. Auto Ontology reads it, with permission to select and nothing else.
>
> The agent has its own named identity, and it is not an administrator. It never touches a system or the warehouse directly. Everything goes through one door: the gateway.
>
> Three plain files hold everything that is specific to onboarding. A KPI pack says what "overdue" means. A policy file says what the agent may do alone. A workflow contract says who owns the decision and who approves the rest. The gateway itself has no code that knows about onboarding.

**Picture**
1. `shared/diagrams/architecture-employee-experience.png`, redrawn as a build (source: `architecture-employee-experience.mmd`). Order: systems, warehouse, Auto Ontology, agent, gateway, approver, then the three files with their dotted lines.
2. On "one door", pulse the gateway box.
3. On "three plain files", bring the three file shapes forward and label them with their real paths.

**Text on screen:** `semantic-packs/employee_experience.yaml` / `policies/people_actions.yaml` / `workflows/onboarding_unblocker.yaml`

**Notes:** the dotted arrow from the gateway to the IT service desk, "4. carry out (a dry run here)", is the part that does not reach a real system. Keep it dotted and keep its label.

### A5. Proof: what "overdue" means

**Time:** starts 2:17, runs about 54 seconds (127 words)

> Start with the number. What does "overdue" mean? In this warehouse there is no overdue status. Overdue means a task that is still pending and past its due date.
>
> A person or a model could easily get that wrong, so we wrote the wrong versions down, as traps. One filters on a status that does not exist, and finds zero overdue tasks, where the true count is twenty-two. Another treats every pending task as overdue, and blames the HR system for seventeen tasks, when the real backlog is eleven tasks in the identity system.
>
> An agent acting on either would raise the wrong ticket in the wrong system. So the certified definition, its expected answer and both traps are checked on every change, with no model involved.

**Picture**
1. `employee-experience/frames/code-pack-guard.png`: highlight the two `require` lines.
2. Type the command `.\scripts\verify_packs.ps1`, then `employee-experience/frames/term-a01-verify-packs-p1.png`.
3. Highlight the line `trap: filters on a status value that does not exist -> {overdue_tasks: 0} (certified: {overdue_tasks: 22})`.
4. Highlight the line `trap: treats every pending task as overdue -> {sys_src_cd: HRIS, overdue_tasks: 17 ...} (certified: {sys_src_cd: IDP, overdue_tasks: 11 ...})`.
5. Motion graphic `MG-A3`: "0 / 22" and "HR system: 17 / Identity: 11", wrong figure in red, certified figure in green.
6. `employee-experience/frames/code-pack-metric.png` for 3 seconds as the last sentence is spoken.

**Text on screen:** "13 definitions and 6 traps, checked on every change"

### A6. Policy: the owner's limits, as tested code

**Time:** starts 3:11, runs about 79 seconds (187 words)

> Next, the limits. This file was written for the People Operations owner to read. Up to five overdue tasks in one system is a slip, and the agent may raise it alone. More than five is a backlog, and a person looks at it. A ticket that would name an employee always goes to a person. No more than three tickets a day. And one ticket per system, however often the agent runs.
>
> Three more lines matter. A proposal must cite the certified backlog, as the gateway itself counted it. A request nobody rules on expires after seventy-two hours. And the ticket is raised by the gateway, through a connector, never by the agent. For now, that connector is a dry run.
>
> And one word at the top: shadow. The action is new, so for now a person rules on everything, and the gateway records what it would have done.
>
> Every one of those limits has a test scenario in the same file. Across the three actions in this project, that is fifty-four checks, and if a limit is never tripped by a scenario, the build fails.

**Picture**
1. `employee-experience/frames/code-policy-action-p1.png` (lines 17 to 46): show it for 2 seconds (the action, who may propose it, who approves), then cut to `employee-experience/frames/code-policy-action-p2.png` (lines 37 to 66). Highlight, in step with the narration: `max: 5` (line 39), `names_individuals ... equals: false` (lines 44 to 46), `daily_count ... max: 3` (lines 47 and 48), `duplicate ... same: [system]` (lines 50 to 52), `answers ... Onboarding Backlog by System` (lines 57 to 59), `expires_after_hours: 72` (line 61), `execute ... dry_run: true` (lines 62 to 66).
2. On "one word at the top", cut back to `code-policy-action-p1.png` and highlight `mode: shadow` (line 25).
3. `employee-experience/frames/code-policy-scenarios-p1.png` for 3 seconds.
4. Type `.\scripts\verify_policies.ps1`, then `employee-experience/frames/term-a02-verify-policies-p5.png`: highlight the last line, "All policy scenarios pass and every bound is exercised."
5. `employee-experience/frames/term-a03-verify-workflows.png`: highlight the four rehearsal lines under `onboarding_unblocker`.

**Text on screen:** "Limits written by the owner. Not in a prompt." then "3 actions, 54 checks"

**Notes:** the line numbers are the ones printed in the frames. Check them against the frame before drawing a highlight; long lines do not wrap in these frames, but verify anyway.

### A7. The agent runs

**Time:** starts 4:30, runs about 49 seconds (115 words)

> Now run the agent. First it asks the gateway for the certified backlog. Identity: eleven overdue tasks. The service desk: five. Learning: four. HR: two.
>
> It proposes four tickets, each citing that answer. Then the gateway decides, not the agent. It checks the figures against the certified result, and the proposal against the owner's limits.
>
> The identity backlog is over the limit of five, so it goes to a person. The other three are inside every limit. Policy would have let them run. But the action is in shadow mode, so they wait for a person too, and the gateway notes what it would have done. Each request expires in seventy-two hours if nobody rules.

**Picture**
1. Type `.\scripts\run_agent.ps1 -Workflow onboarding_unblocker -Evidence certified-sql`.
2. `employee-experience/frames/term-a04-run-agent-p1.png`: highlight the four `finding:` lines one at a time. `MG-A1` returns as a small inset with the real counts filling in: 11, 5, 4, 2.
3. Highlight the IDP block: `decision: ESCALATE` and "11 overdue tasks in one system is a backlog, not a slip; the autonomous limit is 5."
4. Highlight an ITSM line: "Shadow mode: this would have been auto-executed. A human decides while the workflow earns autonomy."
5. Highlight "expires 2026-12-14T22:20:33Z" at the end of a `-> [Tier 3]` line.
6. `employee-experience/frames/term-a04-run-agent-p2.png` briefly for the remaining two.
7. Four `ESCALATE` badges settle beside the four tiles.

**Text on screen:** "The gateway decides. The agent does not."

### A8. A person rules

**Time:** starts 5:19, runs about 52 seconds (123 words)

> Here is the approver's queue. Each request carries its numbers, the answer it cites, its reason, and whether policy would have allowed it.
>
> The approver is a separate account with a separate role. The gateway refuses a ruling from the agent, from anyone without the approver role, and from whoever made the proposal. Approvers can rule at a command line, as here, or sign in to an approval page the gateway serves.
>
> We approve the HR ticket, and reject the learning one, because that team is already on it. Then exactly one action is carried out, the approved one, and the gateway carries it out, not the agent. Here that is a dry run: the gateway records the ticket it would have sent.

**Picture**
1. `employee-experience/frames/term-a05-approve-list-p1.png`: highlight "people.approver@example.com: 4 waiting", then one request: its `evidence_answers` entry, its `[shadow: policy would have allowed this]` tag, and "once approved, the gateway carries it out (its connector), not the agent".
2. `shared/approvals/approvals-queue.png` in a browser frame, 3 seconds, on "an approval page the gateway serves". Caption: "The gateway's approval page (from a test run)".
3. `employee-experience/frames/term-a06-approve.png`, then `employee-experience/frames/term-a07-reject.png`.
4. `employee-experience/frames/term-a08-resume.png`: highlight "-> executed by the gateway (dry run: would POST to tickets.example)" and "still waiting for a human: 2   rejected: 1".

**Text on screen:** "Nothing approves its own proposal." and, at the executed line, "Dry run: the gateway records the ticket it would send".

**Notes:** the approval page frame shows a marketing request from a test run, not this run; do not zoom in on its figures or put them in a caption. The rulings in this run were made at the command line.

### A9. Run it again

**Time:** starts 6:12, runs about 48 seconds (113 words)

> Now the step people do not expect. Run the agent again. It is on a schedule, and the problem has not gone away, so it finds the same four backlogs and proposes the same four tickets.
>
> This time nothing new is raised. Two requests are still waiting, so the gateway answers with the request that already exists. The one we rejected is refused for a day. The one that was carried out is refused too.
>
> The agent keeps no memory of its own. The gateway recognises the repeat from its ledger, which the agent cannot edit. We added this after re-running our own agent left the approval queue full of the same requests.

**Picture**
1. B-roll `BR-A4` (a clock, an office through a day), 3 seconds.
2. The same command typed again, then `employee-experience/frames/term-a09-run-again-p1.png`.
3. Highlight in the IDP block: "Already proposed: decision 2da783f3 for the same system IDP has been waiting for a human ... No new request was raised."
4. `employee-experience/frames/term-a09-run-again-p2.png`: highlight in the LMS block "was rejected by people.approver@example.com", then in the HRIS block "was carried out at 2026-12-11T22:21:28Z". Badges: two `ESCALATE` (same request), two `DENY`.
5. `employee-experience/frames/code-policy-action-p2.png`: lines 50 to 52, the `duplicate` rule, for 3 seconds.

**Text on screen:** "Decided once. However often the agent runs."

### A10. Earning autonomy

**Time:** starts 7:00, runs about 59 seconds (139 words)

> Everything you just saw is in the record. Six proposals. One approved, one rejected, two still waiting, one carried out. And the line that matters: of the proposals policy would have allowed, how often did a person agree?
>
> Here it is fifty percent, from two rulings, which is far too little to act on. Over a few weeks, that number becomes the case for letting the agent act alone, or the reason not to.
>
> And before anyone changes a limit, they can replay the change against history. This candidate policy switches shadow mode off and raises the limit from five to twelve. The replay says four proposals would be decided the same. One would now run with no person involved, and nobody has ruled on that one yet. One would now go to a person. Nothing live was touched.

**Picture**
1. Type `.\scripts\autonomy.ps1`, then `employee-experience/frames/term-a10-scorecard.png`: highlight the `human rulings:` line, then `carried out:`, then the `shadow mode:` line last.
2. Motion graphic `MG-A4`: a dial marked "shadow" at one end and "enforce" at the other, needle at shadow, with "agreement 50% (2 rulings)" under it.
3. `employee-experience/frames/term-a11-candidate.png`, then `employee-experience/frames/term-a12-replay.png`: highlight each of the three result lines as it is read.
4. `shared/site/site-earn-live.png` then `shared/site/site-earn-candidate.png` as a closing picture of the idea.

**Text on screen:** "New actions start in shadow mode." then "Replay a new limit against the record before enforcing it."

**Notes:** the website panel in step 4 shows an earlier recorded run of four proposals, before anyone had ruled (2 the same, 1 newly unattended, 1 newly to a person). The terminal in step 3 is this run of six. Do not put the website's sentence about "4 proposals" on screen next to the terminal's "6". Label the website panel "Project website".

### A11. How it was built

**Time:** starts 7:59, runs about 49 seconds (114 words)

> A word on how this was built, because it shaped the design. The first version was scaffolded from a design conversation, before anyone had read the upstream code. A lot of it was wrong. Our first gateway trusted a header that said who the caller was, so anyone could claim to be anyone.
>
> We kept a file of everything that turned out wrong: what was fixed, and what is still open. It ships with the project.
>
> And the onboarding workflow you just watched was the second one we built. The first moves marketing budget. Adding the second took a definition, a policy, a small agent and a contract, and no change to the gateway.

**Picture**
1. `shared/site/site-gateway-2.png` (the spoofed identity being refused), captioned "Project website: the identity check as it works now".
2. `shared/site/site-honest-status.png`, slow pan across both columns.
3. `shared/site/site-contract-1.png` to `site-contract-4.png`, cutting on "a definition, a policy, a small agent and a contract".
4. `employee-experience/frames/code-agent-p1.png` for 3 seconds. Caption: "The whole onboarding agent: 74 lines, no thresholds".

**Text on screen:** "docs/GAPS.md: what was wrong, what is fixed, what is open"

**Notes:** check that `site-gateway-2.png` is the "Spoofed identity" state before using it; the asset index gives the label of each of the six.

### A12. What this is, honestly

**Time:** starts 8:48, runs about 40 seconds (92 words)

> So what is this, honestly? A proof of concept. The warehouse is synthetic. The ticket is a dry run: the gateway records what it would send, and nothing is connected to Workday or ServiceNow. Approver roles come from the workflow contract, not from your directory, because Auto Ontology reports no groups. Some figures, like the agent's confidence, are still the agent's own word, checked only against limits. And actions about one named employee are not built.
>
> What is real is the control: the identity checks, the decisions, the approvals and the record.

**Picture**
1. Motion graphic `MG-A5`: a two-column card that fills in as each item is spoken.

| Real | Not real, or not built |
| --- | --- |
| Identity checks on every caller | The warehouse: synthetic |
| Policy decisions and approvals | The ticket: a dry run |
| Figures checked against the certified result | Workday, ServiceNow: not connected |
| Recognising repeats | Approver roles from your directory |
| The ledger and the replay | Figures no certified answer backs, such as confidence |
| Definitions, golden values, traps | Actions about a named employee |

**Text on screen:** the card itself. Hold it for two seconds after the narration ends.

**Notes:** same pace as every other scene.

### A13. Close

**Time:** starts 9:27, runs about 20 seconds (44 words)

> If you are building agents that act across your employee systems, the reusable part is this. Every workflow is four files a business owner can read, behind one door that decides. The code, and the list of what is still open, are on GitHub.

**Picture**
1. Motion graphic `MG-A6`: four file shapes (KPI, policy, agent, contract) slide in behind a single gateway shape.
2. End card.

**Text on screen (end card):**
- Agents propose. Proof and policy decide.
- github.com/saurabh-oss/auto-ontology-accelerator
- saurabh-oss.github.io/auto-ontology-accelerator
- An independent open-source project. Not affiliated with NVIDIA or Databricks.

## A shorter cut (about six and a half minutes)

Keep A1, A2, A5, A7, A8, A9, A10, A12 and A13. Drop A3, A4, A6 and A11, and carry their one essential line into the scene after:

- At the start of A5, add: "The agent works through one gateway, and three plain files hold everything specific to onboarding."
- At the start of A7, add: "The owner's limit is five overdue tasks, and the action is new, so it runs in shadow mode."

## B-roll

Each description works as a prompt for a video generator or as a stock search. Follow the rules in `../STYLE.md`: no invented screens, no recognisable people, no logos.

| Id | Used in | Shot | Length |
| --- | --- | --- | --- |
| `BR-A1` | A1 | A tidy empty desk on a first morning. A closed laptop box, a blank lanyard, a folded welcome card with no readable text. Soft window light from the left. Slow push-in. Nobody in frame. | 4 s |
| `BR-A2` | A1, optional | Four identical closed office doors along one corridor, seen straight on. Static, shallow depth of field. | 3 s |
| `BR-A4` | A9 | Time-lapse of daylight moving across an empty open-plan office, a wall clock in the corner of the frame. | 3 s |
| `BR-A5` | A10, optional | Close shot of a bound ledger: a hand turns one page of ruled paper. No readable writing. | 3 s |

## Motion graphics

| Id | Used in | What it shows | Exact words and figures |
| --- | --- | --- | --- |
| `MG-A1` | A1, A2, A7 | Four tiles in a row | IT service desk (ITSM), Identity (IDP), Learning (LMS), HR system (HRIS). In A7 the counts fill in: IDP 11, ITSM 5, LMS 4, HRIS 2 |
| `MG-A2` | A2 | Three questions, stacked | Is the number right? / Who allowed it? / Can anyone show why? |
| `MG-A3` | A5 | Wrong beside certified | "Status that does not exist: 0. Certified: 22." and "Every pending task: HR system, 17. Certified: Identity, 11." |
| `MG-A4` | A10 | A dial from shadow to enforce | "mode: shadow", "agreement 50% (2 rulings)" |
| `MG-A5` | A12 | Real / not real card | The table in A12 |
| `MG-A6` | A13 | Four files behind one gateway | KPI pack, policy, agent, contract |

## Facts used, and where each comes from

| Statement in the narration | Source in this kit |
| --- | --- |
| Terms Employee Master, Onboarding Task, Enrollment and their joins | `shared/ui/ui-graph-2-terms.png` |
| Traps: 0 against 22; HRIS 17 against IDP 11 | `terminal/a01-verify-packs.txt` |
| Limit 5, never name a person, 3 a day, one per system, cite the certified backlog, expiry 72 hours, gateway connector in dry run, shadow | `policies/people_actions.yaml` lines 17 to 66 (`code-policy-action`) |
| 13 definitions, 6 traps; 3 actions, 54 checks | `terminal/a01-verify-packs.txt`, `terminal/a02-verify-policies.txt` |
| The agent asks the gateway for the certified backlog; four findings 11, 5, 4, 2; four ESCALATE decisions, each expiring | `terminal/a04-run-agent.txt`; `shared/rehearsal-record/2026-12-11-employee-experience/audit.jsonl` (the first line is the `/certified` call) |
| Each proposal cites the answer | `terminal/a05-approve-list.txt` (`evidence_answers`) |
| Rulings refused from the agent, a non-approver, or the proposer | `docs/WORKFLOWS.md`; gateway tests listed in README "What has been verified" |
| Approval page | `shared/approvals/approvals-queue.png`; `docs/PRODUCTION.md`, "The approval page" |
| One approved, one rejected; carried out by the gateway as a dry run | `terminal/a06-approve.txt`, `a07-reject.txt`, `a08-resume.txt` |
| Second run: two folded, two refused | `terminal/a09-run-again.txt` |
| Six proposals, one carried out, agreement 50% | `terminal/a10-scorecard.txt` |
| Replay: 4 the same, 1 newly unattended and not yet ruled on, 1 newly to a person | `terminal/a12-replay.txt` |
| First version scaffolded before reading upstream; the header was trusted | `docs/GAPS.md` opening; project website, "The trust model" |
| Second workflow added with no gateway change; the agent is 74 lines | `docs/DEMO.md`; `agents/onboarding_unblocker_agent.py` |
| The limits in A12 | `docs/GAPS.md` (R9, R9b, R9c); `docs/DEMO.md`, "What is real and what is simulated" |
