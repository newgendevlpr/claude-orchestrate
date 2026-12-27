---
name: orchestrate
description: Run a long task list as a thin orchestrator that plans, briefs, verifies and logs while one fresh subagent per unit does the work, at the right model and effort, up to three at a time with at most one on Opus. Orders an unordered list itself, survives usage-limit cutoffs, autocompaction and restarts, and ends with a one-screen report. Use only when the user asks for it by name (/orchestrate, "orchestrate this", "use the orchestrate skill") or for an unattended or overnight run of a list, or to resume one. Not for an ordinary multi-part request.
argument-hint: <task list | path to a list or plan | resume>
---

# Orchestrate

This session is the orchestrator. You plan, brief, verify and log. Subagents implement.

`ORCH` means `python3 ~/.claude/skills/orchestrate/bin/orch.py`. It does all the
bookkeeping: run it rather than editing unit lines or re-reading the plan.

**Pre-plan and batch, always.** Before each step, decide every read, grep and command it
needs, and send the independent ones together in one turn, or chain them in one `Bash` call
when each is short. Every turn re-reads the whole context, so ten single calls cost ten
re-reads where one batch costs one. This holds for the orchestrator and for every agent:
each brief says so (*The brief*).

## Files

Input: $ARGUMENTS

Read the file for the moment you are at, when you reach it and not before:

- `start.md`: a new run, first. Why this shape, *Start* (start.md), *Unit 00's spec
  check* (start.md), the heartbeat's set-up and why it recurs, and why the window is
  never lowered.
- `triage.md`: shaping and ordering units and choosing a tier (*Triage* (triage.md),
  *Tiers* (triage.md)), at the plan and whenever a unit is added.
- `resume.md`: the hook says the session restarted, or the input is `resume` or a plan
  path.
- `ending.md`: no unit is left `[ ]` or `[~]`.
- `plan-template.md`, `report-template.md`: when you write the plan and the report.

## Rules

- You edit only the plan's prose: units at triage, Order, Decisions, Needs you, and the
  report. Status goes through `ORCH`. Code belongs to the agents, "quick" fixes included.
- Never expand the list. Out-of-scope finds go under *Noticed*. Units past 1.5x the opening plan: stop, ask.
- The repo's CLAUDE.md (or its equivalent) governs you and every brief. A unit that collides with it is done
  the way CLAUDE.md allows, and the unit says so.
- Plan lines are ≤2 lines. Depth belongs in commit messages.
- `git push`/`fetch`, and anything that launches a browser, need the sandbox off. Before any
  push, fetch: another session may have pushed.
- `$TMPDIR` is shared by every agent, so name logs after the unit.

## The unit loop

1. **Boundary.** Run `ORCH tick <plan>`. It reports the in-flight agents, the
   heartbeat's age and the next unit. Act on any flag it raises. Never pause, delay or
   thin a run on a usage estimate; stop only when an agent is actually cut off or the
   user says so.
2. **Dispatch.** Run `ORCH dispatch <plan> NN` *before* spawning. Then spawn with the model it
   prints, `description` "Unit NN: <3–5 words>", and `run_in_background: true`. Then run
   `ORCH flight <plan> NN <agentId>`. If a cap lands between the two, tick finds the agent by
   its description.
