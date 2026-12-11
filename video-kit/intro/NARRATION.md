# Narration: Video 0: Agents can answer. Can they act?

The words to record, scene by scene: 1067 words, about 7:34 at 145 words a minute.
Generated from SCRIPT.md by tools/script_timing.py; edit SCRIPT.md, not this file.

Record each scene as its own file named by its id (for example `I1.wav`), or one file with a short pause between scenes.

## I1. One question, four answers

*About 34 seconds.*

Ask a simple question of a company's data. How many customers do we have?

In our sample data there are four honest answers. Two thousand five hundred accounts in the CRM. One thousand six hundred and four with any deal at all. One thousand two hundred and eighty-two with a signed deal. Eight hundred and fifty-six new customers won.

None of these is a data error. Each one is a decision somebody made about what a word means.

## I2. What an ontology is

*About 54 seconds.*

An ontology is where those decisions are written down. It is the agreed map between the words people use and the data machines store.

Data is stored for machines. Tables and columns get short, cryptic names. People ask about revenue, customers and overdue tasks.

For every business word, an ontology answers six questions. What does it mean? Where does it live? What is it connected to? How is it calculated? Where did this answer come from? And can I trust it?

Think of your first week in a new job. You can open every spreadsheet, but nobody has told you that an active customer excludes trials, or that revenue only counts once a deal is signed. An AI agent starts every single question as that new hire.

## I3. Why agents need one

*About 38 seconds.*

People handle this by asking a colleague. An agent does not ask. It picks a meaning, writes a query that runs, and gives a confident answer.

Here is one from our sample data. A natural-looking query for one campaign's return on ad spend gives thirteen point five five. The correct figure is three point five four. The query ran without an error. It joined daily spend to conversions row by row, and counted the same spend many times over.

Nothing in the answer tells you it is wrong.

## I4. What NVIDIA Auto Ontology does

*About 63 seconds.*

Writing an ontology by hand means interviews, spreadsheets and constant upkeep. NVIDIA Auto Ontology is an open-source library that drafts one automatically, from the databases themselves.

It reads the catalog: tables, columns, keys and sample values. A model names the business terms, describes each column, infers the joins, and flags personal data. Then experts test the draft, correct it, and certify what they trust. Experts review instead of write.

When a question comes in, the agent looks up the terms and certified formulas it needs, writes SQL that is checked against the catalog, and returns the answer with its SQL and steps, so a person can verify it. Any agent can use it, through MCP, a command line or an API.

On our sample warehouse, with a free API key, it turned eight cryptic tables into eight business terms, fifty-seven column descriptions and seven joins, in about thirteen minutes.

## I5. From answers to actions

*About 55 seconds.*

That solves meaning, for questions. But agents are now asked to act: to move budget, raise a ticket, change something in another system. Auto Ontology is read-only by design. Anything that acts is left to you.

And the moment an answer is about to become an action, three new questions arrive. Is the number the agent acted on the certified one? Who allowed it to do this, and up to what limit? And afterwards, can anyone show why it happened?

The first question is not academic. With the ontology in place, our agent found the right tables every time. But once, it reworded a certified formula and dropped the rule that only signed deals count. It reported five point five three, where the certified answer is four point zero five.

## I6. What this project adds

*About 110 seconds.*

This project is built for that stretch. We call it a decision layer for enterprise agents. It wraps NVIDIA Auto Ontology exactly as published, and adds four things.

First, one door. Every agent gets its own named identity, never an administrator, and every request passes a gateway that checks who is calling and how much they have used, and writes it to an audit log.

Second, certified numbers. Each KPI is written as complete SQL with the value it must produce, and the wrong but plausible queries it must not be confused with. Thirteen definitions and six traps are checked on every change, with no model involved. When an agent proposes an action, the gateway compares the figures it rests on with the certified result, and checks that its SQL keeps every certified rule.

Third, the owner's limits, as tested code. What an agent may do alone is written by the business owner in a policy file, with scenarios that must be allowed, escalated or refused. Three actions, fifty-four checks, and a limit that no scenario trips fails the build. Anything outside the limits waits for a named approver, at a command line or on an approval page. Nothing approves its own proposal, and the same action is decided once, however often the agent runs.

Fourth, autonomy that is earned. A new action starts in shadow mode: people rule on everything, while the gateway records what it would have done. A scorecard shows how often people agreed, and a new limit can be replayed against that history before anyone widens it.

## I7. Why an enterprise would use it

*About 76 seconds.*

Why use this rather than build it? Because this stretch is the same for every team, and it is the part a security review and a business owner will ask about first.

The reusable unit is a workflow contract. A workflow is four small files a business owner can read: a KPI pack, a policy, a short agent, and a contract that ties them together and is rehearsed on every change. Our second workflow, for employee onboarding, was added this way, with no change to the gateway.

NVIDIA's project stays untouched and pinned to one version, so its improvements stay yours to take. This runs on one machine with Docker, and has run on a Kubernetes test cluster from a Helm chart installed beside NVIDIA's own. The gateway has a hundred and ninety-three tests, and can send its traces to any OpenTelemetry collector.

And it says plainly what it is: a proof of concept. The data is synthetic, actions stop at a dry run, and nothing has run on Databricks yet. A file in the repository lists what is still open.

## I8. Close

*About 23 seconds.*

So: Auto Ontology gives an agent a map of what your data means. This project adds the rules of the road, and a driving record.

The next video follows one agent through a real run, across HR, IT, identity and learning systems. Another shows where this sits beside a semantic layer on Databricks.
