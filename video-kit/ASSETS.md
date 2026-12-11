# Asset index

Every picture in this kit, what it shows, and where it came from. Paths are relative to `video-kit/`. The same list is in `shared/manifest.json` for a program to read.

Frames are 3840x2160 (a 1920x1080 picture at twice the density) unless the size column says otherwise. A name ending `-pN` is page N of a longer capture; `-full` is the whole capture as one tall picture, made for a slow scroll.

## Employee experience: terminal

Real output, in the order it was run. The text of each capture is in the `terminal/` folder beside the frames, with `commands.tsv` giving the command as typed.

| Id | Command | What it shows | Frames |
| --- | --- | --- | --- |
| `a01-verify-packs` | `.\scripts\verify_packs.ps1` | 13 KPIs and 6 traps pass. Lines to point at: the two onboarding traps ({overdue_tasks: 0} against certified 22; HRIS 17 against certified IDP 11). | `employee-experience/frames/term-a01-verify-packs-p1.png`<br>`employee-experience/frames/term-a01-verify-packs-p2.png`<br>`employee-experience/frames/term-a01-verify-packs-full.png` (3840x2180) |
| `a02-verify-policies` | `.\scripts\verify_policies.ps1` | 3 actions, 54 checks. Last page ends "All policy scenarios pass and every bound is exercised." | `employee-experience/frames/term-a02-verify-policies-p1.png`<br>`employee-experience/frames/term-a02-verify-policies-p2.png`<br>`employee-experience/frames/term-a02-verify-policies-p3.png`<br>`employee-experience/frames/term-a02-verify-policies-p4.png`<br>`employee-experience/frames/term-a02-verify-policies-p5.png`<br>`employee-experience/frames/term-a02-verify-policies-full.png` (3840x8708) |
| `a03-verify-workflows` | `.\scripts\verify_workflows.ps1` | 2 contracts and 6 rehearsal steps, no model involved. | `employee-experience/frames/term-a03-verify-workflows.png` |
| `a04-run-agent` | `.\scripts\run_agent.ps1 -Workflow onboarding_unblocker -Evidence certified-sql` | First agent run on an empty ledger: 4 findings, 4 proposals, all ESCALATE (IDP over the limit of 5; ITSM, LMS, HRIS held by shadow mode), each expiring after 72 hours unless ruled on. | `employee-experience/frames/term-a04-run-agent-p1.png`<br>`employee-experience/frames/term-a04-run-agent-p2.png`<br>`employee-experience/frames/term-a04-run-agent-full.png` (3840x2756) |
| `a05-approve-list` | `.\scripts\approve.ps1 list` | The approver's queue: 4 waiting, each with its numbers, the certified answer it cites, its reason, whether policy would have allowed it, when it expires, and that once approved the gateway carries it out, not the agent. | `employee-experience/frames/term-a05-approve-list-p1.png`<br>`employee-experience/frames/term-a05-approve-list-p2.png`<br>`employee-experience/frames/term-a05-approve-list-full.png` (3840x2692) |
| `a06-approve` | `.\scripts\approve.ps1 approve 167d5e64 --note "Raise it with the HR systems team"` | The approver approves the HRIS request (167d5e64). | `employee-experience/frames/term-a06-approve.png` |
| `a07-reject` | `.\scripts\approve.ps1 reject 5bbdcf7a --note "The learning team is already on it"` | The approver rejects the LMS request (5bbdcf7a). | `employee-experience/frames/term-a07-reject.png` |
| `a08-resume` | `.\scripts\run_agent.ps1 -Workflow onboarding_unblocker -Resume` | Only what was approved is carried out, and by the gateway: "executed by the gateway (dry run: would POST to tickets.example)". "still waiting for a human: 2   rejected: 1". | `employee-experience/frames/term-a08-resume.png` |
| `a09-run-again` | `.\scripts\run_agent.ps1 -Workflow onboarding_unblocker -Evidence certified-sql` | Second agent run: IDP and ITSM answered with the request already waiting; LMS refused (rejected); HRIS refused (already carried out). | `employee-experience/frames/term-a09-run-again-p1.png`<br>`employee-experience/frames/term-a09-run-again-p2.png`<br>`employee-experience/frames/term-a09-run-again-full.png` (3840x3012) |
| `a10-scorecard` | `.\scripts\autonomy.ps1` | Autonomy scorecard after the rulings: proposed 6; approved 1, rejected 1, pending 2, expired 0; executed 1; proposed again 2 folded and 2 refused; shadow agreement 50%. | `employee-experience/frames/term-a10-scorecard.png` |
| `a11-candidate` | `.\scripts\demo.ps1 candidate` | Writes a candidate policy: mode enforce, backlog limit 12. | `employee-experience/frames/term-a11-candidate.png` |
| `a12-replay` | `.\scripts\autonomy.ps1 replay var\candidate` | Replays the candidate against the record: 4 decided the same, 1 would newly run unattended, 1 would newly go to a human. | `employee-experience/frames/term-a12-replay.png` |

