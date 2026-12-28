# orchestrate

A [Claude Code](https://claude.com/claude-code) skill that works through a long task list
for you, including overnight.

Your main session stays a thin manager. It plans, writes briefs, checks the results and
keeps the log. Each task goes to a fresh subagent, on the cheapest model that can do it
well, up to three at a time and at most one on Opus.

**Why it's built this way.** The big cost in a long session is context, not effort: every
turn re-reads everything that came before. A fresh agent per task keeps that task's
context inside the agent, where it ends with the task.

**What you get**

- It puts an unordered list in order, and marks which tasks can safely run side by side.
- It survives usage-limit cutoffs, autocompaction and restarts. The plan is a file on disk.
- It checks each agent's work against git, not only the agent's report.
- It ends with a one-screen report, including what needs your decision.

For a short list, a plain session may cost less. This is for the long ones.

## Install

```
git clone https://github.com/newgendevlpr/claude-orchestrate.git
cd claude-orchestrate
./install.sh            # copies skills/orchestrate, agents/, hooks/ into ~/.claude
./install.sh --force    # overwrite files that already exist and differ
```

**The skill needs its agents.** Run `install.sh` rather than copying only the skill folder:
without the files in `agents/`, it can't send each task to the right model. If you already
have agents with the same names, the installer stops; back yours up before using `--force`,
which replaces them.

It never edits `settings.json`. Merge `hooks/settings-snippet.json` into
`~/.claude/settings.json` by hand:

- `hooks`: the model guard (blocks an Agent call with no `model`, Haiku outside `runner`,
  and Sonnet older than 5.5) and a SessionStart hook that tells a compacted or restarted
  orchestrator to run `orch.py tick` first.
  The guard is optional, and it applies to all your Claude Code sessions, not only this
  skill.
- `env.ANTHROPIC_DEFAULT_SONNET_MODEL`: the Agent tool accepts only the alias `sonnet`,
  whose meaning depends on the Claude Code version. This pins it to an exact id, Sonnet 5.6
  today; the guard accepts 5.5 or later. When a newer Sonnet comes out, change it here
  (`skills/orchestrate/triage.md`, *When a new model comes out*).
- `autoCompactWindow`: keep it at 250000 or more; a small window makes agents compact
  over and over.

Needs `python3` (stdlib only) and git 2.31 or later. `caffeinate` (keeps a Mac awake) is
macOS-only; skip that step elsewhere.

## Use

```
/orchestrate fix-list.txt
/orchestrate <paste a list>
/orchestrate resume
```

The skill only runs when asked for by name, or for an unattended run of a list.

## The tiers

Route each unit by the judgement it needs, not by its size. A unit goes to `implementer`
only when its result, its approach and a check that would catch a miss can all be stated;
otherwise it starts at `investigator`. Escalate on evidence: an agent that meets a real
complication reports it, and the harder tier resolves only that.

| agent | model · effort | for |
|---|---|---|
| `runner` | Haiku · high | almost no thinking: named commands, simple lookups, an exactly stated edit, at volume |
| `explorer` | Sonnet · medium | locate, trace, inventory, run named checks, an edit the brief states exactly |
| `implementer` | Sonnet · medium | a change whose result, approach and check can all be stated up front |
| `investigator` | Opus · medium | the default when one of those three is missing: unclear cause, competing fixes, hidden effects; also the spec check that opens a run |
| `deep-implementer` | Opus · high | uncommon: heavy building and heavy judgement that cannot be separated |
| `strategist` | Opus · xhigh, read-only | a run's opening plan when the list is not a spec; rare major decisions |

UI work has its own routing: Sonnet builds UI that works in one
state and breaks when something changes, so only an exactly stated edit goes to it. The
full routing questions are in `skills/orchestrate/triage.md`.

## A repo's own rules for a tier

A repo file of the same name replaces the user-level agent whole, frontmatter included. A
repo addition repeats the frontmatter, then says "Read `~/.claude/agents/implementer.md`
first and follow it. In this repo also: ...". Shared rules change in the user-level file.

## Checks

```
python3 skills/orchestrate/bin/test_orch.py
python3 skills/orchestrate/bin/check_skill.py     # SKILL.md must stay under 18,000 characters
```

## Licence

[MIT](LICENSE)
