#!/usr/bin/env python3
"""The orchestrate skill's instruments. Stdlib only: it reads the transcripts
Claude Code writes under ~/.claude/projects/, runs git, and keeps the run's
plan file, so the orchestrator never hand-edits or re-reads bookkeeping.

The run (each takes the plan file's path):
  tick PLAN                 every boundary and every heartbeat: each in-flight
                            agent, heartbeat age, restarts, what's next
  dispatch PLAN NN          BEFORE spawning: NN -> [~], In flight "dispatching",
                            HEAD and the tree recorded; prints the model to pass
  flight PLAN NN ID         after spawning: the agent id onto NN's entry
  settle PLAN NN S [SHA] NOTE...   S: x done · ! parked · ? needs the user · - requeue
  heartbeat PLAN JOBID      the heartbeat cron's id, and when it was armed
  event PLAN TEXT...        a timestamped line under Events
  report PLAN               the numbers for the end-of-run report
  stats PLAN [SESSION...]   where the time and tokens went, per unit: active minutes,
                            minutes after the last edit, minutes in checks, status-
                            check share; the usage-limit and offline windows
The session:
  mark PLAN | unmark        tie this session to the run; the compaction hook keys on it
  active                    the runs marked in this repo, and whether each session is live
  worktree SLUG             a run worktree off HEAD in .claude/worktrees/, deps linked
  deps                      link the main checkout's dependency dirs into this worktree
Instruments:
  agent ID...               working, finished, stopped, stalled, thrashing, or cut off by the cap
  hook                      the SessionStart hook (the event arrives on stdin)

"""
import glob, json, os, re, subprocess, sys, time
from collections import Counter
from datetime import datetime

ROOT = os.path.expanduser("~/.claude/projects")
SESSION = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
PID = os.environ.get("CLAUDE_PID", "")
SKILL_MD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "SKILL.md")
RESUME_MD = os.path.join(os.path.dirname(SKILL_MD), "resume.md")
STALL_MIN = 60  # a full e2e run can go ~40 minutes without a transcript write
THRASH = 3  # compactions in one agent: its context refills faster than it works
REARM_H = 12    # a recurring cron expires after 7 days; re-arming keeps >6 days in hand
DEP_DIRS = ("node_modules", ".venv", "venv")
# "You've hit your session limit · resets 11pm (<your timezone>)"
CAP = re.compile(r"hit your ([a-z ]+?) limit · resets ([0-9:apm]+)")
UNIT = re.compile(r"^- \[(.)\] (\d+[a-z]?) (\S+) · (.*)$", re.M)
FLIGHT = re.compile(r"(\d+[a-z]?) (\S+) (\S+) from ([0-9a-f]+) since (\d\d:\d\d)")


# ---- time, git, files ------------------------------------------------------

def when(s):
    return datetime.fromisoformat(s).timestamp()


def hm(t):
    return datetime.fromtimestamp(t).strftime("%H:%M")


def stamp(r):
    return datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")).timestamp()


def git(*args, cwd=None):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def main_root(cwd=None):
    # The MAIN checkout, from any worktree: markers, state and excludes live there.
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=cwd)
    if common:
        return os.path.dirname(common) if os.path.basename(common) == ".git" else common
    return cwd or os.getcwd()


def exclude(*entries):
    # Local-only ignores: the repo's .gitignore is never touched, and `git add -A`
    # can't take a run's files. A symlinked node_modules needs "/node_modules":
    # a "node_modules/" rule matches a directory, and a symlink is a file to git.
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir")
    if not common:
        return
    path = os.path.join(common, "info", "exclude")
    have = open(path).read() if os.path.exists(path) else ""
    missing = [e for e in entries if e not in have.split("\n")]
    if missing:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            f.write(("\n" if have and not have.endswith("\n") else "") + "\n".join(missing) + "\n")


def dirty(cwd=None):
    out = subprocess.run(["git", "status", "--porcelain"], cwd=cwd, capture_output=True, text=True).stdout
    return [l[3:] for l in out.splitlines() if l.strip()]


# ---- transcripts -----------------------------------------------------------

_calls = {}


def calls(path):
    # One API call is written as several records (one per content block) that
    # share a message id; keying on it counts each call once. The 429 a cap
    # writes carries a "<synthetic>" model and is not a call.
    if path not in _calls:
        seen = {}
        with open(path, errors="replace") as f:
            for line in f:
                if '"usage"' not in line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                msg = r.get("message") or {}
                u = msg.get("usage")
                if r.get("type") != "assistant" or not u or "synthetic" in (msg.get("model") or ""):
                    continue
                seen[msg.get("id") or r.get("uuid")] = (stamp(r), msg.get("model") or "", u)
        _calls[path] = sorted(seen.values(), key=lambda c: c[0])
    return _calls[path]


