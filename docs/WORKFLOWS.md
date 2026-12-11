# Building a governed agentic workflow

This page is for a team that wants agents to do more than answer questions: to take part in real workflows, where something changes in another system because an agent said so. It explains the method this repository uses, shows it on two worked examples, and lists the steps to add a workflow of your own.

Everything described here is implemented and has been run, unless a sentence says otherwise. What is still open is in [GAPS.md](GAPS.md). New to ontologies and Auto Ontology? Read [CONCEPTS.md](CONCEPTS.md) first.

## The problem this solves

An agent that acts is trusted with a business decision. Three things can go wrong, and most tooling covers only one of them.

| What can go wrong | Example from this repository | What usually covers it |
| --- | --- | --- |
| **The number behind the decision is wrong.** | A reworded query dropped the "signed deals only" rule and reported a return on ad spend of 5.53 instead of 4.05. | A semantic layer, if the agent actually uses the certified definition |
| **The decision is outside what the business allows.** | Moving $29,117 between campaigns when the owner allows $5,000 without a human. | A policy engine or an approval step, usually written per agent |
| **Nobody knows when it is safe to allow more.** | Should the $5,000 cap become $10,000? On what evidence? | Usually nothing. Someone edits a number |

This project treats the three as one problem and puts the answer in one place, between the agent and the action. We call it the **decision layer**:

1. **Evidence-bound actions.** A proposal must carry the SQL its numbers came from. The gateway checks that SQL against the rules of the certified KPI definitions. An action built on a number that dropped a certified rule goes to a human, with the missing rule named.
2. **Policy as tested code.** What an agent may do alone is declared in a YAML file by the business owner, together with examples of what must be allowed, escalated and refused. A verifier runs those examples and fails if any limit is never exercised.
3. **Autonomy that is earned.** A new action starts in shadow mode: policy decides as usual, but everything goes to a human. Every proposal, ruling and outcome is recorded in a ledger. Before anyone widens a limit, they can replay the recorded proposals against the proposed limit and see how the approvers actually ruled on the ones it would release.

The agent is deliberately the least important part. It can be written in any framework, by any team, and can be wrong. It has no authority of its own.

## The unit of work: a workflow contract

Each workflow is described by one small file in [`workflows/`](../workflows/). It holds no logic. It names the decision the agent is trusted with and points at everything that decision rests on.

```yaml
# workflows/onboarding_unblocker.yaml (shortened)
name: onboarding_unblocker
owner: people-operations
decision: Which systems are holding up new hires, and which backlogs need their owner's attention?

agent:                                  # identity: who proposes
  identity: onboarding.agent@example.com
  role: people_ops_agent
  module: agents/onboarding_unblocker_agent.py

approvers:                              # identity: who may approve an exception
  - identity: people.approver@example.com
    role: people_ops_approver

reads:                                  # meaning: the certified numbers it relies on
  pack: semantic-packs/employee_experience.yaml
  metrics: [Onboarding Backlog by System]

actions: [onboarding_queue_escalation]  # authority: declared in policies/

rehearsal:                              # what must happen on the practice warehouse
  - name: the identity system's backlog is too large to be a slip
    action: onboarding_queue_escalation
    match: {system: IDP, overdue_tasks: 11}
    expect: ESCALATE
    reason: a backlog, not a slip
```

| Part | Question it answers | Where the detail lives | Who owns it |
| --- | --- | --- | --- |
| `reads` | What do the numbers mean? | [`semantic-packs/`](../semantic-packs/): complete SQL, a golden value, the wrong queries to avoid, and guard rules | Data team with the business owner |
| `actions` | What may the agent do, and how much of it alone? | [`policies/`](../policies/): fields, limits, mode, approver roles, scenarios | Business owner (finance, operations, HR) |
| `agent`, `approvers` | Who proposes, and who may approve? | Created as non-admin accounts by the bootstrap and registered with the gateway by role | Platform team |
| `rehearsal` | Does it all work together? | Run on the synthetic warehouse, where the incidents are planted | Workflow team |

`scripts\verify_workflows.ps1` checks two things for every contract, with no model involved:

