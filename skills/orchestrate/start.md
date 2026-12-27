# Orchestrate: start

**Why this shape:** context is the cost, not effort. Every turn re-reads the whole
context, so a session that runs its units inline pays for each earlier unit again on
every later turn, while the output it actually writes stays small. One fresh agent per
unit keeps each unit's context inside the agent, where it dies with the unit. For the
same reason a session that has carried long discussion never orchestrates: it writes the
plan file and the user opens a fresh session.

**An agent's start is paid on every turn.** What it loads at the start (CLAUDE.md, the
memory index, skill descriptions, MCP tool names, every tool's schema) is re-read on each
call. The tier files set a short `tools:` list and `omitClaudeMd: true`, which keep an
agent's start small; it reads CLAUDE.md itself.

## Start

1. **What to run.**
   - A path to a plan (it has `## RUN STATE`), or `resume`: go to *Resume* (resume.md).
   - A list, or a path to one: that is the run.
   - Nothing: the list is in the user's message. If there is none, run `ORCH active`. Offer to
     resume a marked run, or else ask for the list.

   Then load every deferred tool the run will use, in one `ToolSearch`:
   `select:CronCreate,CronDelete,SendMessage,TaskStop,PushNotification,EnterWorktree`,
   plus any ticket-tracker tools the repo's CLAUDE.md asks for.
2. **The tree.** Run `git status --porcelain | head -5`.
   - Clean: `git switch -c run/<YYYY-MM-DD>-<slug>` from HEAD.
   - Dirty: the uncommitted work belongs to someone, perhaps another live session. The run
     must neither commit it nor trip on it, so default to `ORCH worktree <slug>`, then
     `EnterWorktree` with the path it prints. It branches from HEAD and links
     the main checkout's dependency directories. If the list is about finishing that uncommitted work, make it the Start
     question instead: commit it first, or run in place with agents staging only their own
     paths.
3. **Plan: a spec check decides whether the planner runs.** An Opus medium agent looks
   at the spec and decides whether it is granular and triaged enough to check on its own,
   or an xhigh planner still needs to run, with its disposition set as slightly cautious.
   No code changes before the plan. Every run, however short.
   1. Write the skeleton `<main checkout>/.claude/runs/<YYYY-MM-DD>-<slug>.md` from
      `plan-template.md` beside this file: RUN STATE filled (branch, base = HEAD now,
      worktree, push, run rules), the user's list verbatim under *Units* as plain `> `
      lines, and the paths you located per *Triage* (triage.md) step 1 beside each, under one unit
      line so `ORCH dispatch` finds it: `- [ ] 00 investigator · spec check — the list`
      for a spec (it already names units, tiers and an order), or
      `- [ ] 00 strategist · plan — the list` for a plain list, which has nothing to
      check. Always address the plan by its absolute path. Never push unless the user's
      instructions for the run say so.
   2. Dispatch unit 00 and wait for it. Unit 00, and 00b after it, run with nothing beside.
      - `00 investigator · spec check` (Opus medium): its brief is the plan's absolute
        path and *Unit 00's spec check* below. It ends `Spec check: pass` (it wrote the
        plan) or `Spec check: plan` with the checks that failed (it wrote no units). On
        `plan`, add `- [ ] 00b strategist · plan — the list` and dispatch it with the
        strategist's brief plus the check's findings, so nothing is checked twice.
      - The strategist's brief (Opus xhigh): the plan's absolute path, "apply SKILL.md's
        *Triage* (triage.md) and *Tiers* (triage.md) to this list and write the Units, **Order:** and *Needs you*
        into the plan file; mark `∥` every unit that is safe to run beside others, naming
        which, per *Triage* (triage.md) step 3; read source where a tier, an order or a `∥` depends on
        it; no code".
   3. Check what was written, don't redo it: every item of the list is in a unit, each unit
      line parses (`ORCH tick` lists them), an `implementer` unit has its result, approach
      and check, a tier above `investigator` says why, and the user's named priorities hold. Fix format only; a disagreement
      on substance goes back to its writer once by SendMessage.