def context(u):
    return sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))


def is_cap(r):
    # The record's own flags, never its text: a transcript that merely quotes a
    # cap message (a grep through old transcripts) is not a cap.
    return r.get("type") == "assistant" and (r.get("error") == "rate_limit" or r.get("apiErrorStatus") == 429)


def last_assistant(path):
    last = None
    with open(path, errors="replace") as f:
        for line in f:
            if '"type":"assistant"' in line:
                last = line
    try:
        return json.loads(last) if last else {}
    except ValueError:
        return {}


def agent_file(aid):
    hits = glob.glob(f"{ROOT}/*/*/subagents/agent-{aid}.jsonl")
    return hits[0] if hits else None


def agent_state(path):
    last = last_assistant(path)
    msg = last.get("message") or {}
    idle = (time.time() - os.path.getmtime(path)) / 60
    if is_cap(last):
        cap = CAP.search(json.dumps(msg, ensure_ascii=False))
        return ("CUT OFF by the " + (f"{cap[1]} limit, resets {cap[2]}" if cap else "usage limit")
                + ": SendMessage it once the limit has reset")
    if last.get("isApiErrorMessage"):
        return (f"STOPPED by an API error ({last.get('apiErrorStatus') or last.get('error') or 'no status'}): "
                f"SendMessage it to continue")
    if msg.get("stop_reason") == "end_turn":
        return "finished"
    if idle > STALL_MIN:
        return (f"STALLED? no write for {idle:.0f} min. A long test run can do this; "
                f"if nothing is running, it died: brief a fresh agent")
    return f"working, last write {idle:.0f} min ago"


def compactions(path):
    with open(path, errors="replace") as f:
        return sum('"subtype":"compact_boundary"' in line for line in f)


def agent_line(path):
    aid = os.path.basename(path)[len("agent-"):-len(".jsonl")]
    meta = path[: -len(".jsonl")] + ".meta.json"
    desc = json.load(open(meta)).get("description", "") if os.path.exists(meta) else ""
    cs = calls(path)
    state = agent_state(path)
    ctx = context(cs[-1][2]) if cs else 0
    out = sum(u.get("output_tokens") or 0 for _, _, u in cs)
    n = compactions(path)
    hint = " · over 150k: brief a fresh agent for a follow-up" if state == "finished" and ctx > 150_000 else ""
    if n >= THRASH and state != "finished":
        hint += (f" · THRASHING: {n} compactions, its context refills faster than it works: SendMessage it "
                 f"to commit what is green and report what is left with file:line, then brief a fresh agent")
    return (f"{aid} \"{desc}\": {state} · {len(cs)} calls · {n} compactions · context {ctx / 1e3:.0f}k · "
            f"{out / 1e3:.0f}k output ({out / max(1, len(cs)):.0f}/call){hint}")


def find_unit_agent(nn, since, session):
    # An agent spawned for NN whose id never reached the plan (the cap landed
    # between the spawn and `flight`): found by its "Unit NN: …" description,
    # in the session that dispatched it, so another run's unit 05 can't answer.
    pat = re.compile(rf"Unit 0*{re.escape(nn.lstrip('0') or '0')}\b")
    hits = []
    for meta in glob.glob(f"{ROOT}/*/{session or '*'}/subagents/agent-*.meta.json"):
        if os.path.getmtime(meta) < since - 60:
            continue
        try:
            if pat.match(json.load(open(meta)).get("description", "")):
                hits.append(meta)
        except (OSError, ValueError):
            continue
    return max(hits, key=os.path.getmtime)[: -len(".meta.json")] + ".jsonl" if hits else None


def autocompact(model=""):
    # Per model first: /autocompact writes modelSettings.<model>.autoCompactWindow, and a
    # session or agent compacts at its own model's value. The top-level key is the fallback.
    try:
        s = json.load(open(os.path.expanduser("~/.claude/settings.json")))
    except (OSError, ValueError):
        return None
    per = {k: v.get("autoCompactWindow") for k, v in (s.get("modelSettings") or {}).items() if isinstance(v, dict)}
    keys = sorted((k for k, v in per.items() if isinstance(v, int) and model.startswith(k)), key=len, reverse=True)
    w = per[keys[0]] if keys else s.get("autoCompactWindow")
    return w if isinstance(w, int) else None


def session_line():
    # This session's own context, the one figure tick reports about itself.
    mine = glob.glob(f"{ROOT}/*/{SESSION}.jsonl") if SESSION else []
    if not (mine and calls(mine[0])):
        return []
    limit = autocompact(calls(mine[0])[-1][1])
    return [f"this session: context {context(calls(mine[0])[-1][2]) / 1e3:.0f}k" + (f" of {limit / 1e3:.0f}k" if limit else "")]


