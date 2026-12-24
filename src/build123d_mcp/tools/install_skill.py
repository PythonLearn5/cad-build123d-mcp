"""install_skill — write b123d workflow skills into a project's agent config.

Four skills are available:
  drawing   → b123d-drawing  (multi-view engineering drawings from geometry; deprecated)
  modeling  → b123d-modeling (build 3D parts/assemblies via the MCP session)
  edit      → b123d-edit     (modify existing build123d code and verify deltas)
  repair    → b123d-repair   (repair a solid that fails the validity gate)

Three Agent Skills spec-compliant targets:
  claude     → .claude/skills/<skill-dir>/SKILL.md  (Claude Code; default)
  dot-agents → .agents/skills/<skill-dir>/SKILL.md
               (Codex CLI, Antigravity, OpenCode, Cursor, GitHub Copilot, Cline)
  openhands  → .agents/skills/<skill-dir>/SKILL.md *with `triggers:`*
               (OpenHands / Agent Canvas — the body is injected on a keyword hit
               instead of waiting for the model to choose the skill)

Two workspace-level helpers back the CLI rather than the MCP tool surface:
  install_agents_md()  → AGENTS.md, the always-on context OpenHands folds into <MEMORY>
  install_openhands()  → AGENTS.md + every non-deprecated skill, in one call
They are deliberately not registered as MCP tools: a workspace-root AGENTS.md is
user-owned content, and replacing it silently is the easiest way to erase the
project's own instructions.

Package layout — every artifact this module writes ships as package data under
``build123d_mcp/skills/``, so a wheel install needs no repo checkout:
  skills/b123d-<name>/SKILL.md   the four workflow skills, verbatim source
  skills/AGENTS.md               the always-on workspace context template
"""

from __future__ import annotations

import re
from importlib.resources import files
from pathlib import Path

TARGETS = ("claude", "dot-agents", "openhands")

_RETIRED_TARGETS = ("agents-md", "cursor", "windsurf")

_LEGACY_CLEANUP_HINT = (
    "If AGENTS.md or .windsurfrules contains "
    "<!-- b123d-...:start --> ... <!-- b123d-...:end --> "
    "sections from an earlier install, remove them."
)

_FRONTMATTER_RE = re.compile(r"\A---\r?\n.*?\r?\n---(?:\r?\n)+", re.DOTALL)

# Frontmatter block only, keeping the body byte-for-byte.
_FM_BLOCK_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*\r?\n", re.DOTALL)

_TARGET_ROOTS: dict[str, tuple[str, ...]] = {
    "claude": (".claude", "skills"),
    "dot-agents": (".agents", "skills"),
    "openhands": (".agents", "skills"),
}

_TARGET_LABELS: dict[str, str] = {
    "claude": "Claude Code",
    "dot-agents": ".agents/skills",
    "openhands": "OpenHands",
}

SKILLS = {
    "drawing": {"dir": "b123d-drawing"},
    "modeling": {"dir": "b123d-modeling"},
    "edit": {"dir": "b123d-edit"},
    "repair": {"dir": "b123d-repair"},
}

# The drawing skill and the tools it drives are deprecated upstream (#465);
# engineering drawings moved to draftwright. Skipped by install_openhands().
DEPRECATED = ("drawing",)

