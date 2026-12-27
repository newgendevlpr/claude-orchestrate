# Orchestrate: ending

## Ending

Begin when no unit is `[ ]` or `[~]`.

1. **Final gate.** One `explorer`, told "report only", runs the repo's full checks on the final HEAD: CLAUDE.md's
   test commands, plus whatever the run deferred (e2e, visual). Skip it if the last unit
   ran all of them on this HEAD. Failures become new units, and the gate runs once more. A
   second failure is reported, not chased. While pictures still wait on the user's yes, the
   gate waits too (*Triage* (triage.md), step 3, rule 5): a "no" would make it run twice.
2. **Report.** Get the numbers from `ORCH report <plan>` and `ORCH stats <plan>`. Write `## Report — <date>` at the top
   of the plan, from `report-template.md`. With reviewers (*Review* (SKILL.md)), it carries their share of the run.
3. **Notify.** Send a `PushNotification` (load it with ToolSearch if deferred), ≤200 chars:
   "<run>: N done, N need you. Report in <plan file name>". Send one too whenever everything
   left waits on the user.
4. **Tidy up.** CronDelete the heartbeat, TaskStop caffeinate, then `ORCH unmark`. Leave any
   worktree: its branch is the deliverable.
5. **Final message:** the report's first block and the plan's path. Nothing else.
