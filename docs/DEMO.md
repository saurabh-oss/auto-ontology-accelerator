# Demonstrating the project

This page is a script for showing the project to someone who decides whether a team should use it. It has two tracks, for two kinds of listener:

| Track | Listener | Their question | Time |
| --- | --- | --- | --- |
| [A. Agentic workflows for employee experience](#track-a-agentic-workflows-for-employee-experience) | Someone building agents that act across HR, IT, identity and learning systems | "How do I let an agent act across these systems without it doing damage, and how do I scale that to many workflows?" | 20 minutes |
| [B. A semantic layer on Databricks](#track-b-a-semantic-layer-on-databricks) | Someone putting a semantic layer over Unity Catalog | "I am defining the metrics. What does this add, and does it compete with what I am building?" | 20 minutes |

Every command below was run on 10 December 2026 and the output shown is what it printed, unless a step says otherwise. Two things in this page were not run, and are marked where they appear: anything on a real Databricks workspace, and `demo.ps1 reset`. Both tracks were rehearsed again that day from start to finish, including an approval, a rejection and the web UI pages in Track B. That rehearsal went through a second copy of the gateway with an empty ledger, and its output, screens and ledger are in [`video-kit/`](../video-kit/README.md). The project website [plays both tracks back](https://saurabh-oss.github.io/auto-ontology-accelerator/#usecases) from those captures, which is a useful thing to send a listener afterwards.

Say this early in either demo, because it is true and it builds trust: this is a proof of concept on one laptop, the warehouse is synthetic, and the actions are simulated. What is real is the control: the checks, the decisions and the record.

## Before the demo

The stack must already be built, bootstrapped and compiled ([Quickstart](../README.md#quickstart-windows-1011)). Compilation takes about 15 minutes on a free key, so do not start from nothing on the day.

**The day before**

```powershell
.\scripts\stack.ps1 up          # start everything; prints the web UI and gateway addresses
.\scripts\demo.ps1 status       # gateway healthy, credentials present
.\scripts\verify_packs.ps1      # 13 KPIs and 6 traps
.\scripts\verify_policies.ps1   # 3 actions, 45 checks
.\scripts\verify_workflows.ps1  # 2 contracts, 6 rehearsal steps
```

Then run through your track once, end to end.

**Ten minutes before**

```powershell
.\scripts\demo.ps1 reset
```

This gives you an empty record. It stops the gateway, moves the decision ledger, the audit log and the agents' logs to `var\archive\<time>\`, and starts the gateway again. Nothing is deleted. You need it because a proposal is decided once in 24 hours: without a reset, the agents' proposals from your rehearsal are recognised as repeats and nothing new happens on screen.

If `reset` fails, do the same by hand: `.\scripts\stack.ps1 compose stop aoa-gateway`, move the `.jsonl` files out of `var\audit` and `var\agent`, then `.\scripts\stack.ps1 compose up -d --no-deps aoa-gateway`.

**On screen**

- A PowerShell window in the repository folder, with a large font.
- The [project website](https://saurabh-oss.github.io/auto-ontology-accelerator/) in a browser tab.
- The repository open in an editor, to show three short files.
- Track B only: the web UI (the address `stack.ps1 up` printed), signed in as the admin from `.env`.

Agent runs below use `-Evidence certified-sql`. It needs no model, takes a few seconds and gives the same result every time. Leaving that flag off makes the agent ask Auto Ontology through the gateway instead. That worked in today's run and took 34 seconds for the onboarding question, but answers from a model vary, so keep it as an extra and not the main path.

## The idea to open with

One sentence: **agents propose; proof and policy decide.**

Then three points, which are also the three things both tracks show:

1. **The number behind an action must be the certified one.** A proposal carries its SQL, and the SQL is checked against the rules of a tested definition.
2. **What an agent may do alone is written by the business owner, as tested code.** A YAML file with limits and examples. Not a prompt.
3. **Autonomy is earned from a record.** New actions start in shadow mode. Every proposal, ruling and outcome is recorded, and a changed limit can be replayed against that history before anyone enforces it.

## Track A: agentic workflows for employee experience

### How the pieces map to their world

A new hire's first week depends on four systems that nobody owns as a whole: the HR system, the IT service desk, the identity system and the learning system. The sample workflow, the onboarding unblocker, looks across all four, finds where new-hire tasks are stuck, and proposes one priority ticket to the system that owns each backlog.

```mermaid
flowchart LR
  subgraph systems["Systems of record (synthetic here)"]
    hris["HR system"]
    itsm["IT service desk"]
    idp["Identity"]
    lms["Learning"]
  end
  systems -- "loaded into" --> dw[("Warehouse<br/>hr_gold")]
  dw -- "SELECT only" --> ao["NVIDIA Auto Ontology<br/>meanings and joins"]
  agent["Onboarding agent<br/>its own identity"] -- "1. question" --> gw
  gw["Gateway<br/>identity, policy, ledger"] --> ao
  agent -- "2. proposal + its SQL" --> gw
  owner["People Ops approver"] -- "3. ruling" --> gw
  gw -. "4. carry out (a dry run here)" .-> itsm
  pack[("KPI pack<br/>what 'overdue' means")] -.-> ao
  pack -. "guard rule" .-> gw
  policy[("Policy file<br/>limits, shadow mode")] -.-> gw
  contract[("Workflow contract")] -.-> agent
```

What to say about it:

- **One door.** The agent never touches a system or the warehouse directly. It asks questions and proposes actions through the gateway, as its own named, non-admin identity.
- **Three files a business owner can read** hold everything specific to this workflow: what "overdue" means, what the agent may do alone, and who approves the rest. The gateway has no code that knows about onboarding.
- **The dotted arrow to the IT service desk is the part that is a dry run.** The gateway, not the agent, carries out an approved action through its webhook connector, once per decision. Here the connector is set to `dry_run` and records what it would send. In their stack its URL is ServiceNow, Workday or whichever system owns the action.

### Steps

**1. The problem, in one screen (2 min).** Open the website and scroll to "Start here", then to "The same word, different numbers". Say: an agent that acts on a number is only as safe as the definition behind that number.

**2. The definition is tested (2 min).**

```powershell
.\scripts\verify_packs.ps1
```

Point at these lines:

```text
  ok    Overdue Onboarding Tasks by System
  ok    trap: filters on a status value that does not exist  ->  {overdue_tasks: 0}  (certified: {overdue_tasks: 22})
  ok    Onboarding Backlog by System
  ok    trap: treats every pending task as overdue  ->  {sys_src_cd: HRIS, overdue_tasks: 17, ...}  (certified: {sys_src_cd: IDP, overdue_tasks: 11, ...})
```

Say: both wrong queries are ones a person or a model would write. One finds no problem at all. The other blames the HR system for 17 tasks when the real backlog is 11 tasks in identity. An agent acting on either would raise the wrong ticket in the wrong system. The certified definition and both traps live in [`semantic-packs/employee_experience.yaml`](../semantic-packs/employee_experience.yaml) and run in CI.

**3. The workflow is three files (3 min).** Open each in the editor.

- [`workflows/onboarding_unblocker.yaml`](../workflows/onboarding_unblocker.yaml): the decision, its owner, the agent's identity, the approver, and a rehearsal.
- [`policies/people_actions.yaml`](../policies/people_actions.yaml): read the `auto_execute` block aloud. Up to 5 overdue tasks is a slip the agent may flag alone; more is a backlog a person looks at. A ticket that names an employee always goes to a person. No more than 3 tickets a day. One ticket per system (`duplicate`). And `mode: shadow`, because the action is new.
- [`agents/onboarding_unblocker_agent.py`](../agents/onboarding_unblocker_agent.py): about 70 lines. It holds no thresholds.

```powershell
.\scripts\verify_policies.ps1
.\scripts\verify_workflows.ps1
```

Say: every limit in that file is exercised by a scenario, or the build fails. The second command rehearses the whole workflow on practice data with no model involved.

**4. Run the agent (2 min).**

```powershell
.\scripts\run_agent.ps1 -Workflow onboarding_unblocker -Evidence certified-sql
```

```text
[Tier 1] diagnosing
  finding: IDP holds 11 overdue onboarding task(s) for 11 new hire(s); the oldest is 113 days late
  finding: ITSM holds 5 overdue onboarding task(s) for 5 new hire(s); the oldest is 103 days late
  finding: LMS holds 4 overdue onboarding task(s) for 4 new hire(s); the oldest is 119 days late
  finding: HRIS holds 2 overdue onboarding task(s) for 2 new hire(s); the oldest is 111 days late

[Tier 2] 4 proposal(s) submitted to the gateway policy engine

  onboarding_queue_escalation: IDP  11 overdue task(s)
    decision:  ESCALATE
      - 11 overdue tasks in one system is a backlog, not a slip; the autonomous limit is 5.
    -> [Tier 3] waiting for people-ops-approvers in the decision ledger

  onboarding_queue_escalation: ITSM  5 overdue task(s)
    decision:  ESCALATE
      - Shadow mode: this would have been auto-executed. A human decides while the workflow earns autonomy.
    -> [Tier 3] waiting for people-ops-approvers in the decision ledger
```

Say: the agent found four backlogs and proposed four tickets. The gateway decided, not the agent. One is over a real limit. The other three are inside every limit, and policy would have let them run, but the action is in shadow mode, so a person still rules and the gateway records what it would have done.

**5. A person rules (3 min).**

```powershell
.\scripts\approve.ps1 list
.\scripts\approve.ps1 approve <id> --note "Raise it"       # use an id from the list, for example the HRIS one
.\scripts\approve.ps1 reject <id> --note "Already handled"  # a different id
.\scripts\run_agent.ps1 -Workflow onboarding_unblocker -Resume
```

`list` shows each request with its numbers, its reason and whether policy would have allowed it. `-Resume` carries out only what was approved:

```text
[Tier 3] 1 approved action(s) to carry out

  onboarding_queue_escalation: HRIS  2 overdue task(s)
    approved by people.approver@example.com
    -> executed by the gateway (dry run: would POST to an address that is not configured)
```

Say: the approver is a separate account with a separate role. The gateway refuses a ruling from the agent, from anyone without the approver role, and from whoever made the proposal. Here the approver uses a command line; in their stack it is a button in the tool their people already use, calling the same route.

**6. Run the agent again (2 min).** This is the step people do not expect.

```powershell
.\scripts\run_agent.ps1 -Workflow onboarding_unblocker -Evidence certified-sql
```

```text
  onboarding_queue_escalation: IDP  11 overdue task(s)
    decision:  ESCALATE
      - Already proposed: decision a2d73622 for the same system IDP has been waiting for a human since 2026-12-10T19:48:01Z. No new request was raised.
    -> [Tier 3] already in the decision ledger; no second request raised

  onboarding_queue_escalation: HRIS  2 overdue task(s)
    decision:  DENY
      - Already decided: decision 82f04982 for the same system HRIS was carried out at 2026-12-10T19:44:52Z. The same action on the same target is decided once in 24 hours.
    -> a repeat; nothing done
```

Say: an agent on a schedule sees the same problem every hour until someone fixes it. Without this, the approver gets the same request every hour and the same ticket is raised twice. The agent keeps no memory. The gateway recognises the repeat from its own ledger, which the agent cannot edit, and it still knows after a restart. The one you rejected is refused for a day too.

**7. The record, and what it is for (3 min).**

```powershell
.\scripts\autonomy.ps1
```

```text
onboarding_queue_escalation
  proposed 4:  ran unattended 0   sent to a human 4   denied 0
  human rulings:  approved 0   rejected 0   still pending 4   (approval rate n/a)
  carried out:    executed 0   failed 0
  proposed again: 4 answered with the request already waiting   0 refused as already carried out or rejected (counted in denied)
  shadow mode:    policy would have let 3 run unattended; approvers approved 0 and rejected 0 of those ruled on (agreement n/a)
```

That output is from a rehearsal before anyone had ruled. Yours will show your approval and rejection. The line to point at is the last one: of the proposals policy would have allowed, how many did a person approve? Over a few weeks that number is the case for switching `mode` to `enforce`, or the reason not to.

Then show what a changed policy would have done, without changing anything:

```powershell
.\scripts\demo.ps1 candidate
.\scripts\autonomy.ps1 replay var\candidate
```

The candidate switches the action to `enforce` and raises the backlog limit from 5 to 12. Before any ruling, the replay printed:

```text
onboarding_queue_escalation
  replayed 4 recorded proposal(s): 2 would be decided the same
  would newly run unattended: 1
    approvers had approved 0, rejected 0, not yet ruled on 1
  would newly go to a human:  1
```

Say: the 11-task backlog would now be raised with no person involved, and the record shows how people ruled on it. If an approver had rejected it, the replay prints its id as a warning. And releasing it uses up the daily count of three, so the fourth ticket goes to a person. All of that is visible before production is touched.

**8. Close: their next workflow (2 min).** Open [WORKFLOWS.md](WORKFLOWS.md#adding-your-own-workflow). Adding a workflow is a KPI, a policy file, an agent module and a contract. The onboarding one was added that way after the marketing one, and no gateway code changed. Show the ownership table in "Using this across an enterprise": data team owns definitions, each business function owns its limits, the platform team owns the gateway, audit reads the record.

### Questions to expect

| Question | Honest answer |
| --- | --- |
| Does it connect to Workday or ServiceNow? | Not here. The marketing shift is "carried out" by the agent writing a line to a file; the onboarding ticket goes through the gateway's webhook connector as a dry run. Point a policy's `execute:` connector at a receiver in front of the real system and the gateway calls it once, signed, only for a decision the ledger reports as executable ([PRODUCTION.md](PRODUCTION.md), section 7). No real system has been connected (GAPS, R9c). |
| Do we have to use your agent code? | No. An agent built in any framework needs three HTTP calls: propose, read decisions, report the outcome. They are listed in [WORKFLOWS.md](WORKFLOWS.md#adding-your-own-workflow). |
| How do approvers work in practice? | Here, a command line, or the gateway's approval page for an approver who signs in with an Auto Ontology account ([PRODUCTION.md](PRODUCTION.md), section 5). The gateway holds the queue and enforces who may rule. Connecting a chat or ticketing tool and mapping identity-provider groups to approver roles is work to do (R9). |
| Can it act on one employee's record? | The sample action carries counts only, and a ticket that names a person always goes to a human. Actions about a named employee, and per-person data access, are not built (R2, R8). For HR data that is the main gap between this and production. |
| How is this different from tool-call governance? | Tools such as Microsoft's Agent Governance Toolkit decide whether an agent may call a tool with given arguments. This decides whether a business action rests on the certified number and sits inside the owner's limits, and keeps the record to widen those limits from. They fit together. We have not run them together. |
| What stops the agent lying about its evidence? | Less than you would want. The SQL must parse as read-only queries, read the tables the decision rests on, and apply every certified filter where it reads a guarded table, so `SELECT 1` or a filter in a comment is escalated. But the agent still supplies the SQL, and the gateway does not run it (R9b). The agent cannot reach the ledger, the policies or another identity's token: it runs in its own container. |
| Is it production-ready? | No. One gateway process, a file for a ledger, counters in memory, PowerShell scripts. [GAPS.md](GAPS.md) lists what is open, in priority order. |

## Track B: a semantic layer on Databricks

### The position to take

Do not present this as a semantic layer. Their metric layer, whether Unity Catalog metric views or something else, stays the place where a metric is defined. This project sits on either side of it:

- **Before it:** NVIDIA Auto Ontology drafts names, meanings and joins for the tables nobody has modelled yet.
- **After it:** tests that a definition still returns what it should and is not confused with its plausible wrong versions, and a check that an agent about to act used the definition and not something close to it.

A semantic layer says how to calculate return on ad spend. It does not say whether the agent that just proposed moving $29,000 used that calculation.

```mermaid
flowchart LR
  people["Analysts<br/>MCP client or web UI"] --> gw
  agents["Agents"] --> gw
  gw["Gateway<br/>identity, budget, policy, ledger"] --> ao["NVIDIA Auto Ontology<br/>(unmodified)"]
  ao -- "SQL warehouse<br/>SELECT only" --> uc
  subgraph dbx["Databricks (PostgreSQL stands in for it in the demo)"]
    uc["Unity Catalog<br/>grants, row filters, masks"] --> gold[("Gold tables")]
    mv["Metric views<br/>the definitions"] --> gold
  end
  packs[("KPI packs in git<br/>golden values, traps, guards")] -. "certified SQL" .-> ao
  packs -. "calls, does not restate" .-> mv
  packs -. "guard rules" .-> gw
```

What to say about it:

- **Unity Catalog keeps governing access.** Auto Ontology reads through it with `SELECT` and nothing else.
- **Metric views keep the definitions.** A KPI pack entry should call the metric view, not restate its formula, so the calculation lives in one place.
- **The pack adds three things a metric view does not have:** a golden value over a closed period, the wrong queries the metric must not be confused with, and guard rules the gateway checks an agent's evidence against.

Be exact about what has been run. This project has only run on the PostgreSQL warehouse it generates. Auto Ontology's Databricks connector exists upstream and was read, not run. Calling a metric view from a pack has not been tested. [ENTERPRISE_ADOPTION.md](ENTERPRISE_ADOPTION.md) labels every claim as verified here, in upstream, or to build; use its labels when asked.

### Steps

**1. One word, four numbers (2 min).** Open the website at "The same word, different numbers". In the sample data, "how many customers do we have?" is 2,500, 1,604, 1,282 or 856. Then scroll to the query that returns 13.55 where the certified answer is 3.54. Say: this is the problem a semantic layer exists to solve, and the next step shows what happens when a definition exists but nothing tests it.

**2. Definitions with tests (3 min).**

```powershell
.\scripts\verify_packs.ps1
```

```text
  ok    Attributed Revenue
  ok    trap: sums both attribution models and forecast pipeline  ->  {attributed_revenue_usd: 57567359.2}  (certified: {attributed_revenue_usd: 20238252.1})
  ok    True ROAS
  ok    trap: joins daily spend to conversions row by row  ->  {true_roas: 13.552}  (certified: {true_roas: 3.5386})
```

Open [`semantic-packs/marketing_kpis.yaml`](../semantic-packs/marketing_kpis.yaml) at "Attributed Revenue". Show the four parts: the SQL, the `golden` value, a `trap` with the reason it is wrong, and near the top of the file the `guards` block that says any SQL reading the conversions table must filter to closed-won deals under the last-touch model.

Say: the trap is not a made-up mistake. Revenue of $57.6 million against a true $20.2 million comes from a plain `SUM` over a table that stores each deal twice and mixes in forecasts. The check runs in CI with no model involved. If someone changes the definition or the data shifts under it, the build fails.

**3. The draft ontology (4 min). Click through it yourself first: the pages were opened by a headless browser for the captures in `video-kit/shared/ui/`, not presented by hand.** In the web UI:

- **Glossary** lists the business terms Auto Ontology generated from tables whose column names are deliberately cryptic (`cmpgn_id`, `attr_mdl_cd`, `spnd_amt_usd`). In this project's run it produced 8 terms, 57 column descriptions and 7 inferred joins in about 13 minutes on a free key.
- **Data** shows the tables it read.
- **Chat**: ask *"Which campaigns have the highest ROAS, and which are over their budget cap?"* The answer shows its SQL. Put it beside the certified SQL in the pack. Allow for the wait: the captured answer took 86 seconds.

Say: this is the part that covers the tables nobody has had time to model. An expert reviews and certifies what it drafted. The 13 certified KPIs from the packs are registered in it, so a question about ROAS retrieves the tested query.

If the chat is slow or returns no SQL, say so and move on. Answers come from a model and vary between runs; that is the reason the next step exists.

Read the answer before you praise it. The captured one was fluent and half right: the certified filters were in its SQL and its ROAS figures matched the certified ones, but its budget column was zero on every row (the top campaign has used 83.4% of its cap), and the one campaign that is over its cap, CMP-1016 at 117.4%, ranks 37th of 48 by ROAS and was cut off by `LIMIT 10`. If yours does the same, point it out yourself. It makes the case for the next step better than a perfect answer would: fine for a person who reads the SQL, not for an agent about to move money. The check is in [`video-kit/semantic-layer/terminal/b08-chat-answer-check.txt`](../video-kit/semantic-layer/terminal/b08-chat-answer-check.txt).

**4. From definition to action (3 min).** This is the step that is not in a semantic layer.

```powershell
.\scripts\demo.ps1 drift
```

```text
Proposal:   move $2,000 from CMP-1010 to CMP-1011 (2% of a $100,000 budget, confidence 0.99)
Certified:  revenue counts rows WHERE attr_mdl_cd = 'LAST_TOUCH' AND deal_stg_cd = 'CLOSED_WON'
Evidence:   SELECT cmpgn_id, SUM(attr_rev_usd) AS revenue FROM mktg_gold.fct_crm_conv WHERE attr_mdl_cd = 'LAST_TOUCH' GROUP BY cmpgn_id

Decision:   ESCALATE  (id 137b56ab)
  - Evidence SQL reads mktg_gold.fct_crm_conv without the certified filter(s) deal_stg_cd = 'CLOSED_WON' (Revenue is booked (closed-won) revenue under the certified last-touch model.).
```

Say: the amount is small and inside every limit. It was still sent to a person, because the number behind it was not computed the certified way, and the gateway names the rule that was dropped. This happened for real in this project: before the guard existed, a model-written query dropped that filter and reported ROAS as 5.53 where the certified figure is 4.05.

Be straight about the limit: the check reads the SQL, not its result. It confirms the required filters apply to the table's rows. It does not prove the query computes the metric, and a reworded time window gets through (GAPS, R1).

**5. Who is asking (2 min, optional).**

```powershell
.\scripts\demo.ps1 spoof
```

```text
1. The marketing agent's token, declaring itself to be cfo@example.com:
   HTTP 403  {"error":"identity_mismatch","detail":"'x-auto-ontology-user-id' does not match the authenticated caller."}
2. The same token, declaring itself honestly as marketing.agent@example.com:
   HTTP 200  {"identity":"marketing.agent@example.com", ... "questions_used":0,"questions_max":25}
```

Say: every caller is a verified, named, non-admin identity with its own budget. On Databricks that identity is what would be exchanged for the person's own Unity Catalog token, so row filters and masks apply per person. Upstream has that option for Databricks. This project has not run it.

**6. How it sits on Databricks (5 min).** Open [ENTERPRISE_ADOPTION.md](ENTERPRISE_ADOPTION.md) and walk through three parts of it:

- **"Four layers, four jobs".** Catalog, metric layer, ontology, agent controls. The first two are theirs and stay theirs.
- **"Three ways to keep definitions in one place".** Pattern A is the one for them: the metric view is the source of truth and the pack calls it.
- **"Reference plan: Databricks with Unity Catalog"**, phase 1: a service principal with `SELECT` on one domain's gold schemas, one connection per catalog, table and column comments in Unity Catalog used as descriptions, and where model calls are allowed to go.

Then show what pattern A would look like for the metric from step 2. **This sketch has not been run.** The metric view syntax follows Databricks' documentation as read on 10 December 2026.

```sql
-- In Databricks: the definition lives here, once.
CREATE OR REPLACE VIEW main.mktg_gold.mv_attributed_revenue WITH METRICS LANGUAGE YAML AS
$$
  version: 1.1
  comment: "Booked revenue under the certified last-touch model"
  source: main.mktg_gold.fct_crm_conv
  filter: source.attr_mdl_cd = 'LAST_TOUCH' AND source.deal_stg_cd = 'CLOSED_WON'
  fields:
    - name: campaign_id
      expr: source.cmpgn_id
  measures:
    - name: attributed_revenue_usd
      expr: SUM(source.attr_rev_usd)
$$
```

```yaml
# In the KPI pack: call the metric view, and add what it does not have.
metrics:
  - name: Attributed Revenue by Campaign
    sql: |
      SELECT campaign_id, MEASURE(attributed_revenue_usd) AS attributed_revenue_usd
      FROM main.mktg_gold.mv_attributed_revenue
      GROUP BY ALL
    golden_rows: [...]          # computed once over a closed period
    traps:
      - name: reads the base table and sums every row
        sql: SELECT cmpgn_id, SUM(attr_rev_usd) FROM main.mktg_gold.fct_crm_conv GROUP BY cmpgn_id

guards:
  - table: mktg_gold.fct_crm_conv    # SQL that goes around the metric view must still apply its filters
    require: ["deal_stg_cd = 'CLOSED_WON'", "attr_mdl_cd = 'LAST_TOUCH'"]
```

Say: the formula is written once, in the metric view. The pack contributes the test and the guard. An agent whose evidence reads the base table without the filters is sent to a person; one that goes through the metric view is not.

Two things need testing before anyone relies on this, and both are listed as work to do: whether Auto Ontology's SQL validation accepts `MEASURE()`, and whether its Databricks connector lists a metric view at all. Its code reads tables, views, columns, comments and constraints, and has nothing specific to metric views.

### Questions to expect

| Question | Honest answer |
| --- | --- |
| Have you run this on Databricks? | No. Only on the PostgreSQL warehouse it generates. The Databricks connector is upstream's and was read, not run. |
| Does it replace metric views or Genie? | No to metric views: they stay the source of truth. Genie and Auto Ontology overlap, since both answer questions in natural language. The adoption plan has a table for choosing. The packs are a neutral way to score either: known questions with known right and wrong answers. |
| Can the pack verifier run against a SQL warehouse? | Not yet. It connects with a PostgreSQL driver. It needs a Databricks connection option; the comparison logic does not change. First item in the adoption plan's work list. |
| Do definitions end up in two places? | In this repository today, yes: the packs hold full SQL because there is no metric layer under them (pattern B). On Databricks use pattern A. Generating packs from metric views, or through Apache Ossie, is not built (R4). |
| What does compilation send to the model? | Column names and sampled values. Choose a model endpoint you are allowed to send that to before the first run. |
| Does it respect row filters and column masks? | In this demo every query runs as one read-only role, so no. Upstream's Databricks connection can run each query as the signed-in person. Not run here (R2). |
| What breaks when the data changes? | A golden value computed on moving data. Pin each one to a closed period or a frozen fixture schema. The synthetic warehouse is deterministic, which is why its goldens hold. |

## If something goes wrong

| What you see | What to do |
| --- | --- |
| The agent prints "Already proposed" or "Already decided" on its first run | The record is not empty. Run `.\scripts\demo.ps1 reset`. |
| `No credentials for ...` | Run `.\scripts\bootstrap.ps1`. It is safe to re-run. |
| `approve.ps1 approve <id>` says no pending decision starts with that id | Copy the id again from `approve.ps1 list`. Ids change after a reset. |
| A probe or the agent cannot reach the gateway | `.\scripts\demo.ps1 status`, then `.\scripts\stack.ps1 up`. |
| Chat cannot answer, or an agent run without `-Evidence certified-sql` stops with "no usable evidence" | The ontology is not compiled, or the model returned no SQL. Use `-Evidence certified-sql` and carry on. |
| The scripts will not run | `Set-ExecutionPolicy -Scope Process Bypass` |

## What is real and what is simulated

| | In the demo |
| --- | --- |
| Identity checks, budgets, redaction | Real: the gateway verifies every caller against Auto Ontology |
| Policy decisions, approvals, repeats, the ledger | Real: computed by the gateway from the files you showed |
| KPI definitions, golden values, traps | Real: run against the warehouse every time |
| Question answering | Real: NVIDIA Auto Ontology with a model behind it, when you leave off `-Evidence certified-sql` |
| The warehouse | Synthetic and deterministic: a fictional company, about 24,000 rows, with incidents planted |
| The systems of record | Not present. The marketing shift writes a line to `var\agent\executed_actions.jsonl`; the onboarding ticket goes to the gateway's webhook connector as a dry run (set `AOA_ACTION_TICKETS_URL` and `dry_run: false` to send it) |
| The approver's tool | A command-line script, and the gateway's own approval page, standing in for the approval tool your teams use |
| Databricks | Not present. PostgreSQL stands in; the Databricks path is a plan with labels |
