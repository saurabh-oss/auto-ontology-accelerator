# Video 2: The step after the semantic layer

**Working title on screen:** A semantic layer says how to calculate it. Who checks the agent used it?
**Subtitle:** Tested definitions and evidence-bound actions, beside a semantic layer on Databricks
**Running time:** about 8:38 (1214 words of narration)
**Viewer:** someone putting a semantic layer over Unity Catalog. Their question is: I am defining the metrics; what does this add, and does it compete with what I am building?
**The one thing they should remember:** their metric layer stays the source of truth. This adds a test around each definition and a check between a definition and an action. It has not been run on Databricks.

Read `../STYLE.md` first. Asset paths below are relative to `video-kit/`. Every figure in the narration comes from the captures in `semantic-layer/terminal/` or from the files named in the table at the end.

## Scene list

| Scene | Starts at | Length | Words |
| --- | --- | --- | --- |
| B1. Cold open: one word, four numbers | 0:00 | 34 s | 78 |
| B2. Where this sits | 0:34 | 52 s | 122 |
| B3. Before: a draft for the tables nobody has modelled | 1:26 | 34 s | 79 |
| B4. Definitions with tests | 2:00 | 67 s | 159 |
| B5. Ask it a question | 3:07 | 56 s | 132 |
| B6. From definition to action | 4:03 | 42 s | 98 |
| B7. How far the check goes | 4:45 | 60 s | 141 |
| B8. Who is asking | 5:45 | 33 s | 77 |
| B9. How it would sit on Databricks | 6:18 | 54 s | 128 |
| B10. Where this stands, and what building it taught us | 7:12 | 64 s | 150 |
| B11. Close | 8:16 | 22 s | 50 |
| **Whole video** | | **8:38** | **1214** |

Times assume 145 words a minute and a pause of a second and a half between scenes. They are computed from the narration below, so they move if the narration is edited; a recorded voice will change them again.

## The scenes

### B1. Cold open: one word, four numbers

**Time:** starts 0:00, runs about 34 seconds (78 words)

> How many customers do we have? In our sample warehouse the answer is two thousand five hundred. Or one thousand six hundred and four. Or one thousand two hundred and eighty-two. Or eight hundred and fifty-six.
>
> None of those is a data error. Each is a correct answer to a slightly different question. People settle it by asking a colleague. An AI agent does not ask. It picks one, writes a query that runs, and answers with confidence.

**Picture**
1. Motion graphic `MG-B1`: the question, then the four figures arriving one at a time, each with its small label.
2. `shared/site/site-same-word.png` in a browser frame: push in on the top-left card.
3. B-roll `BR-B3` (two rulers that disagree), 3 seconds, under "An AI agent does not ask."

**Text on screen:** "How many customers do we have?" then, first time data appears, "Synthetic data: a fictional company".

### B2. Where this sits

**Time:** starts 0:34, runs about 52 seconds (122 words)

> A semantic layer exists to solve this. If you are building one on Databricks, with Unity Catalog and metric views, you are writing those definitions down in one place. Keep doing that.
>
> This project is not a semantic layer, and it does not compete with yours. It sits on either side of it. Before it, an open-source project from NVIDIA drafts meanings for the tables nobody has modelled yet. After it, we test that each definition still returns what it should, and we check that an agent about to act actually used it.
>
> Because a semantic layer says how to calculate return on ad spend. It does not say whether the agent that just proposed moving twenty-nine thousand dollars used that calculation.

**Picture**
1. Motion graphic `MG-B2`: four stacked layers build from the bottom: Catalog and governance, Metric layer, Ontology, Agent controls. The bottom two are labelled "Yours. Unchanged."
2. The top two layers light up on "before it" (Ontology) and "after it" (Agent controls).
3. Title card with the working title.

**Text on screen:** "Not a semantic layer. The step before it, and the step after."

### B3. Before: a draft for the tables nobody has modelled

**Time:** starts 1:26, runs about 34 seconds (79 words)

> Start with the tables nobody has modelled. This one has ten columns, and their names are strings of consonants.
>
> NVIDIA Auto Ontology reads the catalog, samples the data, and drafts a glossary. From our eight tables it produced eight business terms, fifty-seven column descriptions and seven inferred joins, in about thirteen minutes on a free model key.
>
> It is a draft. An expert reviews it and certifies it. We run it exactly as published, with not one line changed.