## Employee experience: files on screen

Excerpts of the repository's own files with their real line numbers.

| Id | Source | What it shows | Frames |
| --- | --- | --- | --- |
| `code-contract` | workflows/onboarding_unblocker.yaml lines 6-43 | The workflow contract: decision, owner, agent identity, approver, pack, action, rehearsal. | `employee-experience/frames/code-contract-p1.png`<br>`employee-experience/frames/code-contract-p2.png`<br>`employee-experience/frames/code-contract-full.png` (3840x2628) |
| `code-policy-action` | policies/people_actions.yaml lines 17-66 | The action as the People Ops owner declared it: limit of 5, confidence floor, never name a person, 3 a day, one per system, mode shadow, the certified answer it must cite, expiry after 72 hours, and the gateway's webhook connector in dry run. | `employee-experience/frames/code-policy-action-p1.png`<br>`employee-experience/frames/code-policy-action-p2.png`<br>`employee-experience/frames/code-policy-action-full.png` (3840x3396) |
| `code-policy-scenarios` | policies/people_actions.yaml lines 94-173 | The scenarios that exercise every limit of the action. | `employee-experience/frames/code-policy-scenarios-p1.png`<br>`employee-experience/frames/code-policy-scenarios-p2.png`<br>`employee-experience/frames/code-policy-scenarios-p3.png`<br>`employee-experience/frames/code-policy-scenarios-full.png` (3840x5316) |
| `code-agent` | agents/onboarding_unblocker_agent.py lines 24-74 | The whole agent module. It holds no thresholds. | `employee-experience/frames/code-agent-p1.png`<br>`employee-experience/frames/code-agent-p2.png`<br>`employee-experience/frames/code-agent-full.png` (3840x3460) |
| `code-pack-guard` | semantic-packs/employee_experience.yaml lines 20-29 | The guard: the filters any evidence SQL reading this table must apply. | `employee-experience/frames/code-pack-guard.png` |
| `code-pack-metric` | semantic-packs/employee_experience.yaml lines 105-132 | Certified KPI "Onboarding Backlog by System" with its golden rows and trap. | `employee-experience/frames/code-pack-metric.png` |

## Semantic layer on Databricks: terminal

Real output, in the order it was run. The text of each capture is in the `terminal/` folder beside the frames, with `commands.tsv` giving the command as typed.

| Id | Command | What it shows | Frames |
| --- | --- | --- | --- |
| `b01-verify-packs` | `.\scripts\verify_packs.ps1` | Same verifier. Lines to point at: Attributed Revenue trap (57,567,359.2 against certified 20,238,252.1) and True ROAS trap (13.552 against 3.5386). | `semantic-layer/frames/term-b01-verify-packs-p1.png`<br>`semantic-layer/frames/term-b01-verify-packs-p2.png`<br>`semantic-layer/frames/term-b01-verify-packs-full.png` (3840x2244) |
| `b02-drift` | `.\scripts\demo.ps1 drift` | A $2,000 proposal inside every limit is sent to a person because its evidence SQL lacks deal_stg_cd = 'CLOSED_WON'. | `semantic-layer/frames/term-b02-drift.png` |
| `b03-spoof` | `.\scripts\demo.ps1 spoof` | The agent's token declaring itself to be cfo@example.com gets 403 identity_mismatch; declared honestly it gets 200 and its budget. | `semantic-layer/frames/term-b03-spoof.png` |
| `b04-agent-asks-ontology` | `.\scripts\run_agent.ps1` | Live run through NVIDIA Auto Ontology (3 model questions, 5 min 41 s). $4,276.77 shift AUTO_EXECUTE; $29,117.01 shift ESCALATE with three reasons. Prior ROAS reported as 2.26 (certified: 4.05): see code-model-written-evidence. | `semantic-layer/frames/term-b04-agent-asks-ontology.png` |
| `b05-agent-certified-sql` | `.\scripts\run_agent.ps1 -Evidence certified-sql` | Same agent on certified SQL: finding is 4.05 -> 0.12 and $4,357.08; both proposals are recognised as repeats (one DENY, one folded). | `semantic-layer/frames/term-b05-agent-certified-sql.png` |
| `b06-approve-list` | `.\scripts\approve.ps1 list` | The approvers' queues after both tracks. | `semantic-layer/frames/term-b06-approve-list-p1.png`<br>`semantic-layer/frames/term-b06-approve-list-p2.png`<br>`semantic-layer/frames/term-b06-approve-list-full.png` (3840x2500) |
| `b07-scorecard` | `.\scripts\autonomy.ps1` | Scorecard for both actions after both tracks. | `semantic-layer/frames/term-b07-scorecard.png` |

