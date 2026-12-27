# Orchestrate: triage

## Triage: the list in the order that costs least

The orchestrator does step 1 for the skeleton; unit 00 (the spec check on a pass, else the
strategist) does steps 2–4 (*Start* (start.md) step 3). A unit added mid-run (an escalation hop, a
user's new item) is triaged by the orchestrator with these same rules.

The user's lists are usually unordered. Their order is not an instruction unless they say so
("in this order", "X first"), and priorities they name always win.

1. **Locate, don't read.** For each item, `git grep -l '<identifier or UI string>'`, or
   `ls`. You want names and paths only: reading source belongs in the agent's context, not
   yours. If you can't place an item, its brief starts with FIND OUT FIRST.
2. **Shape units.**
   - **Merge** items that touch the same file or behaviour: one agent reads that area once.
   - **Batch small related items** into one unit even when their files differ, when each
     alone would be a short job. Every agent pays a startup cost before its first edit:
     CLAUDE.md, the rules files, finding its way around. Four 10-call items cost that
     once as one ~40-call unit, and four times as four agents. Batch only items that share a
     tier and an area a single reader handles well together, keep each item's DONE MEANS
     separate in the brief, and stop at ~40–60 calls a unit: past that, context and cost
     grow faster than calls.
   - **Split** anything likely to pass ~80 tool calls (a whole page, a new feature, "audit
     X") into commit-sized units, each with its own DONE MEANS.
   - **A sweep** (one rule at many sites: a number format, a label, a copy pattern across
     screens) is two steps. First a unit lands the rule's helper on one screen, with its
     pictures; when it changes how something reads, the user's yes to those pictures comes
     before the sweep. Then the sweep, split by file set into `∥` `implementer` units: a
     rule the spec states with examples is a stated edit (*Tiers*, UI routing, first row).
     Sweeping before the user has seen the first screen risks building it twice.
   - **Tier** each unit by shape (*Tiers*): `implementer` only when the result, the
     approach and a check that would catch a miss can all be stated; else `investigator`. A unit whose approach isn't known yet can be split
     into an `investigator` unit and an `implementer` unit after it.
   - **Needs a decision?** Mark it `[?]` with the question under *Needs you*.
3. **Order.** Where two rules conflict, the earlier one wins.
   1. **Dependencies:** what others build on goes first (a shared helper, a schema, a bug
      that masks others).
   2. **Unblockers:** investigations and questions early, so answers arrive while work runs.
      So is the first screen of any change to how something reads: its pictures go to the
      user while other units run, never in one batch at the end.
   3. **Severity:** security, then wrong numbers or lost data, then broken controls and
      accessibility, then copy, then cosmetics.
   4. **Adjacency:** same-area units back to back. A later brief can say what the earlier
      unit changed, and a regression shows while the area is fresh.
   5. **Shared checks last:** full e2e, visual baselines and doc sweeps run once, after the
      code they check stops moving, and that includes the user's answers to pictures: a
      "no" after the gate means a second gate. A slow check no answer can change starts
      early instead: a second-implementation cross-check or a long property run goes in
      the background as soon as the last unit it covers merges.

   **Mark what can run alongside.** Up to three units run at once (*Concurrency* (SKILL.md)), so the
   plan must say which may. Put `∥` at the start of a unit's title when it is safe beside
   others, and name them and why on an indented line under its `> ` line, e.g.
   `  ∥ 04, 07: disjoint files (`header.js` vs `billing/*`), neither runs e2e`. A unit is safe
   beside another only when **all** of these hold: no file either one edits is read or
   edited by the other; neither depends on the other's result; neither runs something that
   reads the whole tree (a suite that stages or copies it, a baseline re-shoot, a sweep);
   and they don't both touch shared state (a schema, a lockfile, a migration, a generated
   file, the same test fixture). When unsure, leave it unmarked: a wrong `∥` costs a merge
   conflict or a red suite, a missing one costs only time. Order so `∥` units sit near
   each other and at most one Opus-tier unit is due at any moment.
4. **Write `**Order:**`** in RUN STATE, one line. For example: "03 first: 05 and 09 read its
   helper; 07+11 merged (same file); baselines last".

Each unit line is `- [ ] NN tier · short title — source ref` in the order chosen, with the
user's words verbatim on an indented `> ` line below it.

## Tiers: route by judgement, not size

**The rule:** route on how much independent judgement and ambiguity a unit holds, never on
how big or long it is. A 15-file feature that follows an established pattern is an
`implementer` unit; a two-line bug with no known cause is an `investigator` unit. File
count, duration and importance are not reasons to escalate — only what they add to
ambiguity is.

The tiers are task shapes, not a ladder of intelligence. One per unit, written on its line:

| shape | agent | model · effort | use when |
|---|---|---|---|
| Run | `runner` | Haiku (newest) · high | almost no thinking: run named commands and report, simple lookups (exists, where, how many), an exactly stated edit; and high-volume work of those kinds. Never a decision |
| Explore | `explorer` | Sonnet · medium | gathering: locate, trace, inventory, summarise a subsystem, read logs, run named checks; or an edit the brief states exactly |
| Implement | `implementer` | Sonnet · medium | the result, the approach **and** a check that would catch a miss (a test, a grep, a count) can all be stated, so the job is execution: features on existing patterns, bugs with a known cause, tests, migrations with a stated rule, a plan already made |
| Investigate / judge | `investigator` | Opus · medium | the answer isn't known yet: unclear root cause, intent to infer, competing fixes to choose between, likely hidden effects (state, caching, persistence, lifecycle, auth, shared helpers), or the plan itself may be wrong. Also unit 00's spec check |
| Study / scope | `investigator`, unit line carries `effort:xhigh` | Opus · xhigh | something not built yet, or about to change drastically, with no spec behind it: feasibility, first research, scoping, writing the spec. A foundation laid wrong costs more than the effort. A small item, or one already specced, keeps its usual tier |
| Deep implement | `deep-implementer` | Opus · high | heavy building AND heavy judgement that can't be separated: architecture changed rather than followed, invariants held across systems, a hard bug plus a large fix — or a unit where a mistake reaches user data, security, or a critical feature. Uncommon |
| Strategy | `strategist` | Opus · xhigh, read-only | a run's opening plan when the list is not a spec, or unit 00's spec check says `plan`; otherwise rare: a major architectural call between credible approaches, a failure across subsystems, contradictory requirements, repeated failed attempts. It writes a plan; cheaper tiers execute it |

**Routing questions**, per unit at triage: Is the outcome clear? The approach? Is there a
pattern to follow? Is the cause known? Are hidden dependencies likely? Must the worker
choose between materially different approaches? Could a locally plausible fix be globally
wrong? Might the worker need to overturn the plan? All clear → `implementer` (or
`explorer`, if it is gathering or a stated edit; `runner`, if it needs almost no thinking:
named commands, simple lookups, a stated edit, especially at volume). A concrete "no" or "yes, likely" on the
judgement questions → `investigator`. UI or UX work → **UI routing** below. Both heavy
judgement and heavy execution, or real
risk to data, security or a critical feature → `deep-implementer`.

**Default bias.** Unsure between `implementer` and `investigator`? Start with
`investigator`. `implementer` needs all three stated: the result, the approach, and a check
that would catch a miss; and it never takes a probable risk to user data, security or a
critical feature. Never raise Sonnet's effort to make up for a missing one: Opus at medium
is the better buy. An `implementer` that stops with its check still red goes to a fresh
`investigator`, never back to Sonnet.

**UI routing.** Sonnet builds UI that works in one state and falls apart when something
changes, so a UI or UX unit starts at Opus medium unless nothing is left to judge.

| UI unit | agent | runs at |
|---|---|---|
| an exact stated edit: this copy, this token, this spacing value, this icon swap, and nothing about it can differ by state, width, theme or input; or a sweep's site-by-site edits once its helper and first screen have landed | `implementer` | Sonnet · medium |
| any judgement or state variation, contained: a reworked component, a layout, an interaction, a state that changes after load, any "make it look right" | `investigator` | Opus · medium |
| substantial: a new component or surface, several interacting states, or a change to shared UI (header, nav, tokens, charts) | `deep-implementer` | Opus · high |
| the hardest: a new interaction model, many interdependent states or widths, or a UI unit that already failed once at high | `deep-implementer`, unit line carries `effort:xhigh` | Opus · xhigh |

Unsure between two rows → the higher one. On a UI unit the `investigator` builds the
change itself; it never hands UI back to `implementer`. `effort:xhigh` in a unit's line
makes `ORCH dispatch` print `effort "xhigh"`, which goes on the Agent call; a review's
`effort:high` (*Review* (SKILL.md)) works the same way.

## When a new model comes out

Not a step of a run. The tables name a family, never a version, so a release touches:

1. **The ids**, in `~/.claude/settings.json`: `env.ANTHROPIC_DEFAULT_SONNET_MODEL`, and a
   copy of the old model's `modelSettings` entry, if you have one, under the new id
   (without it, a session runs at the new model's own default effort). `opus` and `haiku`
   follow the binary.
2. **Effort.** Levels don't carry over between models. Before moving a tier, run the same
   few past units at its level and one below, and compare passes, then cost.
3. **Rules written for an old model's fault** (UI routing is one) go only when that
   comparison shows the fault gone.
4. **Its prompting guide:** change a brief or an agent file only for a fault that would
   cost a run, and at the source rather than by a general "be bolder" line.

From the 5.6 guides (published behaviour, not measured in this skill): Sonnet can leave
details out of a final report (so `Assumed:`) and stop to ask (so no hop for a small
choice); Opus can take another agent's warning as a rule (so CONTEXT states facts).
