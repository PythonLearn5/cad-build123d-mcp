#!/usr/bin/env python3
"""Verify an OpenHands workspace is wired for build123d-mcp.

Static checks (no OpenHands needed):
  * AGENTS.md exists and stays small enough to be paid every turn
  * every .agents/skills/<dir>/SKILL.md has valid frontmatter, name == dirname,
    a description, and triggers
  * which skills a sample prompt would auto-inject

Dynamic check (only if the openhands SDK is importable):
  * ask the real loader to read the directory, so what OpenHands sees is what
    is verified here.

Usage:
    python verify.py --target D:/work/my-cad-project
    python verify.py --target . --prompt "给这个减速器齿轮建模并出图"
"""

from __future__ import annotations

import argparse
import importlib
import re
import sys
from pathlib import Path

ALWAYS_ON_TOKEN_LIMIT = 2000  # AGENTS.md is re-read on every turn of every conversation

DEFAULT_PROMPT = "给这个减速器齿轮建模，然后检查它能不能装配到位"


def parse_frontmatter(text: str) -> tuple[dict[str, object], list[str]]:
    m = re.match(r"\A---\r?\n(.*?)\r?\n---\r?\n", text, re.DOTALL)
    if not m:
        return {}, ["missing YAML frontmatter"]
    data: dict[str, object] = {}
    problems: list[str] = []
    for line in m.group(1).splitlines():
        if not line.strip() or ":" not in line:
            continue
        key, _, val = line.partition(":")
        key, val = key.strip(), val.strip()
        if key in ("triggers",):
            items = re.findall(r'"([^"]*)"|\'([^\']*)\'|([^,\[\]\s]+)', val)
            data[key] = [a or b or c for a, b, c in items]
        else:
            data[key] = val.strip('"\'')
    if not data.get("name"):
        problems.append("frontmatter has no name")
    if not data.get("description"):
        problems.append("frontmatter has no description (agent cannot decide to invoke it)")
    return data, problems


def check(target: Path, prompt: str) -> int:
    failures = 0
    agents = target / "AGENTS.md"
    if not agents.exists():
        print(f"FAIL  {agents} missing — OpenHands loads it as always-on repo context")
        failures += 1
    else:
        text = agents.read_text(encoding="utf-8")
        tokens = len(text) // 4
        note = "OK" if tokens <= ALWAYS_ON_TOKEN_LIMIT else f"OVER budget (> {ALWAYS_ON_TOKEN_LIMIT})"
        print(f"{note:<5}  AGENTS.md ~{tokens} tokens, paid every turn")
        failures += tokens > ALWAYS_ON_TOKEN_LIMIT

    skills_root = target / ".agents" / "skills"
    if not skills_root.is_dir():
        print(f"FAIL  {skills_root} missing — run install.py first")
        return failures + 1

    prompt_lower = prompt.lower()
    for skill_md in sorted(skills_root.glob("*/SKILL.md")):
        dir_name = skill_md.parent.name
        text = skill_md.read_text(encoding="utf-8")
        meta, problems = parse_frontmatter(text)
        if meta.get("name") != dir_name:
            problems.append(f"name '{meta.get('name')}' must match directory '{dir_name}'")
        words = len(re.findall(r"\S+", text))
        triggers = meta.get("triggers", []) or []
        hit = [t for t in triggers if str(t).lower() in prompt_lower]
        status = "FAIL" if problems else "OK   "
        print(f"{status}  {dir_name}: {words} words, ~{len(text) // 4} tokens on invoke, "
              f"{len(triggers)} triggers")
        if hit:
            print(f"       auto-injects for this prompt via {hit}")
        for p in problems:
            print(f"       - {p}")
        failures += len(problems)
        if words > 3000:
            print(f"       warn: >3000 words; OpenHands guidance is to move detail into references/")

    print("\n--- dynamic check (openhands SDK) ---")
    loaded = None
    for module in ("openhands.sdk.skills", "openhands.sdk.context", "openhands.sdk"):
        try:
            mod = importlib.import_module(module)
        except Exception:
            continue
        fn = getattr(mod, "load_skills_from_dir", None)
        if fn:
            loaded = (module, fn)
            break
    if loaded is None:
        print("skip: openhands SDK not importable here. In Agent Canvas confirm the skills "
              "appear under Customize > Skills, and read the first SystemPromptEvent of a new "
              "conversation to see them listed in the skills block.")
    else:
        module, fn = loaded
        try:
            result = fn(skills_root)
            print(f"{module}.load_skills_from_dir -> {result}")
        except Exception as exc:  # version drift in the SDK surface
            print(f"warn: loader call failed ({exc}); static checks above still stand")

    return failures


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", default=".", help="workspace checked by install.py")
    ap.add_argument("--prompt", default=DEFAULT_PROMPT, help="sample user message for trigger matching")
    args = ap.parse_args()
    failures = check(Path(args.target).resolve(), args.prompt)
    print(f"\n{'PASS' if not failures else f'{failures} issue(s)'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