## Semantic layer on Databricks: files on screen

Excerpts of the repository's own files with their real line numbers.

| Id | Source | What it shows | Frames |
| --- | --- | --- | --- |
| `code-pack-guard` | semantic-packs/marketing_kpis.yaml lines 24-38 | The guard: the filters any evidence SQL reading this table must apply. | `semantic-layer/frames/code-pack-guard.png` |
| `code-pack-attributed-revenue` | semantic-packs/marketing_kpis.yaml lines 69-84 | Certified KPI with SQL, golden value and a trap with the reason it is wrong. | `semantic-layer/frames/code-pack-attributed-revenue.png` |
| `code-pack-true-roas` | semantic-packs/marketing_kpis.yaml lines 85-115 | Certified True ROAS and the row-by-row join trap. | `semantic-layer/frames/code-pack-true-roas-p1.png`<br>`semantic-layer/frames/code-pack-true-roas-p2.png`<br>`semantic-layer/frames/code-pack-true-roas-full.png` (3840x2180) |
| `code-pack-spend-ramp-certified` | semantic-packs/marketing_kpis.yaml lines 142-175 | The certified anomaly test the marketing agent uses (compare with code-model-written-evidence). | `semantic-layer/frames/code-pack-spend-ramp-certified-p1.png`<br>`semantic-layer/frames/code-pack-spend-ramp-certified-p2.png`<br>`semantic-layer/frames/code-pack-spend-ramp-certified-full.png` (3840x2372) |
| `code-policy-action` | policies/marketing_actions.yaml lines 36-77 | The marketing action: $5,000 cap, 10% of source budget, $15,000 a day, one decision per campaign pair, mode enforce. | `semantic-layer/frames/code-policy-action-p1.png`<br>`semantic-layer/frames/code-policy-action-p2.png`<br>`semantic-layer/frames/code-policy-action-full.png` (3840x2884) |
| `code-model-written-evidence` | video-kit/semantic-layer/terminal/b04-model-written-evidence.sql | The SQL the model wrote in run b04. Certified filters are present; the "prior" window is days 14-28 instead of all earlier history. The guard passed. This is open gap R1. | `semantic-layer/frames/code-model-written-evidence-p1.png`<br>`semantic-layer/frames/code-model-written-evidence-p2.png`<br>`semantic-layer/frames/code-model-written-evidence-full.png` (3840x3524) |
| `code-sketch-metric-view` | video-kit/semantic-layer/sketch/databricks_metric_view.sql | SKETCH, not run: a Databricks metric view holding the definition once. | `semantic-layer/frames/code-sketch-metric-view.png` |
| `code-sketch-pack-entry` | video-kit/semantic-layer/sketch/kpi_pack_calling_metric_view.yaml | SKETCH, not run: a KPI pack entry that calls the metric view and adds a golden value, a trap and a guard. | `semantic-layer/frames/code-sketch-pack-entry.png` |

## Shared: NVIDIA Auto Ontology web UI

Captured from the running stack, signed in as the local admin (admin@example.com). This is upstream's interface, unmodified.