4. **Mark and arm.**
   - `ORCH mark <plan>`: the compaction hook keys on it.
   - The heartbeat (below).
   - `caffeinate -i -w $CLAUDE_PID` with `run_in_background: true`, so the machine doesn't sleep
     through the run (macOS; skip it elsewhere). Record it with
     `ORCH event <plan> caffeinate <taskId>`.
5. **Say back, in ≤3 lines:**
   - the unit count and tier mix, and who planned (the spec check, or the strategist after it);
   - the `**Order:**` line;
   - where it runs (branch, or worktree).

   For a list of 12 units or fewer, add one more line: a plain session may cost less
   (the orchestrator is a large share of a short run's cost). Then carry on; the choice
   stays the user's.

   Ask at most one question, the one that unblocks most. Other decisions wait under *Needs
   you* while the run carries on.

## Unit 00's spec check

Its brief adds: "Read the list (a spec), SKILL.md's *Triage* (triage.md), *Tiers* (triage.md) and *Concurrency* (SKILL.md),
and `plan-template.md`'s unit format. Decide whether the spec is granular and triaged
enough to run as written. Read source only to spot-check what the plan rests on. No code."
It checks:

1. **Units:** every item sits in a unit one agent can finish; each names its tier; an
   `implementer` unit has its result, approach and check, and a tier above `investigator`
   says why.
2. **Done when:** each unit ends in something checkable (a test, a measurement, a file),
   not an activity.
3. **Order and `∥`:** an order is stated; units run side by side share no file (check the
   paths) and fit *Concurrency* (SKILL.md).
4. **Open choices:** no unit leaves its worker a choice between materially different
   approaches. A small one the check settles itself, with a one-line reason.
5. **Facts:** up to 5 spot-checks of what the plan rests on (the base sha, paths, a count,
   a `file:line`).
6. **The user's words:** no unit contradicts a quoted ruling or reaches past the list.

**Disposition: slightly cautious.** On a pass it writes the Units, **Order:**, `∥` marks and
*Needs you* from the spec, noting each correction on the unit it touches. A correction that
leaves every unit's shape alone (a re-measured count, a moved `file:line`, the base sha) is
made in place and doesn't count against the spec. One gap it closes itself (a done-when it
can state from the spec's own words, a small pick) still passes. A failed check, a second
gap, a fact that moves a unit's target, or a doubt that reading can't settle is
`Spec check: plan`. When torn, `plan`.

## The heartbeat

Arm it at Start, and keep it until the run ends. Call `CronCreate` with cron `7,37 * * * *`,
`recurring: true` and this prompt. Then run `ORCH heartbeat <plan> <jobId>`.

> Orchestrate heartbeat for <plan>. Run `python3 ~/.claude/skills/orchestrate/bin/orch.py
> tick <plan>` and act on it. Every in-flight agent working: reply "waiting", nothing
> more. CUT OFF or STOPPED: SendMessage it "The limit has reset. Continue exactly where you
> stopped." and `orch.py event <plan> resumed NN`. STALLED with no test running: brief a
> fresh agent to review its tree. Finished: verify and settle. Nothing in flight: continue per
> ~/.claude/skills/orchestrate/SKILL.md. Any other flag: do what it says. The run is over, or
> only the user is left: CronDelete this job.

**Why recurring, not a one-shot at the reset:**
- A firing during a cap is a free 429.
- A firing while an agent works is a warm turn or two, and it keeps
  the 1-hour cache warm through long units.
- A one-shot is a single point of failure: if it fires into a network outage, the run
  idles until someone notices.
- It needs no reset time.

The 12-hour re-arm is in *The heartbeat: re-arm* (SKILL.md).

## Compaction: the window

**Never lower the window for a run.** `autoCompactWindow` is set per model, and every
agent compacts at its own model's setting, so lowering Opus to 150k for this session
lowered every Opus agent too. A small window leaves a unit little room after its start:
it compacts again and again, re-reads the same files and commits nothing. Keep Opus
and Sonnet at 250k or more. An agent file's
`autoCompactWindow` can only lower its own window, never raise it. This session stays
lean by the rules below, not by a low window.

Those rules are in *Compaction* (SKILL.md).
