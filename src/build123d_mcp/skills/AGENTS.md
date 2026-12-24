<!-- managed-by: build123d-mcp install_skill.install_agents_md — delete this line to take ownership of the file -->

# Repository Instructions — CAD modeling via build123d-mcp

This workspace produces 3D CAD geometry and engineering drawings through the
**build123d-mcp** MCP server. It is a stateful modeling session, not a code
generator.

## Hard rules

1. **Geometry only through MCP tools.** Never model by writing a standalone
   Python script and running it in the shell; never re-implement build123d with
   trimesh / numpy / cadquery. Use `execute` / `execute_file`.
2. **Start a model with `reset()`**, then every `execute` payload begins with
   `from build123d import *`, and the final shape is bound to `result`.
3. **Author for editability.** Declare named parameters with units in a block at
   the top of the program and build from them. No inline magic constants; derive
   positions from parameters, never hand-computed coordinates.
4. **Verify numerically before visually.** After every boolean call `measure()`
   and confirm face count and volume moved as expected. After positioning
   assembly parts call `compare(a=..., b=..., kind="fit")` — status must be
   `touching` or `apart`, never `interpenetrating`. Only then `render_view()`.
5. **Checkpoint before risk.** `save_snapshot(name)` before any fillet chain,
   shell, loft, boolean on an import, or repair. On failure recover with
   `restore_snapshot` or `reset` — do not layer fixes onto a broken state.
6. **Never edit an exported artifact.** STEP / STL / 3MF are derived outputs.
   Change the source and re-run `execute`.
7. **Before final export:** `validate()`, then `design_audit()` for parametric
   robustness, then `export()`. `validate()` is a fast in-loop screen; `export()`
   runs the authoritative gate and can still reject.
8. **Drawings use the drafting stack.** Never reportlab / matplotlib / cairosvg /
   svgwrite. Engineering drawings come from `draftwright` (importable inside
   `execute`); a drawing is not done until its lint gate returns zero violations.
9. **Units are millimetres** unless the task states otherwise.

## Working loop

`reset` → read `build123d://quickref` → parameters block → small `execute` step →
`measure` → `render_view` when a shape is new or suspicious → repeat →
`validate` → `design_audit` → `export`.

Register named parts with `show(shape, "name")` so each can be rendered,
measured, compared and exported independently.

## Load a skill before long procedures

Always-on rules above are the only geometry guidance in this file. For the full
procedure, invoke the matching skill instead of improvising:

| Situation | Skill |
|---|---|
| Build a part or assembly from a description, drawing, or spec | `b123d-modeling` |
| Change an existing model and prove the delta | `b123d-edit` |
| A solid fails the validity gate | `b123d-repair` |

## Server resources — cheaper than trial and error

| Resource | Read it when |
|---|---|
| `build123d://quickref` | Before writing any build code (accurate API for the installed version) |
| `build123d://selectors` | Choosing faces / edges by geometry |
| `build123d://bd_warehouse` | Fasteners, bearings, gears, pipes, threads — probe catalogue sizes first |
| `build123d://session` | Checking what the session currently holds |

## Reporting

Report measured numbers from `measure`, never estimated ones. State exported
file paths as returned by the tool. When `execute` errors, show the error and
explain the cause before retrying. Describe what a render actually shows, so a
mismatch is caught rather than assumed.
