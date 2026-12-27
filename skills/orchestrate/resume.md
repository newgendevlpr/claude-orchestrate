# Orchestrate: resume

## Resume: a restart, or a fresh session

The hook says the session restarted, or the input is `resume` or a plan path. A fresh
session is also cheaper than reviving a long one after an hour's gap: the cache is cold
anyway.

1. `ORCH active` lists the runs marked in this repo. If RUN STATE names a worktree,
   `EnterWorktree` with that path.
2. `ORCH tick <plan>` takes the run over for this session and reads each In-flight agent
   from its transcript. An agent from a dead session can't be messaged:
   - it finished → verify and settle;
   - it was cut off and left uncommitted paths → brief a fresh agent of the same tier: "a
     cut-off agent left uncommitted work for this unit in the tree; review it, keep what's
     right, finish". Then `flight` it;
   - it left nothing → `ORCH settle <plan> NN -` requeues it.
3. Re-arm the heartbeat and caffeinate, record them, and continue the loop.