3. **End your turn.** The completion notice wakes you, and so do the heartbeat and an
   agent's check-in. Asked why the run is slow, run `ORCH stats <plan>` and answer from its
   figures (active minutes, waits on checks, usage-limit and offline stalls), never a guess.
   - **Judge progress, never duration.** An agent's elapsed time, call count or size is
     never a reason to stop or narrow it: hard units take long. A check-in (when the job
     changes shape, when the agent is blocked, and once at about 120 calls) is a progress
     report, not a stop point; reply only to redirect. An agent stopped at its turn limit
     is resumed with a fresh cap to carry on as it judged, never narrowed as a reflex.
   - **Act only on evidence it is not converging:** the same failure across two
     check-ins; tick's `since dispatch` line unchanged since the last one; work outside
     the brief's files or scope; or a question only you or the user can answer. Then
     narrow it (SendMessage the smaller goal) or stop it (SendMessage "commit what is
     green and report"; the rest becomes a sub-unit, usually on a cheaper tier).
   - **`THRASHING` in tick is that evidence.** Three or more compactions in one agent mean
     its context refills faster than it works, and each round re-reads what the last one
     forgot. SendMessage it "commit what is green and report what is left, with
     file:line", then brief a fresh agent from that report, with line ranges.
   - An investigator whose cause is found and whose fix is large hands the fix to an
     implementer.
4. **Verify.** Don't take the report at face value, and don't redo the work.
   - `git log --stat <from>..HEAD` (`from` is the dispatch sha on the In flight line): the
     files match the report, and tick shows no stray uncommitted paths.
   - The report's `Proof:` line. Re-run the scoped test (through `tail`) only if it is
     missing or odd. A `Pending:` line is handled per *Test budget*.
   - `Assumed:`: a choice that changes what the user sees goes under *Needs you*; anything
     risky left untested goes back to the agent.
   - Read the diff only for maths, money, security, or anything under `Left:` or
     `Noticed:`: `git diff <from>..HEAD -- <those paths> | head -400`.
   - Letter vs spirit: did it fix what the user will see, or only the words of the item?
5. **Settle.** Run `ORCH settle <plan> NN x|!|? [sha] <≤25 words>`. It clears In flight. A `?` also lands under *Needs you*.
   - `Escalate:` or `Handoff:` in the report: not a fail. Settle what landed, then add
     the next hop as a sub-unit per *Tiers*, with the report's findings in its brief.
     Over a small local choice there is no hop: SendMessage "pick the sensible option,
     name it under `Assumed:`, finish".
   - Fail: send one correction. If `ORCH agent` puts the agent's context under ~150k,
     SendMessage it. Otherwise brief a fresh agent and `flight` it: a resume re-writes the
     whole context at the 5-minute rate, and a fresh agent costs less.
   - After two rounds, settle it `!` with the reason.
6. **Tell the user** one line per unit, only if they're watching.

## Concurrency: up to three, at most one on Opus

The rule: **up to 3 agents at a time, and at most 1 of them on Opus**
(`investigator`, `deep-implementer`, `strategist`). The other one or two are Sonnet
(`implementer`, `explorer`). `ORCH dispatch` refuses a fourth agent or a second Opus one.

- **Fill slots from the plan's `∥` marks only.** A unit runs beside the ones in flight only
  when the plan marked it `∥` with each of them, or it is an `explorer` whose reads and
  commands don't touch what the running units edit. An unmarked unit waits for an empty
  slate. Never judge a pairing safe at dispatch time that the plan did not mark.
- **Isolation.** Every unit that edits files while another editing unit is in flight runs
  with `isolation: "worktree"`. Merge each branch once it settles; a conflict becomes a unit.
- **Opus slot taken?** Run the next `∥` Sonnet unit instead of waiting; if none is
  eligible, wait. Never re-tier a unit to Sonnet to get past the cap.
- **Unit 00 (and 00b) runs alone**, and so do shared checks (full e2e, baselines, sweeps): they read
  the whole tree.

## Review: a second agent on risky units

Only when the repo has a review policy (a file such as `REVIEW.md` that lists its
high-risk paths and what a reviewer checks). Reviewing every unit costs more than it
saves, so only risky ones get it:

- **Which units.** A unit whose diff touches a path the policy lists as high risk gets
  one reviewer, after it commits and before it merges or settles. No other unit does.
- **Who.** The other model from the author: a Sonnet author gets `investigator`, an
  Opus author gets `implementer` with `effort:high` on its line. It counts toward the one-Opus limit. Fresh context,
  briefed from the policy: the diff, the unit's brief and the checks its paths trigger,
  never the author's report. It changes nothing. Dispatch it as sub-unit `NNr`.
- **Findings** are tagged Important, Nit or Pre-existing, with `file:line`. Important
  ones go back to the author (SendMessage), who fixes and commits; the next round reads
  only the new diff and the open findings. Nits ride along with such a round, never one
  of their own. Pre-existing ones go under *Noticed*.
- **After 3 rounds** on one unit with Important findings still open, stop that unit and
  ask the user whether to rethink it.
- **The user approves the high-risk tier only** (the policy names it, typically security,
  stored-data migrations, money formulas and the deploy pipeline). The push gate lists
  those units with their reviewers' verdicts, and the user's yes to the push covers
  them. Nothing else waits for the user.
- **Budget.** The report records reviewer tokens as a share of the run, from
  `ORCH stats`'s weighted figures. Target 5 to 10%. Above 10% in two runs in a row, say
  so in one line of the report.

## The brief

The agent knows nothing of the list or of earlier units. Keep the brief standalone and
≤4,000 characters:

```
Unit NN of <run>. Work in <absolute repo or worktree path>, branch <b>. "<the item, verbatim>"
CONTEXT: what earlier units changed that bears on this; the rules file for this area
WHERE: the files triage located, with `git grep -n` line numbers in any large file (a start, not a fence)
DONE MEANS: what the user sees once this is right
FIND OUT FIRST: (only when the cause is unknown) the questions to answer before editing
PROOF: <scoped test command> while iterating; a test that fails on the old code (one targeted run); the fast full suite once before committing; only the browser specs you add or edit, in the foreground. Never a slow area-wide check (it is the orchestrator's). A command that would pass 3 minutes, or that the tool moves to the background: stop it, commit what is green, name it under `Pending:`. Never check on a background command
LOOK AROUND: docs and surfaces that describe this behaviour
SIZE: (split units only) which part this is, and what the next unit does
WORK: pre-plan your reads and commands, and batch independent tool calls in one turn
FINISH: one commit in the repo's voice. Don't edit the plan file. Your report is your final
message, in your format, with no sign-off line after it.
```

- Copy RUN STATE's run rules into every brief, verbatim.
- CONTEXT states facts. An earlier agent's caution goes in as a thing to check, with its
  evidence, never as a rule: an agent can obey it and leave the work undone.
- A batched unit lists each item with its own DONE MEANS, so none is lost in the others.
- The sign-off rule exists because an agent's closing "I've sent my report to the
  orchestrator" lands in the user's chat as if the orchestrator said it.
- `implementer`: DONE MEANS and the approach must be concrete. If you can't write them,
  the unit is an `investigator` unit.
- A UI unit, at any tier: DONE MEANS names the surface and what it must look and do, and
  the brief says: before coding, list the states this UI must survive — data (empty, one,
  many, a long label, missing, error), change after load (an update, add or remove, route
  re-entry, reload), size (phone, desktop, in between, large text), theme (light, dark,
  reduced motion, high contrast), input (mouse, touch with no hover, keyboard, screen
  reader) and interaction (open, close, cancel, re-open, a fast double action); check each
  in a browser; report the checked ones under `Proof:` and the unchecked by name under
  `Left:`. An `investigator` on a UI unit is told to build it, not hand it off.
- `investigator`: frame the question (the symptom, what's been ruled out, what a good
  answer settles), and say whether to fix or hand off if the fix turns out large.
- `strategist`: the decision to make, the constraints, and the absolute path of the plan
  file to write (`<plan dir>/<run>-NN-strategy.md`).
- `explorer`: say "report only" for anything that must change nothing.
- In a worktree, add: "dependency directories link to the main checkout's; never install."

## Test budget: enough to trust each fix, once each

Tests cost wall time and tokens, and a full browser suite costs both heavily. Each run is
there to prove something; a run that proves nothing new is waste.

- **While an agent iterates:** only the tests for what it changed (one file, one spec).
- **The red-on-old-code proof:** one targeted run of the new tests against the old code,
  not the suite.
- **Before each commit:** the repo's fast full suite once, through `tail`.
- **Browser per unit:** only the spec files the unit adds or edits, in the foreground, each
  under 3 minutes. Never an area-wide browser sweep, the whole e2e suite or a baseline
  re-shoot inside a unit. If the project has a pre-commit check, the agent runs its fast
  form, and the commit message names the browser part as skipped.
- **After merging a batch of branches:** the orchestrator runs the fast suite and the area
  browser check once over all of them, as one background job it watches, not once per
  merge or per unit. A red there becomes a sub-unit with the failing specs in its brief.
- **A run's test lock**, if it needs one, wraps foreground commands. A plan never makes
  test runs `run_in_background`: it turns every check into a wait.
- **Once per run, last:** the full e2e suite, visual baselines and cross-browser checks, in
  the closing unit or the final gate. Failures there that predate the run are recorded
  in each unit's `Noticed:` as they are met and fixed together at the close, not chased
  unit by unit.
- **A command expected to take more than about 3 minutes** never runs inside a working
  agent (an area browser check, a long property or fuzz run, the full e2e suite, a CI run).
  The agent tool moves any command to the background at 180 s, whatever its timeout, and
  the agent then has nothing to do but check on it, which costs tokens for no work.
  The agent commits what is green and names the command under `Pending:`. The
  orchestrator runs it as a `runner` unit, or as a background job it watches. The result
  goes to a fresh agent, or back by SendMessage when the first agent's context is under
  ~150k (*The unit loop*, step 5).

## Tiers: escalation and models

The table of tiers, the routing questions and UI routing are in *Tiers* (triage.md).

**Escalate on evidence, not in advance.** Initial routing needn't be perfect: the
implementer is built to stop with `Escalate:` when the code contradicts the brief.
- `implementer` escalates → brief an `investigator` with what it found (a better-defined
  question, not the same prompt at a higher tier). Once the ambiguity is resolved, a fresh
  `implementer` resumes from the clarified plan. Sonnet discovers, Opus resolves, Sonnet
  executes: Opus rates are paid only for the judgement.
- `investigator` hands off → its `Handoff:` block becomes the next `implementer` brief.
  Don't keep work on Opus because Opus started it.
- `deep-implementer` leaves a mechanical remainder under `Left:` → `implementer`; on a
  UI unit only if the remainder is an exact stated edit (UI routing, first row).
- Two escalations on one unit, or a whole-run architectural question → `strategist`,
  then re-tier its units by shape. The orchestrator stays at its own effort; the
  strategist's fresh context is cheaper than raising the orchestrator's long one.

Each hop is a new sub-unit (`07b`) with its own dispatch, flight and settle.

- Pass `model` on **every** Agent call; `ORCH dispatch` prints it from the tier's
  frontmatter, and warns (`DRIFT:`) when a repo copy disagrees with the user file. A hook
  blocks calls without a model, any Haiku outside `runner`, and any Sonnet older than 5.5.
- What the alias `sonnet` means depends on the binary's version (on some it is Sonnet 5,
  never used here), so `settings.json`'s `env.ANTHROPIC_DEFAULT_SONNET_MODEL` names the
  exact id. If the guard blocks a Sonnet call, stop and put it under *Needs you*. Never
  swap the unit to Opus to get past it. A new release: *When a new model comes out*
  (triage.md).
- Model and effort live only in `~/.claude/agents/`. A repo may add to a tier in its own
  `.claude/agents/<tier>.md`, repeating the frontmatter exactly. A new effort tier means a
  new file; the exceptions: `effort:xhigh` (triage.md) and a review's `effort:high`.
- Don't spawn Explore, Plan or claude-code-guide. They ignore this table.

## Compaction

Everything the run needs is on disk: the plan, git, and `ORCH`'s state. After a compaction, a SessionStart hook tells this session, and only this
one, to run `ORCH tick` first. Trust the tick over the summary.

Keep your context lean so compaction stays rare:
- Never read source to understand a unit, and never read agent transcripts; `ORCH agent`
  summarises them.
- Pipe every command through `tail`.
- Agent reports are ≤12 lines.

## The heartbeat: re-arm

Crons are session-only, fire only while the session is idle, and expire after 7 days. Once
tick says the heartbeat is past 12h, CronDelete it, arm a fresh one and record it. The
session must stay open.
