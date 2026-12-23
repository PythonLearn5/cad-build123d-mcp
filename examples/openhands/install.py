#!/usr/bin/env python3
"""Install the build123d agent-injection bundle into an OpenHands workspace.

Produces exactly the two things OpenHands (Agent Canvas, local backend) reads
automatically at the start of a new conversation:

    <target>/AGENTS.md                       -> always-on repository context
    <target>/.agents/skills/<name>/SKILL.md  -> progressive-disclosure skills

Skill bodies are copied from the build123d-mcp package (single source of truth)
and given OpenHands' optional `triggers:` frontmatter, so a skill also
auto-injects on a keyword match instead of relying on the model choosing it.
`triggers:` is an OpenHands extension; other AgentSkills clients ignore it.

Usage:
    python install.py --target D:/work/my-cad-project
    python install.py                # installs into the current directory
    python install.py --include-drawing --force
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# skill key -> (directory name, OpenHands trigger keywords)
SKILLS: dict[str, tuple[str, list[str]]] = {
    "modeling": (
        "b123d-modeling",
        ["建模", "模型", "三维", "零件", "装配", "图纸", "齿轮", "CAD",
         "build123d", "model this", "build this part", "STEP", "assembly"],
    ),
    "edit": (
        "b123d-edit",
        ["改模型", "修改", "调整尺寸", "加特征", "编辑",
         "modify", "change the part", "resize", "add a hole", "edit model"],
    ),
    "repair": (
        "b123d-repair",
        ["修复", "无效", "破面", "布尔失败", "自检失败",
         "invalid solid", "repair", "self-intersect", "boolean failed", "non-manifold"],
    ),
    "drawing": (
        "b123d-drawing",
        ["工程图", "出图", "标注", "三视图", "GD&T", "公差",
         "drawing", "dimension", "orthographic views", "title block"],
    ),
}

# The drawing skill and the tools it drives are deprecated upstream (#465);
# engineering drawings moved to draftwright. Off unless --include-drawing.
DEPRECATED = {"drawing"}

_FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.DOTALL)


def source_dir(skill: str) -> Path:
    """Locate src/build123d_mcp/skills/<dir>/SKILL.md, repo-first, then package."""
    name = SKILLS[skill][0]
    repo = HERE.parent.parent / "src" / "build123d_mcp" / "skills" / name / "SKILL.md"
    if repo.exists():
        return repo
    try:
        from importlib.resources import files

        packed = Path(str(files("build123d_mcp") / "skills" / name / "SKILL.md"))
        if packed.exists():
            return packed
    except Exception:
        pass
    raise SystemExit(f"cannot find SKILL.md for '{skill}' (looked in {repo})")


def claude_markers_to_plain(text: str) -> str:
    """Rewrite Claude-Code-only markers so OpenHands reads them as prose."""
    text = re.sub(r"\[SEND:\s*([^\]]+)\]", r"(show the rendered image at \1 to the user)", text)

    def _ask(match: re.Match) -> str:
        parts = [p.strip() for p in match.group(1).split("|")]
        extra = f" — options: {', '.join(parts[1:])}" if len(parts) > 1 else ""
        return f"(ask the user: {parts[0]}{extra})"

    return re.sub(r"\[ASK:\s*([^\]]+)\]", _ask, text)


def inject_triggers(raw: str, dir_name: str, triggers: list[str]) -> str:
    """Set `name:` to the directory name and write a one-line `triggers:` list."""
    match = _FRONTMATTER_RE.match(raw)
    if not match:
        raise SystemExit(f"{dir_name}: SKILL.md has no YAML frontmatter")
    lines = [ln for ln in match.group(1).splitlines() if not re.match(r"\s*(name|triggers):", ln)]
    lines.insert(0, f"name: {dir_name}")
    body = raw[match.end():]
    quoted = ", ".join(f'"{t}"' for t in triggers)
    return f"---\n" + "\n".join(lines) + f"\ntriggers: [{quoted}]\n---\n\n{body}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", default=".", help="workspace OpenHands will open (default: cwd)")
    ap.add_argument("--include-drawing", action="store_true", help="also install the deprecated drawing skill")
    ap.add_argument("--force", action="store_true", help="overwrite existing files")
    args = ap.parse_args()

    target = Path(args.target).resolve()
    skills_root = target / ".agents" / "skills"
    agents_md = target / "AGENTS.md"
    skills_root.mkdir(parents=True, exist_ok=True)

    if agents_md.exists() and not args.force:
        print(f"skip  {agents_md} (exists; use --force to overwrite)")
    else:
        shutil.copyfile(HERE / "AGENTS.md", agents_md)
        print(f"wrote {agents_md}")

    chosen = [k for k in SKILLS if k not in DEPRECATED or args.include_drawing]
    total = 0
    for skill in chosen:
        dir_name, triggers = SKILLS[skill]
        raw = source_dir(skill).read_text(encoding="utf-8")
        text = inject_triggers(claude_markers_to_plain(raw), dir_name, triggers)
        dest = skills_root / dir_name / "SKILL.md"
        if dest.exists() and not args.force:
            print(f"skip  {dest} (exists; use --force to overwrite)")
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8")
            words = len(re.findall(r"\S+", text))
            total += len(text)
            flag = "  >3000 words: consider splitting into references/" if words > 3000 else ""
            print(f"wrote {dest}  ({words} words, ~{len(text) // 4} tokens){flag}")
        if skill in DEPRECATED:
            print(f"      note: '{skill}' is deprecated upstream (#465) — drawings moved to draftwright")

    print(f"\nalways-on cost: AGENTS.md ~{len(agents_md.read_text(encoding='utf-8')) // 4} tokens "
          f"(every turn) | skills ~{total // 4} tokens total (only on trigger)")
    print(f"\nNext, in Agent Canvas open Customize > MCP Servers > Add custom server:\n"
          f"  STDIO   Name=build123d-mcp  Command=uv\n"
          f"          Command Arguments (one per line): tool / run / --python / 3.12 / build123d-mcp\n"
          f"  SHTTP   URL=http://127.0.0.1:8797/mcp  Authentication=None  Timeout>=120\n"
          f"          (needs scripts/start-http-background.ps1 running; keeps one CAD session across restarts)\n"
          f"\nThen create a NEW conversation: MCP servers and the skill catalog are read at start, "
          f"not applied to running ones.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
