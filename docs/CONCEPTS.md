# Concepts: ontology, Auto Ontology, and this project

A plain-language introduction for anyone new to the subject. It explains three things in order: what an ontology is, what NVIDIA Auto Ontology does, and what this repository adds. The [project website](https://saurabh-oss.github.io/auto-ontology-accelerator/#basics) covers the same ground with interactive examples.

## 1. What is an ontology?

Data is stored for machines. Tables have names like `fct_crm_conv` and columns like `deal_stg_cd`. People ask questions in business words: *revenue*, *customer*, *overdue*.

An **ontology** is the agreed map between the two. For every piece of data it answers six questions:

| Question | Example from this project |
| --- | --- |
| What does it mean? | "Conversion Event" is a deal credited to a marketing campaign |
| Where is it? | It lives in the table `mktg_gold.fct_crm_conv` |
| What is it connected to? | Each conversion links to a Campaign and an Account |
| How is it calculated? | Return on ad spend = booked last-touch revenue ÷ ad spend |
| Where did it come from? | Every answer comes back with the SQL that produced it |
| Can I trust it? | Certified by an expert, or still awaiting review |

**An analogy.** Think of your first week in a new job. You can open every spreadsheet, but you do not know that "active customer" excludes trials, or that revenue only counts once a deal is signed. A colleague who explains that is giving you the company's ontology. An AI agent starts every question as that new hire.

Here is one real table from this project, before and after. The right-hand column is what Auto Ontology generated for it, with descriptions shortened:

| In the database | In the ontology |
| --- | --- |
| `fct_crm_conv` | **Conversion Event**: a deal recorded in the CRM, with its attribution, stage and quality |
| `deal_stg_cd` | **Deal Stage**: where the deal is in the sales funnel, `CLOSED_WON` or `PIPELINE` |
| `attr_mdl_cd` | **Attribution Model**: how credit is assigned, `LAST_TOUCH` or `MULTI_TOUCH` |
| `attr_rev_usd` | **Attribution Revenue USD**: revenue credited to a campaign for this conversion |
| `is_new_cust_flg` | **Is New Customer**: whether the customer behind the conversion is new |

## 2. Why it matters: the same word, different numbers

None of the following is a data error. Each is a word whose meaning somebody had to decide, and nobody can guess the decision from the data alone.

**"How many customers do we have?"** In this project's sample data there are four honest answers:

| Definition | Count |
| --- | ---: |
| Accounts in the CRM | 2,500 |
| Accounts with any deal, even a forecast | 1,604 |
| Accounts with a signed deal | 1,282 |
| New customers won | 856 |

Sales, finance and marketing would each pick a different row.

**"Was the flight on time?"** US airline statistics count a flight as on time if it reaches the gate less than 15 minutes after schedule. A flight 14 minutes late is on time. The threshold is a written rule; an agent reading only arrival times would report something else.

**The number with no unit.** In 1999 NASA lost the Mars Climate Orbiter because one team's software reported thruster impulse in pound-force seconds and another's assumed newton-seconds. Both numbers were correct. They did not mean the same thing.

**"Who counts as unemployed?"** The official US rate counts only people who actively looked for work in the past four weeks. Someone who has stopped looking is not in the figure.

People resolve this kind of ambiguity by asking a colleague. An AI agent does not ask. It picks a meaning, writes a query that runs, and gives a confident answer. That is the problem an ontology exists to solve.

## 3. What is NVIDIA Auto Ontology?

Writing an ontology by hand means interviews, spreadsheets and continual upkeep. [NVIDIA Auto Ontology](https://github.com/NVIDIA/auto-ontology) is an open-source library (Apache-2.0) that drafts one automatically from the databases themselves, lets experts correct and certify it, and serves it to any AI agent. Experts review instead of write.

It works in two stages.

**Build the map**

1. **Read the catalog.** Tables, columns, keys and sample values from each connected database.
2. **Draft the meaning.** A model names business terms, describes columns, finds joins and flags personal data.
3. **People certify.** Experts test the draft with real questions, fix what is wrong and mark what is trusted.

**Use the map**

4. **Look up the words.** For each question the agent retrieves the terms, joins and certified formulas it needs.
5. **Write and check SQL.** Every table and column in the query is validated against the catalog before it runs.
6. **Answer, showing the work.** The reply includes the SQL and the steps, so a person can verify it.

In this project's run, on a free API key: 8 tables in, 8 business terms out, 57 column meanings written and 7 joins inferred, in about 13 minutes.

## 4. What does this project add?

**Auto Ontology gives an agent a map. A map does not check who is driving, how fast they are going, or stop a wrong turn.** This repository adds those rules of the road around an unmodified Auto Ontology, plus a safe place to practise.

| Level | What you get | What can still go wrong |
| --- | --- | --- |
| **1. A model and a database** | Fast answers in plain language; SQL that runs | It guesses what columns mean, joins at the wrong level of detail, counts forecasts as revenue, and nothing shows whether the answer is right |
| **2. + NVIDIA Auto Ontology** | Knows what tables and columns mean; follows verified joins; reuses certified formulas; returns its SQL | A formula is only as good as its last review; the model may reword one and lose a rule; anyone can ask anything, as often as they like; nothing stands between an answer and an action |
| **3. + this project** | KPI definitions tested against known-correct values; reworded SQL caught before it drives an action; every caller verified, budgeted and audited; actions decided by written, tested policy; exceptions approved by a named person and recorded; a new action watched in shadow mode before it is trusted; a realistic practice warehouse | See the open items in [GAPS.md](GAPS.md) |

What each level looked like in practice here:

- **Level 1.** A natural-looking query for one campaign's return on ad spend gives 13.55×. The correct figure is 3.54×.
- **Level 2.** With the ontology in place the agent found the right tables every time. Once, it reworded the certified formula and dropped the "signed deals only" rule, reporting 5.53 where the certified answer is 4.05.
- **Level 3.** The same reworded formula is now escalated to a human, with the missing rule named. Of the agent's two proposals, a $4,357 budget shift was approved automatically and a $29,117 one was escalated.

The pieces that do this:

| Piece | What it is for |
| --- | --- |
| Synthetic warehouse | 24,233 generated rows with the traps real data has, so mistakes are cheap |
| KPI packs | Each KPI as complete SQL with a known-correct value and the wrong queries it must not be confused with |
| Guardrail gateway | Checks who is asking, limits how much, masks e-mail addresses, records every decision |
| Policy engine | Decides whether an agent's proposed action runs, goes to a human, or is refused, from limits the business owner wrote down |
| Decision ledger | Records every proposal, who approved or rejected it, and what happened, so that widening a limit is a decision made on evidence |
| Workflow contracts | One file per agentic workflow: the numbers it relies on, the actions it may propose, who approves, and a rehearsal that runs on every change |
| Model gate | Keeps the stack inside a free API key's rate limit |

## Where to go next

- [README](../README.md): run it yourself in four commands
- [WORKFLOWS.md](WORKFLOWS.md): how to build an agentic workflow on this, step by step
- [ARCHITECTURE.md](ARCHITECTURE.md): how the pieces connect, and the trust model
- [ENTERPRISE_ADOPTION.md](ENTERPRISE_ADOPTION.md): a plan for using it on Databricks, Snowflake or BigQuery, alongside the platform's own semantic layer
- [GAPS.md](GAPS.md): what is not solved yet
