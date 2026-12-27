#!/usr/bin/env python3
"""PreToolUse guard for the Agent tool.

Every subagent names its model, Haiku runs only as the `runner` tier, and Sonnet
is never older than 5.5. Haiku goes through the alias "haiku" with no remap, so it
is whatever newest Haiku the running binary knows. Built-in agents do not follow a
policy on their own: claude-code-guide defaults to haiku, and Explore/Plan inherit
the parent's model and effort.

Sonnet: the Agent tool only takes the alias "sonnet", and what it resolves to depends
on whichever binary is running (some versions resolve it to Sonnet 5), so
ANTHROPIC_DEFAULT_SONNET_MODEL in settings.json's "env" names the exact id, and a Sonnet
call is blocked unless that setting is present and names 5.5 or later. MIN_SONNET is the
floor, not the version in use.

Exit 2 blocks the call and hands the reason back to Claude; anything
unexpected exits 0, so a broken guard never stops work.
"""
import json
import os
import re
import sys

MIN_SONNET = (5, 5)
HAIKU_TIER = "runner"  # the one tier allowed on Haiku
# "claude-sonnet-5-5", "claude-sonnet-4-5-20250929"; a date is not a minor version.
SONNET_VER = re.compile(r"sonnet-(\d+)(?:[-.](\d{1,2})(?!\d))?")


def block(reason):
    print(reason, file=sys.stderr)
    sys.exit(2)


def sonnet_remap():
    value = os.environ.get("ANTHROPIC_DEFAULT_SONNET_MODEL", "")
    if value:
        return value
    try:  # a hook's environment may not carry settings.json's env; read it direct
        with open(os.path.expanduser("~/.claude/settings.json")) as f:
            return (json.load(f).get("env") or {}).get("ANTHROPIC_DEFAULT_SONNET_MODEL", "")
    except (OSError, ValueError):
        return ""


def sonnet_ok(model_id):
    m = SONNET_VER.search(model_id.lower())
    return bool(m) and (int(m.group(1)), int(m.group(2) or 0)) >= MIN_SONNET


try:
    call = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
if call.get("tool_name") not in ("Agent", "Task"):
    sys.exit(0)
args = call.get("tool_input") or {}
if args.get("subagent_type") == "fork":  # a fork always runs on the parent's model
    sys.exit(0)
model = str(args.get("model") or "").lower()
if "haiku" in model and args.get("subagent_type") != HAIKU_TIER:
    block("Blocked: Haiku runs only as the `runner` tier. Pick the tier "
          "by task shape: runner for no-thought commands and volume, sonnet for "
          "explorer/implementer, opus for investigator and up.")
if not model:
    block("Blocked: pass `model` explicitly (`orch.py dispatch` prints it from the "
          "tier's frontmatter). Without it, claude-code-guide runs on Haiku and "
          "Explore/Plan inherit this session's model and effort.")
if "sonnet" in model:
    resolved = model if "claude-" in model else sonnet_remap()
    if not sonnet_ok(resolved):
        block(f"Blocked: Sonnet 5 or older is never used, and "
              f"'sonnet' resolves to {resolved or 'claude-sonnet-5 (no remap set)'}. "
              f"Set env ANTHROPIC_DEFAULT_SONNET_MODEL to the newest Sonnet id in "
              f"~/.claude/settings.json and restart the session; don't swap to opus "
              f"to get past this.")