# ---- the plan file ---------------------------------------------------------

def load(plan):
    return open(plan).read()


def save(plan, text):
    tmp = plan + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, plan)


def norm(nn):
    return nn.zfill(2) if nn.isdigit() else nn


def unit(text, nn):
    m = re.search(rf"^- \[(.)\] {re.escape(nn)} (\S+) · (.*)$", text, re.M)
    if not m:
        sys.exit(f"no unit {nn} in the plan")
    return m


def set_field(text, label, value):
    line = f"**{label}:** {value}"
    if re.search(rf"^\*\*{label}:\*\*.*$", text, re.M):
        return re.sub(rf"^\*\*{label}:\*\*.*$", lambda _: line, text, count=1, flags=re.M)
    anchor = re.search(r"^\*\*Started:\*\*.*$", text, re.M) or re.search(r"^## RUN STATE.*$", text, re.M)
    i = anchor.end() if anchor else 0
    return text[:i] + "\n" + line + text[i:]


def flights(text):
    m = re.search(r"^\*\*In flight:\*\* (.*)$", text, re.M)
    keys = ("nn", "tier", "id", "sha", "since")
    return [dict(zip(keys, f.groups())) for f in FLIGHT.finditer(m.group(1))] if m else []


def put_flights(text, fl):
    value = "; ".join(f"{f['nn']} {f['tier']} {f['id']} from {f['sha']} since {f['since']}" for f in fl)
    return set_field(text, "In flight", value or "none")


def add_to_section(text, heading, line):
    i = text.find("\n" + heading)
    if i < 0:
        return text.rstrip("\n") + f"\n\n{heading}\n\n{line}\n"
    j = text.find("\n## ", i + 1)
    if j < 0:
        return text.rstrip("\n") + "\n" + line + "\n"
    return text[:j].rstrip("\n") + "\n" + line + "\n\n" + text[j + 1:]


def state_path(plan):
    return os.path.join(main_root(), ".claude", "runs", "state", os.path.splitext(os.path.basename(plan))[0] + ".json")


def state(plan):
    try:
        return json.load(open(state_path(plan)))
    except (OSError, ValueError):
        return {}


def save_state(plan, st):
    os.makedirs(os.path.dirname(state_path(plan)), exist_ok=True)
    with open(state_path(plan), "w") as f:
        json.dump(st, f)


MAX_AGENTS = 3


def frontmatter(path, key):
    m = re.search(rf"^{key}:\s*(\S+)", open(path).read(), re.M) if os.path.exists(path) else None
    return m.group(1) if m else None


def tier_model(tier):
    # From the tier's own frontmatter (the repo's override first), never recall.
    for d in (os.path.join(main_root(), ".claude", "agents"), os.path.expanduser("~/.claude/agents")):
        model = frontmatter(os.path.join(d, tier + ".md"), "model")
        if model:
            return model
    return "opus (no definition found for this tier: check its name)"


def tier_drift(tier):
    # A repo file of the same name replaces the user one whole, frontmatter and all,
    # so a repo copy left behind keeps the old model and effort.
    repo = os.path.join(main_root(), ".claude", "agents", tier + ".md")
    user = os.path.expanduser(f"~/.claude/agents/{tier}.md")
    if not (os.path.exists(repo) and os.path.exists(user)):
        return None
    diff = [f"{k} {frontmatter(repo, k)} here vs {frontmatter(user, k)} in ~/.claude/agents"
            for k in ("model", "effort") if frontmatter(repo, k) != frontmatter(user, k)]
    return f"  DRIFT: .claude/agents/{tier}.md has " + "; ".join(diff) + ". Fix whichever is stale before spawning." if diff else None


# ---- markers ---------------------------------------------------------------

def markers_dir(root=None):
    return os.path.join(root or main_root(), ".claude", "runs", "active")


def write_mark(plan):
    d = markers_dir()
    os.makedirs(d, exist_ok=True)
    for p in glob.glob(os.path.join(d, "*.json")):  # one orchestrator per plan
        try:
            if json.load(open(p)).get("plan") == plan:
                os.remove(p)
        except (OSError, ValueError):
            pass
    with open(os.path.join(d, SESSION + ".json"), "w") as f:
        json.dump({"session": SESSION, "plan": plan, "pid": PID, "since": datetime.now().isoformat(timespec="minutes")}, f)
    exclude("/.claude/runs/", "/.claude/worktrees/")