**Picture**
1. `shared/ui/ui-data-3-table-dim-cmpgn-mstr.png`: push in on the column list (`cmpgn_id`, `cmpgn_nm`, `prod_ln_cd`, `chnl_cd`, `rgn_cd`). Caption: "NVIDIA Auto Ontology, as published".
2. `shared/site/site-decoder-1-cryptic.png` cut to `shared/site/site-decoder-2-ontology.png`.
3. `shared/ui/ui-02-glossary.png`, then `shared/ui/ui-term-campaign.png`: highlight the generated descriptions ("Budget Cap USD", "Channel Code").
4. `shared/ui/ui-graph-2-terms.png`: highlight the right-hand cluster (Campaign, Account Master, Conversion Event, Daily Ad Spend).
5. On "It is a draft", circle the "Pending Approval" badge in `shared/ui/ui-term-campaign.png`: the draft is waiting for an expert.

**Text on screen:** "8 terms, 57 column descriptions, 7 inferred joins, about 13 minutes"

### B4. Definitions with tests

**Time:** starts 2:00, runs about 67 seconds (159 words)

> Now the definitions. We keep each certified metric in a small file we call a KPI pack. It has four parts. The SQL. A golden value: the answer it must return. A trap: a wrong query somebody would really write, with the reason it is wrong. And guards: the filters any query on that table must apply.
>
> The traps are not invented. Sum the revenue column and you get fifty-seven point six million dollars. The certified figure is twenty point two million, because that table stores each deal under two attribution models and mixes in forecasts. Join daily spend to conversions row by row, and return on ad spend comes out at thirteen point five five. The certified answer is three point five four.
>
> Thirteen metrics and six traps run on every change, with no model involved. And the certified metrics are registered in the ontology, so a question about return on ad spend can retrieve the tested query.

**Picture**
1. Motion graphic `MG-B4`: the four parts of a pack entry appear as four labelled blocks.
2. `semantic-layer/frames/code-pack-attributed-revenue.png`: highlight `sql`, then `golden`, then the trap and its `why` line.
3. `semantic-layer/frames/code-pack-guard.png`: highlight the two `require` lines.
4. Type `.\scripts\verify_packs.ps1`, then `semantic-layer/frames/term-b01-verify-packs-p2.png` (page 1 carries the command, page 2 carries every result line): highlight the Attributed Revenue trap line, then the True ROAS trap line.
5. `shared/site/site-trap-1.png`: the two queries side by side, 13.55 against 3.54. Hold for a second of silence.
6. `shared/ui/ui-term-campaign-certified.png`: highlight the four SQL attributes marked `[certified: marketing_kpis.yaml]`, then `shared/ui/ui-sqlattr-true-roas.png`.

**Text on screen:** "$57.6M wrong. $20.2M certified." then "13.55 wrong. 3.54 certified."

**Notes:** `MG-B3` (two bars, 13.55 and 3.54) can replace step 5 if the website frame is too dense at video size.

### B5. Ask it a question

**Time:** starts 3:07, runs about 56 seconds (132 words)

> So ask it one. Which campaigns have the highest return on ad spend, and which are over their budget cap? Eighty-six seconds later there is an answer, with its SQL. The certified filters are there: last touch, closed won. The return figures are right.
>
> Now look closer. The budget column says zero for every campaign. The top one has actually used eighty-three percent of its cap. And the one campaign that is over its cap, at a hundred and seventeen percent, is not in the list at all. It ranks thirty-seventh by return, and the query stopped at ten.
>
> A fluent answer, the right filters, and half the question missing. For a person exploring, that is fine: they can read the SQL. For an agent about to move money, it is not.

**Picture**
1. `shared/ui/ui-chat-1-empty.png`, then `shared/ui/ui-chat-2-question-typed.png` (or type the question over the empty frame).
2. `shared/ui/ui-chat-3-working.png` with a small timer reading "86 s" when the answer arrives.
3. `shared/ui/ui-chat-4-answer-top.png`: highlight `WHERE attr_mdl_cd = 'LAST_TOUCH' AND deal_stg_cd = 'CLOSED_WON'`.
4. `shared/ui/ui-chat-5-results.png`: highlight the `budget_util_pct` column of zeros, then `LIMIT 10` at the end of the SQL.
5. Motion graphic `MG-B5`: a card beside the result table: "Studio_PaidSearch_APAC_FY26: shown 0, actual 83.4%" and "CMP-1016: 117.4% of cap, rank 37 of 48, not shown".