# --- OpenHands-only configuration -------------------------------------------
#
# `triggers:` is NOT part of the Agent Skills spec (that is name + description,
# plus optional metadata); every other client ignores it. OpenHands' SDK reads it
# as a list of keywords matched, case-insensitively and by *substring*, against
# each user message — on a hit the whole skill body is appended to that message.
# The skill also stays listed in <available_skills>, so auto-injection and
# model-invocation both work.
#
# Two consequences of substring matching, when editing these lists:
#   * a bare word fires inside unrelated prose ("STEP" matches "next step",
#     "drawing" matches "withdrawing", "CAD" matches "decade"). Prefer
#     multi-word phrases for short English tokens;
#   * a skill that declares `paths:` instead is treated as a rule and `paths:`
#     wins over `triggers:` — none of these skills use `paths:`, so triggers apply.
OPENHANDS_TRIGGERS: dict[str, tuple[str, ...]] = {
    "modeling": (
        "建模",
        "三维",
        "零件",
        "装配",
        "齿轮",
        "build123d",
        "CAD",
        "model this",
        "build this part",
        "STEP file",
        "assembly",
    ),
    "edit": (
        "改模型",
        "修改",
        "调整尺寸",
        "加特征",
        "modify",
        "change the part",
        "resize",
        "add a hole",
        "edit model",
    ),
    "repair": (
        "修复",
        "无效",
        "破面",
        "布尔失败",
        "自检失败",
        "invalid solid",
        "repair",
        "self-intersect",
        "boolean failed",
        "non-manifold",
    ),
    "drawing": (
        "工程图",
        "出图",
        "标注",
        "三视图",
        "GD&T",
        "公差",
        "drawing",
        "dimension",
        "orthographic views",
        "title block",
    ),
}

AGENTS_MD_NAME = "AGENTS.md"

# Written as the first line of the shipped AGENTS.md. It is what lets a
# re-install recognise its own file and refuse to clobber somebody else's.
AGENTS_MD_MARKER = "managed-by: build123d-mcp"

# OpenHands folds AGENTS.md into <MEMORY> on every turn of every conversation, so
# its size is a recurring cost, unlike a skill body which is paid only on trigger.
ALWAYS_ON_TOKEN_LIMIT = 2000

# Both asset kinds live under one package directory: skills/<dir>/SKILL.md and
# skills/AGENTS.md. The destination is unrelated — AGENTS.md is still written to
# the *workspace root*, only its source template is a sibling of the skills.
_PACKAGE_ASSETS = "skills"
_AGENTS_MD_RELPATH = f"{_PACKAGE_ASSETS}/{AGENTS_MD_NAME}"

_OPENHANDS_NEXT_STEPS = """\
Next, in Agent Canvas open Customize > MCP Servers > Add custom server:
  STDIO   Name=build123d-mcp  Command=uv
          Command Arguments (one per line): tool / run / --python / 3.12 / build123d-mcp
  SHTTP   URL=http://127.0.0.1:8797/mcp  Authentication=None  Timeout>=120
          (needs scripts/start-http-background.ps1 running; keeps one CAD
          session across restarts)
Then create a NEW conversation: MCP servers, AGENTS.md and the skill catalog are
read when a conversation starts, not applied to a running one."""


def _load_raw(skill: str = "modeling") -> str:
    return (files("build123d_mcp") / _PACKAGE_ASSETS / SKILLS[skill]["dir"] / "SKILL.md").read_text(
        encoding="utf-8"
    )


def _load_agents_md() -> str:
    return (files("build123d_mcp") / _AGENTS_MD_RELPATH).read_text(encoding="utf-8")


def _strip_frontmatter(text: str) -> str:
    """Remove leading YAML frontmatter (`--- ... ---`) if present."""
    return _FRONTMATTER_RE.sub("", text, count=1)


def _strip_claude_markers(text: str) -> str:
    """Remove Claude Code-specific inline markers that other agents don't understand."""
    # [SEND: /tmp/foo.png]  →  show the rendered image at /tmp/foo.png to the user
    text = re.sub(
        r"\[SEND:\s*([^\]]+)\]",
        r"(show the rendered image at \1 to the user)",
        text,
    )

    # [ASK: question | opt1 | opt2]  →  ask the user: question (opt1 / opt2)
    def _ask_replace(m: re.Match) -> str:
        parts = [p.strip() for p in m.group(1).split("|")]
        return (
            f"(ask the user: {parts[0]}"
            + (f" — options: {', '.join(parts[1:])}" if len(parts) > 1 else "")
            + ")"
        )

    text = re.sub(r"\[ASK:\s*([^\]]+)\]", _ask_replace, text)
    return text