- **Consistent.** The KPIs exist in the named pack. The actions are declared and well formed. The agent's role may propose them. Someone named may approve them. Nobody is both the proposer and an approver.
- **Rehearsed.** The agent's own logic, fed the certified SQL, must propose exactly the listed actions, and the gateway's own policy engine must decide each one as stated.

```text
onboarding_unblocker  (Onboarding unblocker; owner: people-operations)
  ok    contract, pack, policy and identities agree
  ok    rehearsal: the identity system's backlog is too large to be a slip
          ESCALATE: 11 overdue tasks in one system is a backlog, not a slip; the autonomous limit is 5.
  ok    rehearsal: the IT service desk's handful of overdue tasks is within bounds
          AUTO_EXECUTE: Within every autonomous bound (shadow mode sends it to a human).
```

This runs in CI on every change. A change to a KPI, a limit or the agent's logic that alters what the workflow would do fails the build before anything is deployed.

## What happens at run time

```mermaid
sequenceDiagram
  participant A as Agent
  participant G as Gateway (policy + ledger)
  participant O as Auto Ontology
  participant H as Human approver
  A->>G: question, as the agent's own identity
  G->>O: forwarded if identity and budget pass
  O-->>G: answer, SQL, rows
  G-->>A: the same, and its id (x-aoa-answer-id), kept in the ledger
  A->>G: POST /policy/evaluate {action, params, evidence_answers}
  Note over G: a repeat is answered with the earlier decision<br/>limits from policies/*.yaml<br/>cited answers compared with certified SQL<br/>their SQL checked against pack guards<br/>proposal recorded in the ledger
  alt inside every limit, mode enforce
    G-->>A: AUTO_EXECUTE
    A->>A: carry out the action
    A->>G: POST /decisions/{id}/outcome
  else outside a limit, or mode shadow
    G-->>A: ESCALATE, with reasons
    H->>G: GET /decisions?status=pending
    H->>G: POST /decisions/{id}/resolve (approve or reject)
    A->>G: GET /decisions?status=approved
    A->>A: carry out approved actions
    A->>G: POST /decisions/{id}/outcome
  else not permitted
    G-->>A: DENY
  end
```

Rules the gateway enforces on the ledger:

- Only an identity holding one of the action's `approver_roles` may rule on an escalation. A policy file is rejected if a role appears in both `allowed_roles` and `approver_roles`.
- Nobody may approve their own proposal.
- A decision can be ruled on once. Only the proposer may report its outcome, and only for a decision that was auto-executed or approved.
- The same action on the same target is decided once. While the first proposal waits for a human, or is approved and not yet carried out, proposing it again returns the first decision and adds nothing to the approver's queue. For a declared number of hours after it was carried out or rejected, proposing it again is refused. A proposal that was denied does not count. One whose execution was reported failed may be proposed again, but the retry goes to a human: only the agent says it failed.
- A caller sees its own proposals and the ones it may approve. Nothing else.

In this repository the approver is a person at a command line (`scripts\approve.ps1`) or on the gateway's approval page (`/approvals`), and "carry out" writes a line to a file. Both are stand-ins. See [what to replace](#what-to-replace-for-real-use).

An approver can also rule while signed in to Auto Ontology, without an API token: the bootstrap lists each contract's approvers by e-mail address in `var/registry/people.json`, and the gateway gives a signed-in person on that list their role, provided the role approves some action and proposes none. Add `token: false` to an approver in the contract and the bootstrap makes them no account or token. Such an approver rules on the gateway's approval page, `/approvals`; see [PRODUCTION.md](PRODUCTION.md), section 5.

## Declaring an action

An action is declared in a policy file. There is no code to write in the gateway. This is the whole of the people-operations action, without its scenarios:

```yaml
# policies/people_actions.yaml (shortened)
onboarding_queue_escalation:
  description: Raise a priority ticket in the system that owns a backlog of overdue onboarding tasks.
  allowed_roles: [people_ops_agent]
  approver_roles: [people_ops_approver]
  escalate_to: people-ops-approvers
  mode: shadow
  fields:
    system: {type: string}
    overdue_tasks: {type: number, min_exclusive: 0}
    new_hires_affected: {type: number, min_exclusive: 0}
    oldest_days_overdue: {type: number, min: 0}
    confidence_score: {type: number, min: 0, max: 1}
    rationale: {type: string}
    names_individuals: {type: boolean, optional: true}
  deny_if:
    - not_above: [new_hires_affected, overdue_tasks]
      message: "new_hires_affected cannot exceed overdue_tasks: each overdue task belongs to one new hire."
  auto_execute:
    - field: overdue_tasks
      max: 5
      message: "{value:g} overdue tasks in one system is a backlog, not a slip; the autonomous limit is {limit:g}."
    - field: confidence_score
      min: 0.95
      message: "Confidence {value:.2f} is below the required {limit:.2f}."
    - field: names_individuals
      equals: false
      message: "The ticket would name individual employees."
  daily_count:
    max: 3
    message: "Would be autonomous ticket {value:g} today; the daily limit is {limit:g}."
  duplicate:
    same: [system]
    within_hours: 24
  evidence: {required: true, certified: true, reads: [hr_gold.fct_onb_task]}
```