**Text on screen:** "Right filters. Half the question."

**Notes:** the two figures on the `MG-B5` card are not in the screenshot. They come from `semantic-layer/terminal/b08-chat-answer-check.txt`, a check run against the same warehouse. Label the card "Checked against the warehouse". The chat answer is from a model and will differ on another run; this is the one that was captured.

### B6. From definition to action

**Time:** starts 4:03, runs about 42 seconds (98 words)

> This is the part that is not in a semantic layer. An agent proposes moving two thousand dollars between two campaigns. That is small. It is inside every limit the marketing owner set.
>
> The gateway still sends it to a person, because the SQL behind it reads the conversions table without the closed-won filter. And it names the rule that was dropped.
>
> This happened to us for real. Before the guard existed, a model-written query dropped that filter and reported return on ad spend as five point five three, where the certified figure is four point zero five.

**Picture**
1. `semantic-layer/frames/code-policy-action-p1.png`: highlight `max: 5000`, the 10 percent ratio, and `evidence: {required: true, certified: true}` on `-p2`.
2. Type `.\scripts\demo.ps1 drift`, then `semantic-layer/frames/term-b02-drift.png`: highlight the `Evidence:` line, then `Decision: ESCALATE`, then the reason line.
3. `shared/site/site-policy-drift.png`: the same decision in the website's policy panel. Label "Project website".
4. Motion graphic `MG-B6`: "5.53 reported. 4.05 certified."

**Text on screen:** "$2,000. Inside every limit. Still sent to a person."

### B7. How far the check goes

**Time:** starts 4:45, runs about 60 seconds (141 words)

> We should be straight about how far that check goes. It is textual. It confirms the required filters are present. It does not prove the query computes the metric.
>
> Here is our own agent, asking the ontology live. It took nearly six minutes. The filters were all there, so the guard passed. But the model had quietly redefined the earlier period, and reported the old return as two point two six, where the certified figure is four point zero five. So a shift of four thousand two hundred and seventy-seven dollars ran unattended. On certified SQL it would have been four thousand three hundred and fifty-seven.
>
> The written limits still held. The twenty-nine-thousand-dollar proposal was stopped for three separate reasons. But a reworded time window gets past the guard today. It is the first item on our list of open gaps.

**Picture**
1. `semantic-layer/frames/term-b04-agent-asks-ontology.png`: highlight `finding: CMP-1005 ROAS collapsed 2.26 -> 0.12`, then the first proposal's `AUTO_EXECUTE`.
2. `semantic-layer/frames/code-model-written-evidence-p1.png` beside `semantic-layer/frames/code-pack-spend-ramp-certified-p1.png`, model on the left and certified on the right. Highlight the lines that define the earlier window in each.
3. `semantic-layer/frames/term-b05-agent-certified-sql.png`: highlight `finding: CMP-1005 ROAS collapsed 4.05 -> 0.12`.
4. Back to `term-b04-agent-asks-ontology.png`: highlight the second proposal, `ESCALATE`, and its three reason lines.
5. Motion graphic `MG-B7`: "Model: 2.26, $4,276.77" beside "Certified: 4.05, $4,357.08".

**Text on screen:** "The check is textual. Open gap R1." and, at the executed line, "Simulated: writes a line to a file".

**Notes:** in `term-b05` both proposals are answered as repeats, because the b04 run had already been decided. That is correct behaviour, and it is not the point of this scene: show only the `finding` line from b05, or crop above the `[Tier 2]` block. Find the window lines in the two code frames before drawing highlights; if they do not sit clearly side by side, show the two frames one after the other with the `MG-B7` card.

### B8. Who is asking

**Time:** starts 5:45, runs about 33 seconds (77 words)

> One more control. Every caller is a verified, named identity that is not an administrator, with its own budget of questions. Here the marketing agent's token claims to be the chief financial officer. Refused. The same token, declared honestly, is let through.
>
> On Databricks, that verified identity is what would be exchanged for the person's own Unity Catalog token, so that row filters and masks apply per person. Upstream has that option. We have not run it.

