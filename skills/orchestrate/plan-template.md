# <Run title>

## RUN STATE — read first on resume

**Goal:** <one line>
**Branch:** <branch> · **Base:** <sha> · **Worktree:** <absolute path, or none> · **Push:** never
**Started:** YYYY-MM-DD HH:MM · **Source:** <where the list came from>
**Heartbeat:** none
**In flight:** none
**Order:** <one line: why the first units lead, what merged, what runs last>
**Run rules:** <the user's rules for this run, verbatim, or "none">
**Decisions:** <the user's calls as they arrive, dated and verbatim>

<!-- orch.py writes Heartbeat ("<jobId> armed YYYY-MM-DD HH:MM") and In flight
     ("NN tier <agentId|dispatching> from <sha> since HH:MM", ";"-separated). Don't hand-edit them. -->

## Units

<!-- [ ] pending · [~] in flight · [x] done · [!] parked · [?] needs the user · ∥ can run beside another
     orch.py settle writes: - [x] NN tier · title — sha · ≤25 words on what changed
     Keep "NN tier · title — ref": orch.py parses it. The user's words go on the "> " line. -->
- [ ] 01 implementer · <short title> — <source ref>
  > "<the item, verbatim>"

## Needs you

<!-- - NN: the question in one line · the options · what the run did meanwhile -->

## Noticed (out of scope)

## Events

<!-- orch.py appends: start · cap · resumed NN · compacted · session restarted · caffeinate <id> -->