def ensure_mark(plan):
    mine = os.path.join(markers_dir(), SESSION + ".json")
    if os.path.exists(mine):
        run = json.load(open(mine))
        if run.get("plan") == plan and run.get("pid") == PID:
            return []
        warn = (["RESTARTED since the last mark: the heartbeat cron, caffeinate and every in-process agent "
                 "are gone. Re-arm the heartbeat and caffeinate; treat in-flight agents as in Resume."]
                if run.get("plan") == plan else [f"this session was marked for {run.get('plan')}; now for {plan}"])
    else:
        prior = []
        for p in glob.glob(os.path.join(markers_dir(), "*.json")):
            try:
                if json.load(open(p)).get("plan") == plan:
                    prior.append(os.path.basename(p)[:8])
            except (OSError, ValueError):
                pass
        warn = ([f"took the run over from session {prior[0]} (a fresh session, or /clear): "
                 "arm the heartbeat and caffeinate if CronList shows none"] if prior else [])
    if SESSION:
        write_mark(plan)
    return warn


# ---- commands --------------------------------------------------------------

def cmd_tick(a):
    plan = os.path.abspath(a[0])
    lines = ensure_mark(plan) + session_line()
    text, st, now = load(plan), state(plan), time.time()
    for f in flights(text):
        nn = f["nn"]
        if f["id"] == "dispatching":
            d = st.get("dispatched", {}).get(nn, {})
            p = find_unit_agent(nn, d.get("at", now), d.get("session"))
            lines.append(f"{nn} spawned but never recorded: run `flight PLAN {nn} {os.path.basename(p)[6:-6]}` · " + agent_line(p)
                         if p else f"{nn} dispatching, no agent found: spawn it, or `settle PLAN {nn} -` to requeue")
        else:
            p = agent_file(f["id"])
            lines.append(f"{nn} " + (agent_line(p) if p else f"{f['id']}: no transcript on this machine"))
        base = set(st.get("tree", {}).get(nn, []))
        new = [x for x in dirty() if x not in base]
        lines.append(f"   since dispatch: {git('rev-list', '--count', f['sha'] + '..HEAD') or '?'} commits, "
                     f"{len(new)} uncommitted paths" + (f" ({', '.join(new[:4])})" if new else ""))
    hb = re.search(r"^\*\*Heartbeat:\*\* (\S+) armed (\d{4}-\d\d-\d\d \d\d:\d\d)", text, re.M)
    if not hb:
        lines.append("heartbeat: none recorded. Arm it, then `heartbeat PLAN <jobId>`")
    else:
        age = (now - when(hb[2].replace(" ", "T"))) / 3600
        lines.append(f"heartbeat {hb[1]}: armed {age:.1f}h ago" +
                     (f", past {REARM_H}h: CronDelete it and arm a fresh one (a recurring cron expires after 7 days)"
                      if age > REARM_H else ""))
    units = UNIT.findall(text)
    n = Counter(s for s, *_ in units)
    nxt = next(((num, tier, rest.split(" — ")[0]) for s, num, tier, rest in units if s == " "), None)
    lines.append(f"units: {n['x']} done · {n['~']} in flight · {n[' ']} pending · {n['!']} parked · {n['?']} need the user"
                 + (f" · next {nxt[0]} {nxt[1]} \"{nxt[2]}\"" if nxt else ""))
    print("\n".join(lines))


def cmd_dispatch(a):
    plan, nn = os.path.abspath(a[0]), norm(a[1])
    text = load(plan)
    m = unit(text, nn)
    tier, now = m.group(2), time.time()
    # The cap: three agents at once, at most one of them on Opus.
    others = [f for f in flights(text) if f["nn"] != nn]
    if len(others) >= MAX_AGENTS:
        sys.exit(f"{len(others)} agents in flight ({', '.join(f['nn'] for f in others)}): the cap is "
                 f"{MAX_AGENTS}. Wait for one to settle; `tick` names any that died.")
    if tier_model(tier) == "opus" and any(tier_model(f["tier"]) == "opus" for f in others):
        busy = next(f for f in others if tier_model(f["tier"]) == "opus")
        sys.exit(f"{busy['nn']} {busy['tier']} already holds the one Opus slot: run a ∥ Sonnet unit "
                 "meanwhile, or wait. Never re-tier to get past this.")
    head = git("rev-parse", "--short", "HEAD") or "0000000"
    text = text.replace(m.group(0), f"- [~] {nn} {tier} · {m.group(3)}", 1)
    fl = [f for f in flights(text) if f["nn"] != nn] + [dict(nn=nn, tier=tier, id="dispatching", sha=head, since=hm(now))]
    save(plan, put_flights(text, fl))
    st = state(plan)
    st.setdefault("dispatched", {})[nn] = {"at": now, "session": SESSION}
    tree = st.setdefault("tree", {})[nn] = dirty()
    save_state(plan, st)
    # `effort:xhigh` (triage.md) and a review's `effort:high` are set on the call, not in an
    # agent file.
    on_call = re.search(r"\beffort:(x?high)\b", m.group(3))
    effort = f', effort "{on_call[1]}"' if on_call else ""
    print(f'{nn} {tier} from {head}. Spawn: subagent_type "{tier}", model "{tier_model(tier)}"{effort}, '
          f'description "Unit {nn}: <3-5 words>", run_in_background true. Then `flight PLAN {nn} <agentId>`.')
    drift = tier_drift(tier)
    if drift:
        print(drift)
    if tree:
        print(f"  {len(tree)} uncommitted path(s) already ({', '.join(tree[:4])}{', …' if len(tree) > 4 else ''}): "
              "a unit's leftovers or someone's own work. The brief must say: commit only your own paths.")