| What it shows | Frames |
| --- | --- |
| Auto Ontology sign-in page (nothing typed) | `shared/ui/ui-01-sign-in.png` |
| Business Glossary: the terms Auto Ontology generated from the cryptic tables | `shared/ui/ui-02-glossary.png` |
| Tall capture of the same page, for a slow scroll | `shared/ui/ui-02-glossary-full.png` (3200x5400) |
| Chat before a question | `shared/ui/ui-chat-1-empty.png` |
| Chat with the question typed: "Which campaigns have the highest ROAS, and which are over their budget cap?" | `shared/ui/ui-chat-2-question-typed.png` |
| Chat six seconds after sending | `shared/ui/ui-chat-3-working.png` |
| The answer (86 seconds): explanation and the start of the SQL the model wrote, certified filters present | `shared/ui/ui-chat-4-answer-top.png` |
| End of the SQL (LIMIT 10) and the result table: budget_util_pct is 0 on every row. See semantic-layer/terminal/b08-chat-answer-check.txt | `shared/ui/ui-chat-5-results.png` |
| Tall capture of the whole answer, for a slow scroll | `shared/ui/ui-chat-answer-full.png` (3200x4600) |
| Data catalog: database enterprise_dw with schemas hr_gold and mktg_gold | `shared/ui/ui-data-1-database.png` |
| Schema mktg_gold and its four tables | `shared/ui/ui-data-2-schema-mktg.png` |
| Table dim_cmpgn_mstr with its cryptic column names | `shared/ui/ui-data-3-table-dim-cmpgn-mstr.png` |
| Exploration: the term graph at its opening zoom (150%) | `shared/ui/ui-graph-1-close.png` |
| Exploration at 60%: all 8 generated terms and the joins inferred between them (HR cluster left, marketing cluster right) | `shared/ui/ui-graph-2-terms.png` |
| Exploration: data objects (schemas, tables, columns) | `shared/ui/ui-graph-3-data-objects.png` |
| SQL attribute "True ROAS" opened | `shared/ui/ui-sqlattr-true-roas.png` |
| Term "Campaign": generated description, source table dim_cmpgn_mstr, related terms, column attributes | `shared/ui/ui-term-campaign.png` |
| Term "Campaign", SQL attributes: the four KPIs loaded from the pack, each marked [certified: marketing_kpis.yaml] | `shared/ui/ui-term-campaign-certified.png` |
| Tall capture of the same page, for a slow scroll | `shared/ui/ui-term-campaign-full.png` (3200x5400) |
| Term "Employee Master" (employee experience data) | `shared/ui/ui-term-employee-master.png` |
| Term "Onboarding Task" (employee experience data) | `shared/ui/ui-term-onboarding-task.png` |
| Term "Onboarding Task": generated column descriptions and the three SQL attributes loaded from the people pack | `shared/ui/ui-term-onboarding-task-certified.png` |
| Tall capture of the same page, for a slow scroll | `shared/ui/ui-term-onboarding-task-full.png` (3200x5400) |

## Shared: project website

Captured from `site/index.html`, the same page that is published. Interactive panels are shown in each of their states.