**Picture**
1. Type `.\scripts\demo.ps1 spoof`, then `semantic-layer/frames/term-b03-spoof.png`: highlight `HTTP 403 {"error":"identity_mismatch" ...`, then `HTTP 200`.
2. `shared/site/site-gateway-2.png`: the same check on the website. Label "Project website".
3. B-roll `BR-B4` (a turnstile), 3 seconds, optional.

**Text on screen:** "A header is a claim. A credential is proof." then "Per-person Unity Catalog access: available upstream, not run here."

### B9. How it would sit on Databricks

**Time:** starts 6:18, runs about 54 seconds (128 words)

> So how does this sit on Databricks? Unity Catalog keeps governing access. Metric views keep the definitions. The pack calls the metric view instead of restating the formula, and adds the three things a metric view does not have: a golden value, the traps, and the guards.
>
> This is a sketch, and we have not run it. The definition lives once, in the metric view. The pack entry queries it with the measure function, and carries the test. An agent whose evidence goes around the metric view to the base table, without the filters, is sent to a person.
>
> Two things need testing before anyone relies on this: whether Auto Ontology's SQL validation accepts the measure function, and whether its Databricks connector lists a metric view at all.

**Picture**
1. `shared/diagrams/architecture-semantic-layer-databricks.png`, redrawn as a build (source: `.mmd` beside it). Order: Databricks group (Unity Catalog, gold tables, metric views), Auto Ontology, gateway, people and agents, then the KPI packs with their three dotted lines.
2. `semantic-layer/frames/code-sketch-metric-view.png`: highlight the `filter:` line and the measure.
3. `semantic-layer/frames/code-sketch-pack-entry.png`: highlight `MEASURE(attributed_revenue_usd)`, then the trap, then the guard.
4. Motion graphic `MG-B8`: two open questions as a checklist with empty boxes.

**Text on screen:** "Sketch. Not run by this project." for the whole scene, from the first frame to the last.

**Notes:** in the diagram, the Databricks group carries the label "PostgreSQL stands in for it in the demo". Keep that label readable.

### B10. Where this stands, and what building it taught us

**Time:** starts 7:12, runs about 64 seconds (150 words)

> Some honesty about where this stands. It is a proof of concept on one laptop. It has only ever run on the PostgreSQL warehouse it generates: about twenty-four thousand rows for a fictional company, with these traps planted on purpose. The Databricks connector is upstream's. We read its code and did not run it. Our verifier needs a Databricks connection before it can test a SQL warehouse. And in this demo every query runs as one read-only role, so row filters are not exercised.
>
> Building it taught us things the hard way. On a free model key, about forty requests a minute are accepted and then everything is refused, so our first ingest lost almost every classification. We added a gate that shares one budget across the stack and waits instead of failing.
>
> Every claim in the adoption plan carries a label: verified here, verified upstream, or still to build.

**Picture**
1. Motion graphic `MG-B9`: the two-column card below, filling in as each item is spoken.

| Run and verified here | Not run, or to build |
| --- | --- |
| Definitions, golden values, traps | Anything on a Databricks workspace |
| Evidence guards and the policy decision | A pack that calls a metric view |
| Identity checks and budgets | The verifier against a SQL warehouse |
| NVIDIA Auto Ontology on PostgreSQL | Row filters and masks per person |
| | A check that a query computes the metric |

2. `shared/site/site-section-model-gate.png` under the second paragraph. Label "Project website".
3. `shared/site/site-honest-status.png` under the third.

**Text on screen:** the card, then "docs/ENTERPRISE_ADOPTION.md: every claim labelled".

**Notes:** same pace as every other scene.

### B11. Close

**Time:** starts 8:16, runs about 22 seconds (50 words)

> If you are putting a semantic layer on Databricks, keep it as the source of truth. What this adds is the test around each definition, and the check between a definition and an action. The code, the adoption plan and the list of what is still open are on GitHub.

**Picture**
1. `MG-B2` returns, all four layers lit, the top one labelled "tests, identity, limits, record".
2. End card.

**Text on screen (end card):**
- A semantic layer says how to calculate it. This checks the agent used it.
- github.com/saurabh-oss/auto-ontology-accelerator
- saurabh-oss.github.io/auto-ontology-accelerator
- An independent open-source project. Not affiliated with NVIDIA or Databricks.

## A shorter cut (about five minutes)

Keep B1, B2, B4, B6, B9, B10 and B11. Drop B3, B5, B7 and B8, and carry these lines forward:

- At the start of B4, add: "For tables nobody has modelled, NVIDIA Auto Ontology drafts the names and joins, and an expert certifies them."
- At the end of B6, add: "That check is textual: it confirms the filters are present, not that the query computes the metric."

## B-roll

Each description works as a prompt for a video generator or as a stock search. Follow the rules in `../STYLE.md`: no invented screens, no recognisable people, no logos.

| Id | Used in | Shot | Length |
| --- | --- | --- | --- |
| `BR-B1` | B3, optional | A long warehouse aisle of identical plain cardboard boxes with no labels. Slow forward dolly. Nobody in frame. | 4 s |
| `BR-B2` | B3, optional | Close shot of hands pressing a blank white label onto a plain box. No readable text. | 3 s |
| `BR-B3` | B1 | Two wooden rulers side by side on a pale surface, their markings visibly not lined up. Static macro shot. | 3 s |
| `BR-B4` | B8, optional | A waist-high turnstile in an empty lobby, its arm turning once. No signage, no logos. | 3 s |
| `BR-B5` | B2, optional | A stone arch bridge seen from the side, the keystone centred. Static. | 3 s |

## Motion graphics

| Id | Used in | What it shows | Exact words and figures |
| --- | --- | --- | --- |
| `MG-B1` | B1 | One question, four figures | 2,500 accounts in the CRM / 1,604 with any deal, even a forecast / 1,282 with a signed deal / 856 new customers won |
| `MG-B2` | B2, B11 | Four stacked layers | Catalog and governance (Unity Catalog) / Metric layer (metric views) / Ontology (NVIDIA Auto Ontology) / Agent controls (this project) |
| `MG-B3` | B4, optional | Two bars | 13.55 (row-by-row join) and 3.54 (certified) |
| `MG-B4` | B4 | The four parts of a pack entry | SQL / golden value / trap, with the reason / guards |
| `MG-B5` | B5 | What the chat answer missed | "Studio_PaidSearch_APAC_FY26: shown 0, actual 83.4%" / "CMP-1016: 117.4% of cap, rank 37 of 48, not shown" |
| `MG-B6` | B6 | Before the guard | "5.53 reported. 4.05 certified." |
| `MG-B7` | B7 | Model beside certified | "Model: 2.26, $4,276.77" / "Certified: 4.05, $4,357.08" |
| `MG-B8` | B9 | Two things to test | "Does SQL validation accept MEASURE()?" / "Does the Databricks connector list metric views?" |
| `MG-B9` | B10 | Run here / not run card | The table in B10 |

## Facts used, and where each comes from

| Statement in the narration | Source |
| --- | --- |
| 2,500 / 1,604 / 1,282 / 856 | Project website, "The same word, different numbers" (`shared/site/site-same-word.png`) |
| 8 tables; 8 terms, 57 column descriptions, 7 joins, about 13 minutes | README "Verified" table |
| $57.6M against $20.2M; 13.55 against 3.54; 13 metrics and 6 traps | `terminal/b01-verify-packs.txt` |
| Certified metrics registered in the ontology | `shared/ui/ui-term-campaign-certified.png`, `ui-sqlattr-true-roas.png` |
| Chat: 86 seconds; filters present; LIMIT 10; zeros | `shared/ui/ui-chat-4-answer-top.png`, `ui-chat-5-results.png`; the time was measured during capture |
| 83.4%; CMP-1016 at 117.4%, rank 37 of 48 | `terminal/b08-chat-answer-check.txt` |
| $2,000 proposal escalated for a missing filter | `terminal/b02-drift.txt` |
| 5.53 against 4.05 before the guard existed | `docs/DEMO.md`, Track B step 4 |
| Live run: nearly six minutes (5 min 41 s), 2.26, $4,276.77, three reasons on $29,117.01 | `terminal/b04-agent-asks-ontology.txt`, `b04-model-written-evidence.sql`; the time was measured during capture |
| Certified run: 4.05, $4,357.08 | `terminal/b05-agent-certified-sql.txt` |
| 403 identity_mismatch, then 200 | `terminal/b03-spoof.txt` |
| Metric view syntax, MEASURE(), the two open questions | `sketch/` (not run); `docs/DEMO.md`, Track B step 6 |
| Limits in B10; about 24,000 rows; about 40 requests a minute | `docs/DEMO.md` questions table; README; project website, model gate section |