def cmd_flight(a):
    plan, nn, aid = os.path.abspath(a[0]), norm(a[1]), a[2]
    text = load(plan)
    fl = flights(text)
    hit = [f for f in fl if f["nn"] == nn]
    if not hit:
        sys.exit(f"{nn} is not in flight: run dispatch first")
    hit[0]["id"] = aid
    save(plan, put_flights(text, fl))
    st = state(plan)
    ids = st.setdefault("agents", {}).setdefault(nn, [])
    if aid not in ids:
        ids.append(aid)
    save_state(plan, st)
    print(f"{nn} in flight: {aid}")


def cmd_settle(a):
    plan, nn, s = os.path.abspath(a[0]), norm(a[1]), a[2]
    if s not in ("x", "!", "?", "-"):
        sys.exit("status is x (done), ! (parked), ? (needs the user) or - (requeue)")
    rest = list(a[3:])
    sha = rest.pop(0)[:7] if rest and re.fullmatch(r"[0-9a-f]{7,40}", rest[0]) else None
    note = " ".join(rest).strip()
    text = load(plan)
    m = unit(text, nn)
    tier, title = m.group(2), m.group(3).split(" — ")[0].strip()
    if s == "-":
        line = f"- [ ] {nn} {tier} · {title} — requeued" + (f": {note}" if note else "")
    else:
        line = f"- [{s}] {nn} {tier} · {title} — " + " · ".join([sha or "no commit"] + ([note] if note else []))
    text = put_flights(text.replace(m.group(0), line, 1), [f for f in flights(text) if f["nn"] != nn])
    if s == "?":
        text = add_to_section(text, "## Needs you", f"- {nn}: {note}")
    save(plan, text)
    print(line)


def cmd_heartbeat(a):
    plan = os.path.abspath(a[0])
    save(plan, set_field(load(plan), "Heartbeat", f"{a[1]} armed {datetime.now():%Y-%m-%d %H:%M}"))
    print(f"heartbeat {a[1]} recorded")


def cmd_event(a):
    plan = os.path.abspath(a[0])
    save(plan, add_to_section(load(plan), "## Events", f"- {datetime.now():%m-%d %H:%M} {' '.join(a[1:])}"))


def cmd_report(a):
    text = load(a[0])
    units = UNIT.findall(text)
    n = Counter(s for s, *_ in units)
    base = re.search(r"\*\*Base:\*\* `?([0-9a-f]{7,40})", text)
    result = f"**Result:** {n['x']} done · {n['!']} parked · {n['?']} need you · {n[' '] + n['~']} left"
    if base:
        result += (f" — {git('rev-list', '--count', base.group(1) + '..HEAD')} commits on "
                   f"{git('branch', '--show-current')} since {base.group(1)[:7]}")
    print(result)
    tiers = Counter(t for s, _, t, _ in units if s in "x!?~")
    print("**Agents:** " + " · ".join(f"{v} {k}" for k, v in tiers.most_common()))


# ---- stats: where a run's time and tokens went --------------------------------
# Asked "why so long", the orchestrator must not guess. The usual causes are usage-limit
# stalls, a machine asleep or offline, agents waiting on their own slow checks, and
# tokens spent on "is it done yet?" turns. These figures answer it.

WEIGHTS = {"input_tokens": 1, "cache_creation_input_tokens": 1.25, "cache_read_input_tokens": 0.1, "output_tokens": 5}
# Commands that count as a test or check when `stats` measures an agent's waiting. Extend
# this list with your project's own (a make target, a CI script).
CHECK_COMMANDS = ("playwright", "cypress", "pytest", "tox", "jest", "vitest", "mocha", "rspec",
                  "go test", "cargo test", "mvn test", "gradle test", "dotnet test", "make test",
                  r"(npm|pnpm|yarn)( run)? test", "node --test", "lockf")
