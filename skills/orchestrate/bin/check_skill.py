#!/usr/bin/env python3
"""Checks the orchestrate skill's five files. Standard library only.

  check_skill.py OLD_SKILL_MD   all three checks, against the SKILL.md as it was
  check_skill.py                size and references only

1. Lines (with OLD_SKILL_MD): every non-blank line of the old file appears across the
   five files at least as many times as before. A heading may change level, and a file
   tag after a closing `*` is ignored. Lines that appear more often are printed as NEW.
2. Size: SKILL.md is at most 18,000 characters (Claude Code cuts a skill at 20,000).
3. References: every `*Name*` resolves to a heading. Tagged `*Name* (file.md)`: in that
   file. Untagged: in its own file or in a template. Anything else italic must be in
   ITALIC_OK.
Exit 1 when a check fails.
"""
import os
import re
import sys
from collections import Counter

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = ["SKILL.md", "start.md", "triage.md", "resume.md", "ending.md"]
TEMPLATES = ["plan-template.md", "report-template.md"]
MAX_CHARS = 18000
ITALIC_OK = {"before"}  # emphasis, not a section name
TAG = re.compile(r"(?<=\*) \((?:SKILL|start|triage|resume|ending)\.md\)")
HEADING = re.compile(r"^#+ (.*)$")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def normalise(line):
    line = line.rstrip()
    line = HEADING.sub(r"# \1", line)
    return TAG.sub("", line)


def counts(text):
    return Counter(n for n in (normalise(l) for l in text.split("\n")) if n.strip())


def headings(text):
    out, fenced = [], False
    for line in text.split("\n"):
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced and HEADING.match(line):
            out.append(HEADING.match(line).group(1).strip())
    return out


def resolves(name, heads):
    return any(h == name or any(h.startswith(name + s) for s in (":", " (", " —")) for h in heads)


def italics(text):
    """(name, tag) for each *Name* in prose: fenced blocks, `code` and **bold** removed,
    each paragraph's lines joined."""
    text = re.sub(r"^```.*?^```", "", text, flags=re.M | re.S)
    found = []
    for para in re.split(r"\n\s*\n", text):
        para = " ".join(l.strip() for l in para.split("\n"))
        para = re.sub(r"`[^`]*`", "", para)
        para = re.sub(r"\*\*.+?\*\*", "", para)
        for m in re.finditer(r"\*([^*]+)\*(?: \(((?:SKILL|start|triage|resume|ending)\.md)\))?", para):
            found.append((m.group(1).strip(), m.group(2)))
    return found


def main():
    failed = False
    texts = {}
    for name in FILES + TEMPLATES:
        path = os.path.join(HERE, name)
        if os.path.exists(path):
            texts[name] = read(path)
        else:
            print(f"FAIL: {name} is missing")
            failed = True
    if failed:
        sys.exit(1)

    if len(sys.argv) > 1:
        old = counts(read(sys.argv[1]))
        new = Counter()
        for name in FILES:
            new += counts(texts[name])
        lost = [(l, n - new[l]) for l, n in old.items() if new[l] < n]
        for l, n in lost:
            print(f"FAIL: line lost ({n}x): {l}")
        failed |= bool(lost)
        print("NEW:")
        for l, n in new.items():
            for _ in range(n - old.get(l, 0)):
                print("  " + l)

    size = len(texts["SKILL.md"])
    print(f"SKILL.md: {size} characters (limit {MAX_CHARS})")
    if size > MAX_CHARS:
        print("FAIL: SKILL.md is over the limit")
        failed = True

    heads = {n: headings(t) for n, t in texts.items()}
    template_heads = sum((heads[t] for t in TEMPLATES), [])
    for name in FILES:
        for ref, tag in italics(texts[name]):
            if ref in ITALIC_OK:
                continue
            pool = heads[tag] if tag else heads[name] + template_heads
            if not resolves(ref, pool):
                where = f"in {tag}" if tag else f"in {name} or the templates"
                print(f"FAIL: {name}: *{ref}* does not resolve {where}")
                failed = True
    print("FAIL" if failed else "ok")
    sys.exit(1 if failed else 0)


main()