def _inject_triggers(text: str, dir_name: str, triggers: tuple[str, ...]) -> str:
    """Set `name:` to the directory name and append a one-line `triggers:` list.

    OpenHands warns (and some loaders refuse) when `name:` disagrees with the
    parent directory, so it is normalised here rather than trusted from source.
    Any pre-existing `triggers:` is replaced, keeping this function idempotent.
    """
    match = _FM_BLOCK_RE.match(text)
    if not match:
        raise ValueError(f"{dir_name}: SKILL.md has no YAML frontmatter")
    kept = [
        ln
        for ln in match.group(1).splitlines()
        if ln.strip() and not re.match(r"\s*(name|triggers):", ln)
    ]
    quoted = ", ".join(f'"{t}"' for t in triggers)
    frontmatter = "\n".join([f"name: {dir_name}", *kept, f"triggers: [{quoted}]"])
    return f"---\n{frontmatter}\n---\n{text[match.end() :]}"


def _render(skill: str, target: str) -> str:
    """Turn a packaged SKILL.md into what *target* expects."""
    raw = _load_raw(skill)
    if target == "claude":
        return raw
    text = _strip_claude_markers(raw)
    if target == "openhands":
        return _inject_triggers(text, SKILLS[skill]["dir"], OPENHANDS_TRIGGERS[skill])
    return text


def _report_size(text: str) -> str:
    words = len(re.findall(r"\S+", text))
    note = " — over 3000 words, consider splitting into references/" if words > 3000 else ""
    return f"({words} words, ~{len(text) // 4} tokens{note})"


def _dest_file(target: str, base: Path, skill: str) -> Path:
    root = _TARGET_ROOTS[target]
    return base.joinpath(*root, SKILLS[skill]["dir"], "SKILL.md")


def _dest_exists(target: str, cwd: Path | None = None, skill: str = "modeling") -> bool:
    """Return True if *skill* is already installed for *target*."""
    if target not in _TARGET_ROOTS or skill not in SKILLS:
        return False
    return _dest_file(target, cwd or Path.cwd(), skill).exists()


# Prepended to the drawing skill's status line. Phase 1 of #465 announces the
# move without withdrawing anything — a workflow that works today keeps working,
# and Phase 2 (when the tools leave the default surface) is where installing it
# stops making sense.
DRAWING_DEPRECATED = (
    "NOTE — the drawing skill and the tools it drives are DEPRECATED (#465). "
    "Engineering-drawing generation has moved to draftwright "
    "(https://github.com/pzfreo/draftwright), which owns it and publishes its own skill; "
    "it is importable inside execute(), so a drawing is built from live session geometry "
    "without exporting first. These tools are off by default from 0.4.0 and removed in "
    "0.5.0.\n"
)


def install_skill(
    target: str = "claude",
    force: bool = False,
    cwd: Path | None = None,
    skill: str = "modeling",
) -> str:
    """Install a b123d skill into the current project for *target*.

    Returns a human-readable status string. The default is target="claude"
    and skill="modeling"; "drawing" still installs but its status line carries
    the deprecation notice (#465). target="openhands" additionally injects the
    OpenHands-only `triggers:` keyword list (OPENHANDS_TRIGGERS).
    """
    if target in _RETIRED_TARGETS:
        return (
            f"Target '{target}' has been retired in favor of 'dot-agents' (.agents/skills/). "
            f"Supported targets: {', '.join(TARGETS)}. {_LEGACY_CLEANUP_HINT}"
        )
    if target not in TARGETS:
        return f"Unknown target '{target}'. Supported targets: {', '.join(TARGETS)}"
    if skill not in SKILLS:
        return f"Unknown skill '{skill}'. Supported skills: {', '.join(SKILLS)}"
    status = _install_skill(target, force, cwd, skill)
    if skill == "drawing":
        return DRAWING_DEPRECATED + status
    return status