CHECK = re.compile("|".join(CHECK_COMMANDS))
POLL = re.compile(r"(\.log|\.output)\b|^\s*(date|sleep|until|echo waiting)\b")
EDIT_SH = re.compile(r"sed -i|python3 - <<|perl -pi")
OFFLINE = re.compile(r"ENOTFOUND|ECONNRESET|ECONNREFUSED|ETIMEDOUT|Connection error|reach the API")
GAP = 300  # a pause longer than this, with no tool running, is not work


def weighted(u):
    return sum((u.get(k) or 0) * w for k, w in WEIGHTS.items())


def is_poll(b):
    if b["name"] in ("Monitor", "TaskStop"):
        return True
    c = (b.get("input") or {}).get("command", "") if b["name"] == "Bash" else ""
    return bool(c) and bool(POLL.search(c)) and not CHECK.search(c)


def is_edit(b):
    i = b.get("input") or {}
    if b["name"] in ("Edit", "Write"):
        p = i.get("file_path", "")
        return "/scratchpad/" not in p and not p.startswith(("/tmp/", "/private/tmp/"))
    return b["name"] == "Bash" and bool(EDIT_SH.search(i.get("command", "")))


def transcript_stats(path):
    """One pass over a transcript: the figures `stats` prints for it."""
    replies, recs = {}, []
    with open(path, errors="replace") as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("timestamp"):
                recs.append(r)
    recs.sort(key=stamp)  # a resumed agent's records are not always written in time order
    pend, active, check_s, last_t = {}, 0.0, 0.0, None
    edit_at, caps, offline, model = None, [], [], ""
    for r in recs:
        t = stamp(r)
        if last_t is not None:
            g = t - last_t
            active += g if g <= GAP or (pend and g <= 3600) else 0
        last_t = t
        typ = r.get("type")
        if typ == "assistant":
            msg = r.get("message") or {}
            if is_cap(r):
                caps.append(t)
                continue
            if r.get("isApiErrorMessage") and OFFLINE.search(json.dumps(msg.get("content") or "")):
                offline.append(t)
                continue
            if "synthetic" in (msg.get("model") or ""):
                continue
            model = msg.get("model") or model
            rep = replies.setdefault(msg.get("id") or r.get("uuid"), {"u": msg.get("usage") or {}, "tools": []})
            for b in msg.get("content") or []:
                if b.get("type") == "tool_use":
                    rep["tools"].append(b)
                    pend[b["id"]] = (t, b)
                    if is_edit(b):
                        edit_at = active
        elif typ == "user":
            c = (r.get("message") or {}).get("content")
            for b in c if isinstance(c, list) else []:
                if b.get("type") == "tool_result" and b.get("tool_use_id") in pend:
                    t0, tu = pend.pop(b["tool_use_id"])
                    cmd = (tu.get("input") or {}).get("command", "") if tu["name"] == "Bash" else ""
                    if cmd and CHECK.search(cmd) and t - t0 <= 3600:
                        check_s += t - t0
        elif typ == "system" and r.get("subtype") == "api_error" and OFFLINE.search(json.dumps(r.get("error") or r.get("content") or "")):
            offline.append(t)
    polled = [x for x in replies.values() if x["tools"] and all(is_poll(b) for b in x["tools"])]
    return {"model": model, "weighted": sum(weighted(x["u"]) for x in replies.values()),
            "poll": sum(weighted(x["u"]) for x in polled), "tools": sum(len(x["tools"]) for x in replies.values()),
            "polls": sum(len(x["tools"]) for x in polled), "active": active / 60,
            "after_edit": (active - edit_at) / 60 if edit_at is not None else None, "checks": check_s / 60,
            "caps": caps, "offline": offline, "compactions": compactions(path), "ok": [c[0] for c in calls(path)]}


def windows(caps, offline, ok, min_min=10):
    """Stalls: from the last good call before a failure to the first good call after it.
    A stall holding any usage-limit record is the limit's; the rest are offline or asleep."""
    out = []
    for t, kind in sorted([(t, "usage limit") for t in caps] + [(t, "offline or asleep") for t in offline]):
        before = [x for x in ok if x <= t]
        after = [x for x in ok if x > t]
        s, e = (before[-1] if before else t), (after[0] if after else t)
        if out and s <= out[-1][1]:
            out[-1] = [out[-1][0], max(out[-1][1], e), out[-1][2] | {kind}]
        else:
            out.append([s, e, {kind}])
    return [(s, e, "usage limit" if "usage limit" in k else "offline or asleep")
            for s, e, k in out if (e - s) / 60 >= min_min]


