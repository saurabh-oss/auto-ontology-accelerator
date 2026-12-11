# Narration: Video 1: An onboarding agent that has to earn its autonomy

The words to record, scene by scene: 1371 words, about 9:47 at 145 words a minute.
Generated from SCRIPT.md by tools/script_timing.py; edit SCRIPT.md, not this file.

Record each scene as its own file named by its id (for example `A1.wav`), or one file with a short pause between scenes.

## A1. Cold open: four systems, no owner

*About 29 seconds.*

A new hire starts on Monday. Their laptop is ordered in the IT service desk. Their accounts are created in the identity system. Their training is assigned in the learning system. Their paperwork sits in the HR system.

Four systems, and nobody owns all four. So when a first week goes wrong, it is rarely one team's fault, and it is rarely anyone's job to notice.

## A2. The three questions

*About 37 seconds.*

That is a good job for an AI agent. It can look across all four systems every hour and never get bored.

But noticing is the easy half. The moment the agent wants to do something about it, three questions arrive. Is the number it acted on right? Who said it was allowed to? And afterwards, can anyone show why it happened?

This video follows one agent through all three, in a real run. The idea fits in one line: agents propose; proof and policy decide.

## A3. What it is built on

*About 27 seconds.*

Underneath is NVIDIA Auto Ontology, used exactly as published. From our sample HR tables, with their cryptic column names, it drafted the business terms: Employee Master, Onboarding Task, Enrollment, and the joins between them.

That tells an agent what the tables mean. It does not tell the agent what it is allowed to do. That is the part this project adds.

## A4. The design: one door, three files

*About 45 seconds.*

Here is the whole design. The four systems of record load into a warehouse. Auto Ontology reads it, with permission to select and nothing else.

The agent has its own named identity, and it is not an administrator. It never touches a system or the warehouse directly. Everything goes through one door: the gateway.

Three plain files hold everything that is specific to onboarding. A KPI pack says what "overdue" means. A policy file says what the agent may do alone. A workflow contract says who owns the decision and who approves the rest. The gateway itself has no code that knows about onboarding.

## A5. Proof: what "overdue" means

*About 54 seconds.*

Start with the number. What does "overdue" mean? In this warehouse there is no overdue status. Overdue means a task that is still pending and past its due date.

A person or a model could easily get that wrong, so we wrote the wrong versions down, as traps. One filters on a status that does not exist, and finds zero overdue tasks, where the true count is twenty-two. Another treats every pending task as overdue, and blames the HR system for seventeen tasks, when the real backlog is eleven tasks in the identity system.

An agent acting on either would raise the wrong ticket in the wrong system. So the certified definition, its expected answer and both traps are checked on every change, with no model involved.

## A6. Policy: the owner's limits, as tested code

*About 79 seconds.*

Next, the limits. This file was written for the People Operations owner to read. Up to five overdue tasks in one system is a slip, and the agent may raise it alone. More than five is a backlog, and a person looks at it. A ticket that would name an employee always goes to a person. No more than three tickets a day. And one ticket per system, however often the agent runs.

Three more lines matter. A proposal must cite the certified backlog, as the gateway itself counted it. A request nobody rules on expires after seventy-two hours. And the ticket is raised by the gateway, through a connector, never by the agent. For now, that connector is a dry run.

And one word at the top: shadow. The action is new, so for now a person rules on everything, and the gateway records what it would have done.

Every one of those limits has a test scenario in the same file. Across the three actions in this project, that is fifty-four checks, and if a limit is never tripped by a scenario, the build fails.

## A7. The agent runs

*About 49 seconds.*

Now run the agent. First it asks the gateway for the certified backlog. Identity: eleven overdue tasks. The service desk: five. Learning: four. HR: two.

It proposes four tickets, each citing that answer. Then the gateway decides, not the agent. It checks the figures against the certified result, and the proposal against the owner's limits.

The identity backlog is over the limit of five, so it goes to a person. The other three are inside every limit. Policy would have let them run. But the action is in shadow mode, so they wait for a person too, and the gateway notes what it would have done. Each request expires in seventy-two hours if nobody rules.

## A8. A person rules

*About 52 seconds.*

Here is the approver's queue. Each request carries its numbers, the answer it cites, its reason, and whether policy would have allowed it.

The approver is a separate account with a separate role. The gateway refuses a ruling from the agent, from anyone without the approver role, and from whoever made the proposal. Approvers can rule at a command line, as here, or sign in to an approval page the gateway serves.

We approve the HR ticket, and reject the learning one, because that team is already on it. Then exactly one action is carried out, the approved one, and the gateway carries it out, not the agent. Here that is a dry run: the gateway records the ticket it would have sent.

## A9. Run it again

*About 48 seconds.*

Now the step people do not expect. Run the agent again. It is on a schedule, and the problem has not gone away, so it finds the same four backlogs and proposes the same four tickets.

This time nothing new is raised. Two requests are still waiting, so the gateway answers with the request that already exists. The one we rejected is refused for a day. The one that was carried out is refused too.

The agent keeps no memory of its own. The gateway recognises the repeat from its ledger, which the agent cannot edit. We added this after re-running our own agent left the approval queue full of the same requests.

## A10. Earning autonomy

*About 59 seconds.*

Everything you just saw is in the record. Six proposals. One approved, one rejected, two still waiting, one carried out. And the line that matters: of the proposals policy would have allowed, how often did a person agree?

Here it is fifty percent, from two rulings, which is far too little to act on. Over a few weeks, that number becomes the case for letting the agent act alone, or the reason not to.

And before anyone changes a limit, they can replay the change against history. This candidate policy switches shadow mode off and raises the limit from five to twelve. The replay says four proposals would be decided the same. One would now run with no person involved, and nobody has ruled on that one yet. One would now go to a person. Nothing live was touched.

## A11. How it was built

*About 49 seconds.*

A word on how this was built, because it shaped the design. The first version was scaffolded from a design conversation, before anyone had read the upstream code. A lot of it was wrong. Our first gateway trusted a header that said who the caller was, so anyone could claim to be anyone.

We kept a file of everything that turned out wrong: what was fixed, and what is still open. It ships with the project.

And the onboarding workflow you just watched was the second one we built. The first moves marketing budget. Adding the second took a definition, a policy, a small agent and a contract, and no change to the gateway.

## A12. What this is, honestly

*About 40 seconds.*

So what is this, honestly? A proof of concept. The warehouse is synthetic. The ticket is a dry run: the gateway records what it would send, and nothing is connected to Workday or ServiceNow. Approver roles come from the workflow contract, not from your directory, because Auto Ontology reports no groups. Some figures, like the agent's confidence, are still the agent's own word, checked only against limits. And actions about one named employee are not built.

What is real is the control: the identity checks, the decisions, the approvals and the record.

## A13. Close

*About 20 seconds.*

If you are building agents that act across your employee systems, the reusable part is this. Every workflow is four files a business owner can read, behind one door that decides. The code, and the list of what is still open, are on GitHub.