| Key | Meaning |
| --- | --- |
| `allowed_roles` | Gateway roles that may propose the action. Anyone else gets `DENY`. |
| `approver_roles` | Gateway roles that may rule on an escalation. Must not overlap `allowed_roles`. |
| `mode` | `enforce`, or `shadow`: decide as usual, send everything to a human, and record what would have run. |
| `fields` | The shape of a proposal: `string`, `number` or `boolean`, with optional `min`, `max`, `min_exclusive`, `optional`, and for a string `max_length` (default 4,000). A number or string may carry `verify: {sql, tolerance_pct}`: the gateway reads the true value from the warehouse (the SQL names the proposal's other fields as `%(field)s`) and escalates a proposal it does not confirm. A missing or malformed field is `DENY`, and so is a field the action does not declare. A boolean that a limit tests and the proposal leaves out escalates; it is never taken as `false`. Strings may not carry control or invisible characters. `evidence_sql` is not declared here: every proposal may carry it. |
| `deny_if` | Combinations that are never valid. `differ: [a, b]` requires two fields to differ. `not_above: [a, b]` refuses `a` greater than `b`. |
| `auto_execute` | Limits inside which the agent may act alone. Each tests one `field`, or `ratio_pct: [a, b]` (a as a percentage of b), against `max`, `min` or `equals`. Outside any limit the proposal is `ESCALATE`, with that limit's message. |
| `daily_total`, `daily_count` | A cap on the sum of one field, or on the number of actions, that one agent may run unattended in a UTC day. |
| `duplicate` | `same`: the fields that identify the target, so the gateway can tell that two proposals are the same action on the same thing. `within_hours`: how long after it was carried out or rejected a repeat is refused. Name ids and codes, not free text. Values are compared after Unicode normalisation and case folding. |
| `evidence` | `required`: the proposal must carry `evidence_sql`. `certified`: that SQL must parse as read-only queries, and every query that reads a pack's guarded table must apply that guard's filters as `AND` conditions. `reads`: the tables (`schema.table`) the evidence must read, because the decision rests on them; required when `certified` is on. |
| `evidence.answers` | Optional. `metrics`: the certified pack metrics the decision may rest on, each mapping an answer column to the proposal field holding the target (`Inefficient Spend Ramp: {cmpgn_id: source_campaign}`). The proposal must then cite at least one in `evidence_answers: {metric: answer id}`, and each cited answer must be this agent's, newer than `within_hours` (default 24), have a row for the target, and agree with the metric's certified SQL run now within `tolerance_pct` (default 1): same rows, same figures in the columns both have, at least one figure shared. Otherwise the proposal escalates, naming the figures that differ. The cited answers' SQL joins `evidence_sql` for the guards and `reads`. |
| `escalation` | Optional. `expires_after_hours`: an escalation not ruled on by then lapses and the next proposal is decided afresh. `approvals`: `[{field, above, required}]`, two to five different approvers when the field is above the threshold. `notify`: a connector told of each new escalation. |
| `execute` | Optional. A connector (`connector: webhook`, `url`, `secret`, `dry_run`, default `true`) through which the gateway carries out an executable decision, once, and records the outcome itself; the agent then calls `POST /decisions/{id}/execute` instead of acting. Settings come from `${AOA_ACTION_...}` variables only ([PRODUCTION.md](PRODUCTION.md), section 7). |
| `example` | A proposal that must be auto-executed. With `evidence.answers`, `example_answers` gives the rows of each answer the example cites. |
| `scenarios` | Changes to the example (`change`, `remove`, `role`), what the warehouse holds for a verified field (`warehouse`; by default it agrees), answers that differ from the example's (`answers`, by answer id: `rows`, `sql`, `identity`, `age_hours`) or a certified result that does (`certified`), the number of approvers expected (`expect_approvals`), and the decision each must get (`expect`, and optionally a `reason` fragment). A scenario may propose more than once: `before` lists changes proposed first, `repeat` proposes the scenario itself several times, and `after_hours` makes the last proposal that much later. |

`scripts\verify_policies.ps1` runs every example and scenario through the gateway's own engine. It fails if an action has no escalated scenario, no denied scenario, no `duplicate` rule, or a limit that no scenario trips. A threshold nothing exercises is a threshold nobody has seen work.

A malformed policy does not fail open: the gateway answers `DENY` for that action and says why.

The agent must not split or reshape an action to get under a limit. The daily caps exist so that splitting does not work either.

An agent on a schedule proposes the same thing every time it runs, for as long as the problem it sees is still there. It does not need to remember what it proposed: the gateway reads its own ledger. This is what the onboarding agent's second run of the day looks like:

```text
  onboarding_queue_escalation: IDP  11 overdue task(s)
    decision:  ESCALATE  (id a2d73622-..., policy bd90e7956fff756e)
      - Already proposed: decision a2d73622 for the same system IDP has been waiting for a human since 2026-12-10T19:48:01Z. No new request was raised.
    -> [Tier 3] already in the decision ledger; no second request raised
```

And after a person approved the ticket for the HR system and the agent carried it out:

```text
  onboarding_queue_escalation: HRIS  2 overdue task(s)
    decision:  DENY  (id f5e5c260-..., policy bd90e7956fff756e)
      - Already decided: decision 82f04982 for the same system HRIS was carried out at 2026-12-10T19:44:52Z. The same action on the same target is decided once in 24 hours.
    -> a repeat; nothing done
```

## Earning autonomy

A new action starts with `mode: shadow`. The agent runs exactly as it will in production. The gateway computes the decision it would have made, sends the proposal to a human anyway, and records both.

**The scorecard** reads the ledger. This is the real output after one run of each agent, before any human had ruled:

```text
> .\scripts\autonomy.ps1

campaign_budget_shift
  proposed 2:  ran unattended 1   sent to a human 1   denied 0
  human rulings:  approved 0   rejected 0   still pending 1   (approval rate n/a)
  carried out:    executed 1   failed 0

onboarding_queue_escalation
  proposed 4:  ran unattended 0   sent to a human 4   denied 0
  human rulings:  approved 0   rejected 0   still pending 4   (approval rate n/a)
  carried out:    executed 0   failed 0
  shadow mode:    policy would have let 3 run unattended; approvers approved 0 and rejected 0 of those ruled on (agreement n/a)
```

Once approvers have ruled, "agreement" is the share of would-be-automatic proposals they approved. That number, over enough proposals, is the case for changing `mode` to `enforce`.

**Replay** answers the next question: what would a changed policy have done? Copy the policy files, edit the copy, and replay the recorded proposals against it. The live policy is untouched. Here the candidate switches the onboarding action to `enforce` and raises the backlog limit from 5 to 12:

```text
> .\scripts\autonomy.ps1 replay var\candidate

onboarding_queue_escalation
  replayed 4 recorded proposal(s): 2 would be decided the same
  would newly run unattended: 1
    approvers had approved 0, rejected 0, not yet ruled on 1
  would newly go to a human:  1
```

Two things are visible before anyone touches production. The 11-task backlog would now be raised without a human, and no human has ruled on it yet, so there is no evidence for that change. And releasing it uses up the daily count of three, which pushes the fourth ticket of the day to a human. If an approver had rejected a proposal that the candidate would release, replay prints its decision id as a warning.

## Adding your own workflow

The onboarding workflow was added after the marketing one, as a test of this list. It needed one KPI, one policy file, one contract and one agent module. No gateway code names either workflow or its actions.

The folders below are this repository's, which hold the worked example. For your own workflows, keep the same folders in a content directory of your own (`.\scripts\init_content.ps1 <dir>`, then `AOA_CONTENT_DIR` in `.env`); every script then reads them from there. See [PRODUCTION.md](PRODUCTION.md).

1. **Name the decision and its owner.** One sentence: "Which systems are holding up new hires, and which backlogs need their owner's attention?" If nobody owns the decision, stop here.
2. **Certify the numbers.** Add each KPI the decision needs to a pack in `semantic-packs/` as complete SQL, with its golden value and at least one tempting wrong query. If a convention is a filter that must always apply, add it under `guards:`. Run `scripts\verify_packs.ps1`.
3. **Declare the action.** Add it to a file in `policies/` with the owner: fields, limits, what makes two proposals the same (`duplicate`), approver roles, an example and scenarios. Start with `mode: shadow`. Run `scripts\verify_policies.ps1`.
4. **Write the agent.** A module in `agents/` that defines the items in the table below. The shared loop in [`agents/runtime.py`](../agents/runtime.py) does the rest: identity, evidence, proposing, carrying out, reporting outcomes, resuming after approval.
5. **Write the contract.** A file in `workflows/` naming the agent and approver identities, the KPIs, the actions and the rehearsal. Run `scripts\verify_workflows.ps1`.
6. **Provision identities.** `scripts\bootstrap.ps1` reads the contracts, creates a non-admin account for every identity that does not exist, and registers each with the gateway under its role. Approvers are also listed by address for signing in; one marked `token: false` gets no account or token. `verify_workflows` fails a contract whose approver role also proposes.
7. **Run in shadow.** `scripts\run_agent.ps1 -Workflow <name>`. Approvers rule with `scripts\approve.ps1`. The agent carries out approved actions with `-Resume`.
8. **Widen on evidence.** Read `scripts\autonomy.ps1`. Replay a candidate policy. Change `mode` or a limit through a reviewed change to the policy file.

What an agent module provides:

| Name | Purpose |
| --- | --- |
| `WORKFLOW` | The contract's name. |
| `QUESTIONS` | The questions to ask Auto Ontology, by key. Used with `-Evidence ontology`. |
| `certified_statements()` | The same keys mapped to certified pack SQL. Used with `-Evidence certified-sql` and in the rehearsal. |
| `REQUIRED_COLUMNS` | Columns each answer must contain. An answer without them is refused, and the agent stops without acting. |
| `findings(evidence)` | Lines describing what was found. |
| `build_proposals(evidence)` | The proposals, as `(action, params)` pairs. Plain code, no model. |
| `headline(action, params)` | One line describing a proposal. |
| `EXECUTION` | A description of how the action is carried out. |

Your agent does not have to use this runtime, or Python. The contract with the gateway is three HTTP calls, and any framework can make them.

| Call | Who | Purpose |
| --- | --- | --- |
| `POST /certified` `{metric}` | agent | Run a pack metric's certified SQL as the read-only role. Returns `{answer_id, sql, rows}`, kept like any answer. A question through `POST /api/chat/completions` returns its answer id in the `x-aoa-answer-id` header. |
| `POST /policy/evaluate` `{action, params}` | agent | Get a decision. `params.evidence_sql` carries the SQL and `params.evidence_answers` the answers cited. The proposal is recorded. If it repeats an earlier one, the answer names it in `repeat_of`, and carry out nothing unless the decision is `AUTO_EXECUTE`. |
| `GET /decisions?status=pending` | agent or approver | Own proposals, or those the caller may approve. Also `GET /decisions/{id}`. |
| `POST /decisions/{id}/resolve` `{verdict, note}` | approver | `approve` or `reject` an escalation. Where two approvals are required, the first leaves it `pending`; an expired one is refused. |
| `POST /decisions/{id}/outcome` `{status, detail}` | agent | Report `executed` or `failed`, for an action without a connector. |
| `POST /decisions/{id}/execute` | agent | For an action with a connector (`executed_by: gateway` on the decision): the gateway carries it out once and records the outcome. |
| `GET /policy` | anyone verified | The actions the caller may propose (their fields) or approve (everything, limits included), and the policy version. Limits are not shown to proposers. |
| `GET /approvals` | approver, in a browser | The approval page: sign in with Auto Ontology, then rule. Its own routes (`/approvals/api/...`) accept only the page's session cookie ([PRODUCTION.md](PRODUCTION.md), section 5). |

Every call goes through the same identity checks as a question: a verified credential and a matching declared identity.

## Using this across an enterprise

The method scales by adding contracts, not by adding gateway code. A suggested split of ownership:

| Team | Owns | Changes go through |
| --- | --- | --- |
| Data or analytics engineering | KPI packs and their guard rules | Pull request; `verify_packs` in CI |
| Each business function | Its policy file: limits, mode, approver roles | Pull request; `verify_policies` in CI |
| Each workflow team | The agent and its contract | Pull request; `verify_workflows` in CI |
| Platform team | The gateway, the identity registry, the ledger store | The platform's normal release process |
| Risk or audit | Read access to the ledger, the scorecard and the policy history in git | Nothing to change; everything is a file or a record |

The scorecard is per action, so it doubles as a portfolio view: which workflows exist, how much each does unattended, how often humans disagree with policy, and where proposals are piling up unanswered.

How to connect the data side to Databricks, Snowflake and other platforms is in [ENTERPRISE_ADOPTION.md](ENTERPRISE_ADOPTION.md).

### What to replace for real use

| In this repository | Replace with | State |
| --- | --- | --- |
| "Carry out" writes a line to `var/agent/executed_actions.jsonl`, or a dry-run webhook (the onboarding ticket) | An `execute:` connector pointed at your system of record, or a receiver in front of it that honours the idempotency key | The webhook connector is built and was run against a test receiver; no real system connected |
| Approvers use `scripts\approve.ps1` or the gateway's approval page | Your approval tool (chat, ticketing) calling `/decisions/{id}/resolve` as the signed-in approver, or the page itself | The page is built and was run live on a temporary gateway; a chat or ticketing tool is to build |
| Approver roles come from the contracts, by e-mail address | Groups from your identity provider mapped to approver roles | Needs upstream to report groups; it does not |
| The ledger is a JSON-lines file read by one gateway process | `AOA_LEDGER_STORE=postgres`: a database several gateways share and can only append to; daily caps are computed from it | Built and run with two gateways; not the default here |

### How this relates to other tools

- **Agent frameworks** (for building the agent). Use whichever you like. The agent only needs to make the HTTP calls above.
- **Tool-call governance**, such as Microsoft's open-source [Agent Governance Toolkit](https://opensource.microsoft.com/blog/2026/04/02/introducing-the-agent-governance-toolkit/) or a general policy engine, decides whether an agent may call a tool with given arguments. That is a different question from whether the number behind a business action is the certified one, and whether the business owner's limits allow it. The two fit together. We have not run them together.
- **Semantic layers** define what a metric means. They do not sit between an agent and an action. Here the pack's guard rules are what connects the two.

## Limits worth knowing

- The guard check reads the SQL, not its result, and is strict about form: the certified filters must be `AND` conditions of `WHERE` or `ON`, or of the `FILTER (WHERE ...)` of every aggregate the query outputs. Another equivalent form escalates (GAPS, R1). The result is checked by `evidence.answers`, for the metrics an action lists.
- Without `evidence.answers`, `evidence_sql` is supplied by the agent, and the check catches drift, not a dishonest agent. With it, the figures come from answers the gateway kept; a proposal field no answer column backs is still the agent's (GAPS, R9b).
- Answers from a model vary between runs. The rehearsal uses certified SQL for that reason, so it tests the logic and the policy, not the model.
- A repeat is recognised per agent identity and by comparing the declared target fields as text. A repeat of a waiting request keeps the first proposal's numbers (GAPS, R9d).
- With the file ledger, one gateway process holds the record and its call budgets; use the Postgres ledger for more than one, which shares both.
- Neither worked action changes a real system: the shift is written to a file by the agent, and the ticket goes to a dry-run connector.