def cmd_stats(a):
    plan = os.path.abspath(a[0])
    st = state(plan)
    sessions = set(a[1:]) or {d.get("session") for d in st.get("dispatched", {}).values() if d.get("session")}
    if not sessions:
        sys.exit("no session recorded for this run: pass the orchestrator's session id after the plan")
    files, orch = set(), []
    for s in sessions:
        orch += glob.glob(f"{ROOT}/*/{s}.jsonl")
        files.update(glob.glob(f"{ROOT}/*/{s}/subagents/agent-*.jsonl"))
    for ids in st.get("agents", {}).values():
        files.update(p for p in map(agent_file, ids) if p)
    rows, ok, caps, offline = [], [], [], []
    for p in files:
        meta = p[: -len(".jsonl")] + ".meta.json"
        desc = json.load(open(meta)).get("description", "") if os.path.exists(meta) else os.path.basename(p)
        s = transcript_stats(p)
        rows.append((desc, s))
        ok += s["ok"]; caps += s["caps"]; offline += s["offline"]
    o = [transcript_stats(p) for p in orch]
    for s in o:
        ok += s["ok"]; caps += s["caps"]; offline += s["offline"]
    ok.sort()
    tag = lambda m: next((k for k in ("opus", "sonnet", "haiku") if k in m), m or "?")
    print(f"{'unit':34} {'model':6} {'active':>6} {'after':>5} {'checks':>6} {'status':>6} {'tokens':>6}  flags")
    by_model, agent_w, poll_w, wait_m = Counter(), 0.0, 0.0, 0.0
    for desc, s in sorted(rows, key=lambda r: -r[1]["weighted"]):
        flags, ae = [], s["after_edit"]
        if ae is not None and ae >= 10 and ae >= 0.4 * s["active"]:
            flags.append("waited on its checks")
            wait_m += ae
        if s["weighted"] and s["poll"] / s["weighted"] >= 0.25:
            flags.append(f"{s['polls']} of {s['tools']} calls were status checks")
        if s["compactions"]:
            flags.append(f"{s['compactions']} compactions")
        if s["caps"]:
            flags.append("cut off by the usage limit")
        share = 100 * s["poll"] / s["weighted"] if s["weighted"] else 0
        after = "-" if ae is None else f"{ae:.0f}m"
        print(f"{desc[:34]:34} {tag(s['model']):6} {s['active']:5.0f}m {after:>5} {s['checks']:5.0f}m "
              f"{share:5.0f}% {s['weighted'] / 1e6:5.1f}M  {'; '.join(flags)}")
        by_model[tag(s["model"])] += s["weighted"]; agent_w += s["weighted"]; poll_w += s["poll"]
    ow = sum(s["weighted"] for s in o)
    print(f"\nagents {agent_w / 1e6:.1f}M weighted ({', '.join(f'{k} {v / 1e6:.1f}M' for k, v in by_model.most_common())}); "
          f"orchestrator {ow / 1e6:.1f}M; status checks {100 * poll_w / max(agent_w, 1):.0f}% of agent tokens; "
          f"{wait_m:.0f} agent-minutes after the last edit in units flagged as waiting")
    stalls = windows(caps, offline, ok)
    for label in ("usage limit", "offline or asleep"):
        w = [(s, e) for s, e, k in stalls if k == label]
        if w:
            print(f"{label}: " + ", ".join(f"{datetime.fromtimestamp(s):%m-%d %H:%M} to {datetime.fromtimestamp(e):%H:%M} "
                                         f"({(e - s) / 60:.0f}m)" for s, e in w)
                  + f"; {sum(e - s for s, e in w) / 3600:.1f}h in all")
    if any(k == "usage limit" for *_, k in stalls):
        print("a usage-limit stall can also hold time offline or asleep: the limit's reset time, in its "
              "\"resets\" message, says how much was the limit's")
    print("active: minutes working, pauses over 5 min with nothing running left out · after: active minutes after "
          "the last edit · checks: minutes inside test and browser commands · status: share of tokens on "
          "turns that only checked a log or a background task · tokens: input + 1.25 cache writes + 0.1 cache "
          "reads + 5 output")


def cmd_mark(a):
    plan = os.path.abspath(a[0])
    if not SESSION:
        sys.exit("not inside Claude Code: no session to mark")
    write_mark(plan)
    print(f"marked {plan} for session {SESSION[:8]}; .claude/runs/ and .claude/worktrees/ are git-excluded")


def cmd_unmark(_):
    p = os.path.join(markers_dir(), SESSION + ".json")
    if os.path.exists(p):
        os.remove(p)
    print("unmarked")


def cmd_active(_):
    found = False
    for p in sorted(glob.glob(os.path.join(markers_dir(), "*.json"))):
        try:
            run = json.load(open(p))
        except (OSError, ValueError):
            continue
        found = True
        t = glob.glob(f"{ROOT}/*/{run.get('session')}.jsonl")
        idle = (time.time() - os.path.getmtime(t[0])) / 60 if t else None
        live = "no transcript" if idle is None else ("live" if idle < 45 else f"idle {idle / 60:.1f}h")
        me = " ← this session" if run.get("session") == SESSION else ""
        print(f"{run.get('session', '?')[:8]} · {run.get('plan')} · since {run.get('since')} · {live}{me}")
    if not found:
        print("no run is marked in this repo")