| What it shows | Frames |
| --- | --- |
| Top of the website: positioning line and the gateway check loop | `shared/site/site-00-hero.png` |
| Start of the "basics" section | `shared/site/site-section-basics.png` |
| Whole "basics" section, tall, for scrolling | `shared/site/site-section-basics-full.png` (3840x7676) |
| Start of the "problem" section | `shared/site/site-section-problem.png` |
| Whole "problem" section, tall, for scrolling | `shared/site/site-section-problem-full.png` (3840x2432) |
| Start of the "adds" section | `shared/site/site-section-adds.png` |
| Whole "adds" section, tall, for scrolling | `shared/site/site-section-adds-full.png` (3840x2812) |
| Start of the "architecture" section | `shared/site/site-section-architecture.png` |
| Whole "architecture" section, tall, for scrolling | `shared/site/site-section-architecture-full.png` (3840x1790) |
| Start of the "gateway" section | `shared/site/site-section-gateway.png` |
| Whole "gateway" section, tall, for scrolling | `shared/site/site-section-gateway-full.png` (3840x1382) |
| Start of the "policy" section | `shared/site/site-section-policy.png` |
| Whole "policy" section, tall, for scrolling | `shared/site/site-section-policy-full.png` (3840x3508) |
| Start of the "workflows" section | `shared/site/site-section-workflows.png` |
| Whole "workflows" section, tall, for scrolling | `shared/site/site-section-workflows-full.png` (3840x4084) |
| Start of the "model-gate" section | `shared/site/site-section-model-gate.png` |
| Whole "model-gate" section, tall, for scrolling | `shared/site/site-section-model-gate-full.png` (3840x2242) |
| Start of the "quickstart" section | `shared/site/site-section-quickstart.png` |
| Whole "quickstart" section, tall, for scrolling | `shared/site/site-section-quickstart-full.png` (3840x1914) |
| Start of the "status" section | `shared/site/site-section-status.png` |
| Whole "status" section, tall, for scrolling | `shared/site/site-section-status-full.png` (3840x2316) |
| Start of the "why" section | `shared/site/site-section-why.png` |
| Whole "why" section, tall, for scrolling | `shared/site/site-section-why-full.png` (3840x6674) |
| Start of the "usecases" section | `shared/site/site-section-usecases.png` |
| Whole "usecases" section, tall, for scrolling | `shared/site/site-section-usecases-full.png` (3840x7364) |
| A real table with its cryptic column names | `shared/site/site-decoder-1-cryptic.png` |
| The same table with the names and meanings Auto Ontology generated | `shared/site/site-decoder-2-ontology.png` |
| One word, several correct numbers (customers: 2,500 / 1,604 / 1,282 / 856) | `shared/site/site-same-word.png` |
| Level of protection: "LEVEL 1 A model and a database" | `shared/site/site-levels-1.png` |
| Level of protection: "LEVEL 2 + NVIDIA Auto Ontology" | `shared/site/site-levels-2.png` |
| Level of protection: "LEVEL 3 + this project" | `shared/site/site-levels-3.png` |
| Wrong query against the certified one: "Join fan-out" | `shared/site/site-trap-1.png` |
| Wrong query against the certified one: "Double-counted revenue" | `shared/site/site-trap-2.png` |
| Wrong query against the certified one: "A status that doesn't exist" | `shared/site/site-trap-3.png` |
| Wrong query against the certified one: "The wrong population" | `shared/site/site-trap-4.png` |
| Architecture diagram | `shared/site/site-architecture.png` |
| Gateway check: "Anonymous" | `shared/site/site-gateway-1.png` |
| Gateway check: "Spoofed identity" | `shared/site/site-gateway-2.png` |
| Gateway check: "Admin account" | `shared/site/site-gateway-3.png` |
| Gateway check: "Write attempt" | `shared/site/site-gateway-4.png` |
| Gateway check: "Over budget" | `shared/site/site-gateway-5.png` |
| Gateway check: "Honest agent" | `shared/site/site-gateway-6.png` |
| Policy simulator preset: incident | `shared/site/site-policy-incident.png` |
| Policy simulator preset: overage | `shared/site/site-policy-overage.png` |
| Policy simulator preset: drift | `shared/site/site-policy-drift.png` |
| Workflow contract part: "Meaning" | `shared/site/site-contract-1.png` |
| Workflow contract part: "Authority" | `shared/site/site-contract-2.png` |
| Workflow contract part: "Identity" | `shared/site/site-contract-3.png` |
| Workflow contract part: "Rehearsal" | `shared/site/site-contract-4.png` |
| Earning autonomy: live policy against the recorded proposals | `shared/site/site-earn-live.png` |
| Earning autonomy: candidate policy against the recorded proposals | `shared/site/site-earn-candidate.png` |
| Verified end to end / open and documented | `shared/site/site-honest-status.png` |

## Shared: the gateway's approval page

| What it shows | Frames |
| --- | --- |
| The gateway's approval page, signed in as an approver, with two waiting requests. Captured on 11 December 2026 from a test run of the marketing workflow (a $29,117.01 budget shift), signed in as the stack's test account mcp.smoke@example.com mapped to the marketing approver role. Not the onboarding run: its rulings were made from the command line. | `shared/approvals/approvals-queue.png` (1180x905) |

## Shared: diagrams

White background, sized to their content.

| Id | Source | Frames |
| --- | --- | --- |
| `architecture-employee-experience` | Rendered from the mermaid source in docs/DEMO.md (mermaid block 1); the .mmd file beside it is that source. | `shared/diagrams/architecture-employee-experience.png` (3840x1240) |
| `architecture-semantic-layer-databricks` | Rendered from the mermaid source in docs/DEMO.md (mermaid block 2); the .mmd file beside it is that source. | `shared/diagrams/architecture-semantic-layer-databricks.png` (3840x1240) |
| `architecture-overview` | Rendered from the mermaid source in README.md (mermaid block 1); the .mmd file beside it is that source. | `shared/diagrams/architecture-overview.png` (3840x1376) |
| `sequence-propose-decide-approve` | Rendered from the mermaid source in docs/WORKFLOWS.md (mermaid block 1); the .mmd file beside it is that source. | `shared/diagrams/sequence-propose-decide-approve.png` (3840x2542) |
| `interchange-ossie` | Rendered from the mermaid source in docs/ENTERPRISE_ADOPTION.md (mermaid block 1); the .mmd file beside it is that source. | `shared/diagrams/interchange-ossie.png` (3840x952) |