def _install_skill(target: str, force: bool, cwd: Path | None, skill: str) -> str:
    base = cwd or Path.cwd()
    skill_dir = SKILLS[skill]["dir"]
    content = _render(skill, target)

    dest_file = _dest_file(target, base, skill)
    if dest_file.exists() and not force:
        return f"Already installed at {dest_file} — use force=True to overwrite."
    dest_file.parent.mkdir(parents=True, exist_ok=True)
    dest_file.write_text(content, encoding="utf-8")
    msg = f"Installed {skill_dir} skill for {_TARGET_LABELS[target]} → {dest_file}"
    if target == "openhands":
        msg += f"  [{len(OPENHANDS_TRIGGERS[skill])} triggers]"
    if target in ("dot-agents", "openhands"):
        msg += f"\n{_LEGACY_CLEANUP_HINT}"
    return msg


def install_agents_md(cwd: Path | None = None, force: bool = False) -> str:
    """Write the always-on workspace context (AGENTS.md) for OpenHands.

    OpenHands has no always-injected slot a client can address from outside, so
    the workspace-root AGENTS.md is the only reliable always-on channel — the SDK
    folds it verbatim into a `<MEMORY>` block. It is read when a conversation
    *starts*, so an already-open conversation needs a new one.

    A file this function does not own is never replaced without force=True: a
    target workspace may already carry its own AGENTS.md, and overwriting it is a
    destructive surprise rather than an install step.
    """
    dest = (cwd or Path.cwd()) / AGENTS_MD_NAME
    content = _load_agents_md()

    if dest.exists() and not force:
        if AGENTS_MD_MARKER in dest.read_text(encoding="utf-8", errors="replace"):
            return f"Already installed at {dest} — use force=True to overwrite."
        return (
            f"Refused to overwrite {dest} — it is not a build123d-mcp AGENTS.md, and "
            f"OpenHands reads this file verbatim, so replacing it would delete the "
            f"workspace's own instructions. Append the CAD rules to it by hand, or "
            f"pass force=True to replace it. Nothing was written."
        )

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding="utf-8")
    return (
        f"Installed {AGENTS_MD_NAME} for OpenHands → {dest} "
        f"{_report_size(content)} (charged on every turn)"
    )


def install_openhands(
    cwd: Path | None = None,
    force: bool = False,
    include_drawing: bool = False,
) -> str:
    """Provision a whole OpenHands workspace: AGENTS.md + triggered skills.

    Installs every non-deprecated skill with `triggers:` injected, plus the
    always-on AGENTS.md. Pass include_drawing=True for the deprecated drawing
    skill too (#465). Returns one status line per artifact and the MCP-server
    setup the bundle still needs.
    """
    base = cwd or Path.cwd()
    chosen = [
        *(k for k in SKILLS if k not in DEPRECATED),
        *(["drawing"] if include_drawing else []),
    ]

    lines = [install_agents_md(base, force=force)]
    total = 0
    for skill in chosen:
        lines.append(_install_skill("openhands", force, base, skill))
        total += len(_render(skill, "openhands"))
        if skill in DEPRECATED:
            lines.append(f"      note: '{skill}' is deprecated upstream (#465)")

    lines.append("")
    agents_md = _load_agents_md()
    always_on = len(agents_md) // 4
    over = "" if always_on <= ALWAYS_ON_TOKEN_LIMIT else f" OVER BUDGET (> {ALWAYS_ON_TOKEN_LIMIT})"
    lines.append(
        f"always-on cost: {AGENTS_MD_NAME} ~{always_on} tokens every turn{over} "
        f"| skills ~{total // 4} tokens total (only on trigger)"
    )
    lines.append("")
    lines.append(_OPENHANDS_NEXT_STEPS)
    return "\n".join(lines)