def link_deps(dest):
    src, linked = main_root(), []
    for d in DEP_DIRS:
        s, t = os.path.join(src, d), os.path.join(dest, d)
        if os.path.isdir(s) and not os.path.lexists(t):
            os.symlink(s, t)
            linked.append(d)
    exclude(*(f"/{d}" for d in DEP_DIRS))
    return linked


def cmd_worktree(a):
    slug = re.sub(r"[^A-Za-z0-9._-]", "-", a[0])
    path = os.path.join(main_root(), ".claude", "worktrees", f"run-{slug}")
    branch = f"run/{datetime.now():%Y-%m-%d}-{slug}"
    r = subprocess.run(["git", "worktree", "add", "-b", branch, path, "HEAD"], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr.strip())
    exclude("/.claude/runs/", "/.claude/worktrees/")
    linked = link_deps(path)
    print(f"worktree {path} on {branch}, from {git('rev-parse', '--short', 'HEAD')}"
          + (f"; linked {', '.join(linked)}" if linked else "") + ". Now EnterWorktree with this path.")


def cmd_deps(_):
    here = git("rev-parse", "--show-toplevel") or os.getcwd()
    linked = link_deps(here)
    print("linked " + (", ".join(linked) if linked else "nothing (none present, or already there)"))


def resumed_plan(root, transcript):
    # A resume that came back under a new session id: the marker names the old
    # one, but the conversation it carries still ran `orch.py mark <plan>`.
    if not transcript or not os.path.exists(transcript):
        return ""
    text = open(transcript, errors="replace").read()
    for p in glob.glob(os.path.join(markers_dir(root), "*.json")):
        plan = json.load(open(p)).get("plan", "")
        if plan and f"mark {plan}" in text:
            return plan
    return ""


def cmd_hook(_):
    ev = json.load(sys.stdin)
    root = main_root(ev.get("cwd"))
    src = ev.get("source")
    p = os.path.join(markers_dir(root), f"{ev.get('session_id')}.json")
    if os.path.exists(p):
        plan = json.load(open(p)).get("plan", "")
    elif src == "resume":
        plan = resumed_plan(root, ev.get("transcript_path"))
    else:
        plan = ""
    if not plan:
        return  # not an orchestrator session
    flight = "**In flight:** (plan file missing)"
    if os.path.exists(plan):
        save(plan, add_to_section(load(plan), "## Events",
                                  f"- {datetime.now():%m-%d %H:%M} {'compacted' if src == 'compact' else 'session restarted (' + str(src) + ')'}"))
        flight = next((l.strip() for l in open(plan) if l.startswith("**In flight:**")), "**In flight:** (no line)")
    orch = f"python3 {os.path.abspath(__file__)}"
    if src == "compact":
        note = (f"ORCHESTRATE RUN ACTIVE: this session orchestrates {plan}, and its context was just compacted. "
                f"The run's state is on disk, not in the summary. The orchestrate skill's SKILL.md comes back "
                f"whole after a compaction, because it is under the 20,000-character cut. Re-read {SKILL_MD} only "
                f"if it is missing, or ends in \"[... skill content truncated\". Then run `{orch} tick {plan}` "
                f"before anything else, and trust it over the summary. {flight}. The heartbeat cron survives "
                f"compaction.")
    else:
        note = (f"ORCHESTRATE RUN ACTIVE: this session orchestrates {plan}, and it was just restarted ({src}). "
                f"A restart loses the heartbeat cron, the caffeinate task and every in-process agent. Read "
                f"{SKILL_MD}, then {RESUME_MD}, and follow it now, starting with `{orch} tick {plan}`. {flight}.")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": note}}))


def main():
    cmd, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    fns = {"tick": cmd_tick, "dispatch": cmd_dispatch, "flight": cmd_flight, "settle": cmd_settle,
           "heartbeat": cmd_heartbeat, "event": cmd_event, "report": cmd_report, "stats": cmd_stats, "mark": cmd_mark,
           "unmark": cmd_unmark, "active": cmd_active, "worktree": cmd_worktree, "deps": cmd_deps,
           "agent": None, "hook": cmd_hook}
    if cmd == "agent":
        for aid in args:
            p = agent_file(aid)
            print(agent_line(p) if p else f"{aid}: no transcript on this machine")
        return
    if cmd not in fns:
        sys.exit(__doc__)
    if cmd == "hook":
        try:
            cmd_hook(args)
        except Exception:
            pass  # a broken hook must never stop a session
        return
    fns[cmd](args)


main()
