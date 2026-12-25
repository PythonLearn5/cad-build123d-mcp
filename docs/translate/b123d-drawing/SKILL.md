---
name: b123d-drawing
description: 使用 build123d-mcp MCP 服务器，从 build123d 几何体创建或修正多视图二维工程图（已弃用，改用 draftwright）。
---

# 从 build123d 几何体创建工程图

当用户要求为某个 build123d 部件创建或修正工程图时，使用本技能（skill）。
工程图导出到项目的 `drawings/` 输出目录。

**共有两条路径——从自动路径开始。**

1. **自动（`make_drawing`）** —— 一次调用就能把一个零件（或 STEP 文件）变成
   带尺寸、中心线和 ISO 7200 标题栏的四视图 SVG + DXF。几乎所有零件都应先
   使用它。
2. **构建器（`build_drawing`）** —— 同一条流水线，但它会交还一个可编辑的
   `Drawing`，让你在导出*之前*修改它（增删尺寸、添加剖视或辅助视图）。
   当自动生成的图纸需要调整时使用。
3. **手工流水线** —— 逐个视图、逐个注释地手工构建。仅当构建器也无法
   表达的情形才需要它（例如真正的切割剖视）。
   作为兜底方案在文末说明。

需要 `build123d-drafting-helpers >= 0.7.0`（自动孔引出标注、阵列、定位尺寸
和剖视图）。

---

## 步骤 0 —— 先理解零件

在开始制图之前，先构建并检查几何体：

```
mcp__build123d-mcp__execute  — build the part in the session
mcp__build123d-mcp__measure  — confirm volume, bbox, face count
mcp__build123d-mcp__render_view (save_to='/tmp/preview.png') — visual sanity check
```

在构建步骤中，用 `show(part, "part")` 把零件登记在一个稳定的名称下——
手工流水线的 `suggest_view_layout(object_name="part")` 和 lint 步骤
都按该名称引用它。

记下包围盒的尺寸范围，以及零件是否具有旋转对称性。
这能告诉你自动图纸是否会捕捉到关键特征，
并驱动后续所有手工布局决策。

---

## 步骤 1 —— 自动生成图纸（从这里开始）

在你构建该零件的同一个 `execute()` 会话中：

```python
from build123d_drafting import make_drawing

svg, dxf = make_drawing(
    part,                       # an in-session build123d object, OR a "path/to/part.step"
    out="drawings/bracket",     # output stem; ".svg"/".dxf" are appended
    title="BRACKET",            # ISO 7200 document title
    number="DWG-042",           # ISO 7200 document identifier
    tolerance="ISO 2768-f",     # general tolerance
    drawn_by="Your Name",
)
```

`make_drawing` 会自动选择比例 + ISO 幅面，投影前视/俯视/侧视/等轴测视图并进行
标注——然后执行 lint 并同时写出 SVG 与 DXF。可以直接传入内存中的对象
（无需经过 STEP 往返转换），也可以传入 STEP 文件路径。

从 helpers v0.7.0 起，自动标注已**完整覆盖棱柱类零件**：
每个被识别出的孔都会得到分组引出标注（"4× ø10 THRU"、沉孔/深度符号），
螺栓圆会得到带节圆中心线的 "EQ SP ON øD BC" 引出标注，
线性阵列会得到间距尺寸，每个孔都会得到中心标记，
以及从 X/Y 最小角点基准出发的基线 X/Y 定位尺寸，
不通孔/沉孔会自动触发 SECTION A–A。
车削类零件会得到外径/长度尺寸、中心线和内孔引线标注。
**不要清空并重新放置这些注释**——只修改错误或遗漏的部分。

然后进行验证（步骤 3）。对大多数零件而言，到这里就完成了。

`make_drawing` **不会**做的事：功能基准选择、GD&T、按配合给定的公差、
螺纹引出标注、螺旋/自由曲线轮廓尺寸、跨轴孔的*定位*尺寸、
车削法兰上的阵列引出标注，以及剖面线填充。如果 lint 报告
`feature_not_dimensioned` / `feature_count_mismatch`，
说明有内容因版面空间不足而被跳过——
在步骤 2 中只补上那一条引出标注即可。

默认定位基准是零件的 X/Y 最小角点；
如果功能基准与之不同，应在步骤 2 中重新锚定这些尺寸，
而不是重建整张图纸。

---

## 步骤 2 —— 用 Drawing 构建器定制

当自动图纸已经接近可用但仍需修改时，把 `make_drawing` 换成 `build_drawing`。
它运行完全相同的流水线，但在导出**之前**返回一个可编辑的 `Drawing`，
因此你的修改会体现在输出结果中。下文用到的每个类和函数（`Dimension`、
`Leader`、`TitleBlock`、`Drawing` 方法等）的确切签名和关键字参数名，
请阅读 `build123d://drafting-api` 资源——它由已安装的库生成，
因此始终与实际版本一致：

```python
from build123d_drafting import build_drawing, Leader

dwg = build_drawing(part, out="drawings/bracket", title="BRACKET",
                    number="DWG-042", tolerance="ISO 2768-f", drawn_by="Your Name")

# Available on dwg:
#   dwg.views        {"front","plan","side","iso"} → (visible, hidden) compounds
#   dwg.annotations  mutable list of annotation objects
#   dwg.draft / dwg.scale / dwg.page_w / dwg.page_h
#   dwg.look_at / dwg.dist   (scaled-space building blocks for custom cameras)
#   dwg.at(view, x, y, z)    → page point (px, py, 0) mapped from world coordinates

# Add a dimension/leader the automatic pass missed:
dwg.add(Leader(tip=dwg.at("front", 10, 0, 5), elbow=(8, 40, 0),
               label="ø4 BORE", draft=dwg.draft), "ldr_bore")

# Drop an automatic annotation by name. Auto names: dim_height, dim_od, dim_width,
# centerline_front, centerline_side, ldr_z0…, dim_step_0…, title_block.
dwg.remove("dim_od")

# Re-lint after edits, then export:
issues = dwg.lint()                       # list of LintIssue; [] when clean
svg, dxf = dwg.export("drawings/bracket")
```

`make_drawing(...)` 完全等价于 `build_drawing(...).export()`。

**添加剖视或辅助视图**用 `add_view()`。给它一个（预先切割好的）形状、
**缩放后**空间中的相机位置（由 `dwg.look_at` 和 `dwg.dist` 组合而成，与标准
视图使用同一套约定）、一个 up 向量和一个页面位置；它返回该视图的坐标辅助对象
（`ViewCoordinates`）：

```python
look = dwg.look_at
bottom = (look[0], look[1], look[2] - dwg.dist)        # camera below the part
vc = dwg.add_view("bottom", part, bottom, (0, 1, 0), (260.0, 60.0))
px, py = vc.pp(world_x, world_y, world_z)              # annotate using the helper
```

只有当构建器也无法表达你的需求时，才退回到**手工流水线**（见下文）——最常见的
情况是真正的切割/剖视（你必须亲自把零件与切割盒做布尔运算），或者完全定制的
多零件图纸。

---

## 步骤 3 —— 验证

```
mcp__build123d-mcp__render_drawing(svg_path='drawings/part_name.svg', save_to='/tmp/dwg.png')
```

继续下一步前先检查渲染出的 PNG：确认视图方向正确且完整、
尺寸清晰可读且没有互相碰撞、标题栏内容无误。
lint 步骤报出的 `view_annotation_overlap` 警告通常在这里表现为引线过于拥挤——
若有影响，用构建器（步骤 2）修正。

然后保留标签元数据，并检查导出的文件本身：

```
mcp__build123d-mcp__save_drawing_annotations(svg_path='drawings/part_name.svg')
mcp__build123d-mcp__inspect_drawing(svg_path='drawings/part_name.svg')
```

build123d 把文字渲染成字形路径，因此从已完成的 SVG 中无法还原标签字符串——
`save_drawing_annotations` 会写出一个 `.dims.json` 附属文件，供
`inspect_drawing(svg_path=...)` 读回，使你（或后续会话）无需重建任何内容就能
检查幅面尺寸、图层和注释内容。

该附属文件只记录通过 `annotate()` **在当前会话中**登记的注释。
如果 SVG 是由独立脚本（步骤 4）生成的，注释存在于那个脚本的进程里，
工具会告诉你没有写出任何内容——
此时重新导出附属文件是脚本自己的职责。

---

## 步骤 4 —— 保存独立的重生成脚本（默认行为）

除非用户明确选择退出，否则还要向 `scripts/drawings/<part>.py`
写一个整洁、可提交的脚本，它一次运行即可重新生成该图纸。
图纸应当作为可复现的代码纳入版本控制，而不仅仅是输出产物。
这必须是一个整洁、可复现的脚本——**不是**你探索性
`execute()` 会话的转储。

如果项目中该路径已存在同名冲突（例如已有 `scripts/drawings.py` 模块），
**不要**在它旁边再创建 `scripts/drawings/` 目录——
选择不冲突的路径，例如 `scripts/<part>_drawing.py`，
并遵循项目现有的脚本布局。

根据你获得几何体的方式选择对应情形：

**A —— 从 STEP 文件出图** → 使用 `generate_script()`。
它会写一个可编辑的 `build_drawing` 脚本
（包含导出前定制的衔接位置），该脚本从磁盘重新加载 STEP：

```python
from build123d_drafting import generate_script

generate_script(
    "path/to/part.step",
    out="scripts/drawings/bracket",   # → writes scripts/drawings/bracket.py
    title="BRACKET", number="DWG-042",
    tolerance="ISO 2768-f", drawn_by="Your Name",
)
```

生成的脚本会把 SVG/DXF 导出到**与脚本自身同级**的位置
（`out=_stem` 那一行使用脚本自己的路径），
例如 `scripts/drawings/bracket.svg`。如果你希望输出到 `drawings/` 目录下，
请编辑生成脚本中最后的 `dwg.export(...)` 那一行。

**B —— 绘制会话内的对象** → `generate_script()` 无法嵌入活动对象
（它从磁盘重新加载几何体，遇到 `Shape` 会抛出 `TypeError`）。
请手工编写脚本，使其自包含：

1. 重建零件——如果项目有零件构建模块就导入它（首选），
   否则内联最小化的构建代码。
2. 用你先前使用的相同参数调用 `make_drawing` / `build_drawing`。

```python
#!/usr/bin/env python3
"""BRACKET — regenerates drawings/bracket.svg + .dxf in one run."""
from build123d_drafting import make_drawing
from myproject.bracket import build_bracket   # the part's source of truth

part = build_bracket()
make_drawing(part, out="drawings/bracket", title="BRACKET",
             number="DWG-042", tolerance="ISO 2768-f", drawn_by="Your Name")
```

如果零件是在会话中临时构建、没有可导入的源文件，
那就先把它导出为 STEP，然后改用情形 A——
这样既能保持脚本可复现，又不必粘贴草稿几何代码。

告知用户脚本保存在哪里。

---
---

# 手工流水线（兜底方案）

**仅**当 `make_drawing` / `build_drawing` 无法表达该图纸时
才使用本节（真正的切割剖视、定制布局）。
它逐个视图、逐个注释手工构建。上面的步骤 0 仍然适用；
以下步骤取代步骤 1–3。

## 手工 1 —— 选择视图（第三角投影）

标准四视图布局。幅面大小在手工 2 中根据零件尺寸范围确定（大多数零件用
A4 横向 297 × 210 mm；大型零件用 A3 横向 420 × 297 mm）。

| 视图 | 相机位置（缩放空间） | Up 向量 | 作用 |
|------|-------------------------------|-----------|------|
| 前视（沿 -Y） | `(cxs, cys − DIST, czs)` | `(0, 0, 1)` | 主要尺寸 |
| 侧视（沿 +X）  | `(cxs + DIST, cys, czs)` | `(0, 0, 1)` | 深度/内孔 |
| 俯视（沿 +Z）  | `(cxs, cys, czs + DIST)` | `(0, 1, 0)` | 外形轮廓 |
| 等轴测        | `(cxs+ID, cys+ID, czs+ID)`         | `(0, 0, 1)` | 示意图，不加尺寸 |

其中 `cxs = cx * SCALE`、`cys = cy * SCALE`、`czs = cz * SCALE`，
`DIST = bbox_max * SCALE + 100`（正交相机始终位于缩放后的包围盒之外），
以及 `ID = DIST / (3 ** 0.5)`（等轴测相机沿等轴对角线保持相同的距离）。

**关键：** 视线方向 = `look_at − camera`。要得到纯正交投影，相机的非轴向坐标
必须等于缩放后的质心——若用 `(0, -DIST, 0)` 代替 `(cxs, cys - DIST, czs)`，
只要质心不在轴线上，就会引入一个不易察觉的倾斜。

等轴测相机在三个轴上使用相同的 `+ID` 偏移，得到标准的等轴测视图。当某个关键
特征否则会被遮住时，可将其中一轴取反（例如 `(cxs-ID, cys+ID, czs+ID)`）来翻转
示意图朝向。

轴线映射校验和版面位置布局都在手工 2 中、确定 SCALE 之后完成——见那里的
`view_axes` 和 `suggest_view_layout` 调用。

---

## 手工 2 —— 选择幅面与比例，然后投影

使用 `build123d_drafting` 中的 `choose_scale()`——它采用与自动流水线相同的
阈值，并且同时返回 `TB_W`（标题栏宽度）：

```python
from build123d_drafting import choose_scale

# Extract geometry from part — drives all layout decisions below.
_bb   = part.bounding_box()
x_size = _bb.max.X - _bb.min.X
y_size = _bb.max.Y - _bb.min.Y
z_size = _bb.max.Z - _bb.min.Z
cx = (_bb.min.X + _bb.max.X) / 2
cy = (_bb.min.Y + _bb.max.Y) / 2
cz = (_bb.min.Z + _bb.max.Z) / 2
bbox_max = max(x_size, y_size, z_size)

SCALE, PAGE_W, PAGE_H, TB_W = choose_scale(x_size, y_size, z_size)
```

用 `suggest_view_layout` MCP 工具计算版面位置——它会考虑标题栏占位，并在视图
与标题栏冲突或视图彼此冲突时给出警告：

```
# TB_W comes from choose_scale() — do NOT hardcode 150.0, it is 120.0 on A4.

mcp__build123d-mcp__suggest_view_layout(
    object_name="part",        # name passed to show() in Step 0
    page_w=PAGE_W, page_h=PAGE_H, scale=SCALE,
    title_block_w=TB_W,
    title_block_h=24,          # ISO 7200 title block height with revision + legal_owner rows
)
```

如果零件不在会话中（例如导入失败或超时），改为传入
`extents=[x_size, y_size, z_size]`（以及可选的 `centroid=[x, y, z]`）而不是
`object_name`——布局只需要包围盒，不需要活动几何体。

检查 `result["warnings"]`——如果有视图与标题栏或其他视图重叠，
工具会指出来，并可能建议改用更小的比例或更大的幅面。
先处理完警告再继续。然后提取位置：

```python
# Extract positions from suggest_view_layout result.
# Re-run suggest_view_layout above if the part geometry changes before Manual 2.
FV_X, FV_Y   = <result["views"]["front"]["VIEW_X"]>, <result["views"]["front"]["VIEW_Y"]>
SV_X, SV_Y   = <result["views"]["side"]["VIEW_X"]>,  <result["views"]["side"]["VIEW_Y"]>
PV_X, PV_Y   = <result["views"]["plan"]["VIEW_X"]>,  <result["views"]["plan"]["VIEW_Y"]>
ISO_X, ISO_Y = <result["views"]["iso"]["VIEW_X"]>,   <result["views"]["iso"]["VIEW_Y"]>
```

然后投影：

```python
part_scaled = part.scale(SCALE)

# Scaled centroid — used as look_at AND as the camera's off-axis coordinates.
# Off-axis coords must match look_at so view direction stays pure-orthographic.
cxs, cys, czs = cx * SCALE, cy * SCALE, cz * SCALE
look_at_s = (cxs, cys, czs)
DIST = bbox_max * SCALE + 100          # camera always outside the scaled bbox
ID   = DIST / (3 ** 0.5)               # iso offset — same distance along equal-axis diagonal

# Per-view camera positions: only the on-axis component differs.
# Remove entries for views you don't need.
VIEWS = {
    "front": ((cxs, cys - DIST, czs), (0, 0, 1)),  # looking along +Y
    "side":  ((cxs + DIST, cys, czs), (0, 0, 1)),  # looking along -X
    "plan":  ((cxs, cys, czs + DIST), (0, 1, 0)),  # looking down -Z
}
VIEW_POS = {
    "front": (FV_X, FV_Y),
    "side":  (SV_X, SV_Y),
    "plan":  (PV_X, PV_Y),
}

# Project and place each orthographic view; collect results by name.
view_proj = {}  # {name: (placed_vis, placed_hid_or_None)}
for view_name, (camera_pos, up) in VIEWS.items():
    vis, hid = part_scaled.project_to_viewport(camera_pos, up, look_at_s)
    if not list(vis):
        raise ValueError(f"project_to_viewport returned empty geometry for {view_name} camera {camera_pos}")
    vx, vy = VIEW_POS[view_name]
    placed     = Compound(children=list(vis)).locate(Location((vx, vy, 0)))
    placed_hid = Compound(children=list(hid)).locate(Location((vx, vy, 0))) if hid else None
    view_proj[view_name] = (placed, placed_hid)

# Iso uses the scaled part and a distance-safe offset on all three axes.
iso_vis, iso_hid = part_scaled.project_to_viewport(
    (cxs + ID, cys + ID, czs + ID), (0, 0, 1), look_at_s
)
iso   = Compound(children=list(iso_vis)).locate(Location((ISO_X, ISO_Y, 0)))
iso_h = Compound(children=list(iso_hid)).locate(Location((ISO_X, ISO_Y, 0))) if iso_hid else None
```

现在校验每个视图的轴线映射。此处已经可用 `cxs`/`cys`/`czs`；把 `look_at` 替换成
实际的数值：

```
mcp__build123d-mcp__view_axes(viewport_origin=[cxs, cys-DIST, czs], viewport_up=[0,0,1], look_at=[cxs,cys,czs])
mcp__build123d-mcp__view_axes(viewport_origin=[cxs+DIST, cys, czs], viewport_up=[0,0,1], look_at=[cxs,cys,czs])
mcp__build123d-mcp__view_axes(viewport_origin=[cxs, cys, czs+DIST], viewport_up=[0,1,0], look_at=[cxs,cys,czs])
```

把结果作为注释复制进脚本——它们是手工 3 中
坐标辅助函数的权威依据。

---

## 手工 3 —— 坐标辅助函数

为每个视图写一对辅助函数，使注释坐标由世界几何推导而来，
而不是硬编码的页面数字。用手工 2 得到的 `view_axes` 结果
来确定符号正负——切勿凭假设：

```python
# Front view (camera along −Y): world_X → page_X (+1), world_Z → page_Y (+1)
def FX(x): return FV_X + (x - cx) * SCALE
def FZ(z): return FV_Y + (z - cz) * SCALE

# Side view (camera along +X): world_Y → page_X (+1), world_Z → page_Y (+1)
def SX(y): return SV_X + (y - cy) * SCALE
def SZ(z): return SV_Y + (z - cz) * SCALE
```

对于等轴测视图（两个世界轴共用一个页面轴），改用 `ViewCoordinates.pp()`：

```python
from build123d_drafting import ViewCoordinates, view_axes
# ViewCoordinates(axes, view_x, view_y, cx, cy, cz, scale)
iso_vc = ViewCoordinates(
    view_axes((cxs + ID, cys + ID, czs + ID), (0, 0, 1), look_at_s),
    ISO_X, ISO_Y, cx, cy, cz, SCALE,
)
page_x, page_y = iso_vc.pp(world_x, world_y, world_z)
```

在放置任何注释之前，先验证一个已知的范围（例如零件顶部）能映射到合理的页面
Y 值。

---

## 手工 4 —— 用 build123d_drafting 添加注释

```python
from build123d_drafting import (
    Centerline, Dimension, Leader, TitleBlock,
    annotate, draft_preset, lint_drawing, place_dims, set_page,
)

draft = draft_preset(font_size=2.5, decimal_precision=1)
```

**旋转对称零件的中心线与内孔引线**（Z 轴圆柱）：

```python
# Z-axis diameters, largest first (or build the list by hand):
from build123d_drafting import analyse_cylinders, dedup_diams
z_diams = dedup_diams(analyse_cylinders(part)[0])
if z_diams:
    # Rotation-axis centreline in front and side views
    annotate(Centerline(
        (FX(cx), FZ(_bb.min.Z) - 5, 0),
        (FX(cx), FZ(_bb.max.Z) + 5, 0),
    ), "centerline_front")
    annotate(Centerline(
        (SX(cy), SZ(_bb.min.Z) - 5, 0),
        (SX(cy), SZ(_bb.max.Z) + 5, 0),
    ), "centerline_side")

    # Inner bore leaders — arrowhead on bore edge, elbow to the left
    left_edge = FX(_bb.min.X)
    elbow_x   = left_edge - 10          # ~10 mm gap to left of part outline
    for i, d in enumerate(z_diams[1:4]):
        tip_z = FZ(cz) + (i - 1) * 10  # stagger vertically
        annotate(Leader(
            tip=(FX(cx - d / 2), tip_z, 0),
            elbow=(elbow_x, tip_z, 0),
            label=f"ø{d:.1f}" if d != int(d) else f"ø{int(d)}",
            draft=draft,
        ), f"bore_z{i}")
```

**堆叠尺寸**（使用 `place_dims`——它会自动处理偏移堆叠）：

```python
dims = place_dims([
    ((x0, y_base, 0), (x1, y_base, 0), "below", "14.8"),
    ((x0, y_base, 0), (x2, y_base, 0), "below",  "7.1"),
], draft)
for i, d in enumerate(dims):
    annotate(d, f"dim_name_{i}")
```

**引线标注**（直径引出标注、零件说明）：

```python
ldr = Leader(
    tip=(page_x, page_y, 0),
    elbow=(elbow_x, elbow_y, 0),
    label="ø4.0 BEARING",
    draft=draft,
)
annotate(ldr, "ldr_bearing_d")
```

**标题栏**（必须包含——为所绘零件使用真实取值）。
ISO 7200:2004 必填字段：

| ISO 7200 字段 | 参数 |
|----------------|-----------|
| 字段 1 —— 法定所有者 | `legal_owner=` |
| 字段 2 —— 文件描述 | `part_name`（第一个位置参数） |
| 字段 3 —— 文件标识 | `drawing_number`（第二个位置参数） |
| 字段 4 —— 版本标识 | `revision=` |

```python
tb = TitleBlock(
    "PART NAME",          # ISO 7200 field 2 — document title
    "DWG-NNN",            # ISO 7200 field 3 — document identifier
    drawing_scale=SCALE,  # syncs title block cell text with lint_drawing(drawing_scale=SCALE)
    material="CZ121 BRASS",
    general_tolerance="ISO 2768-f",
    designed_by="Your Name",
    revision="A",                 # ISO 7200 field 4 — revision indicator
    legal_owner="COMPANY NAME",   # ISO 7200 field 1 — legal owner
    width=TB_W,
    draft=draft,
).locate(Location((PAGE_W - TB_W - 10, 10, 0)))  # right-aligned: PAGE_W − block_width − margin
annotate(tb, "title_block")
```

每个注释对象都**必须**传给 `annotate()`——
否则 lint 和导出都看不到它。

---

## 手工 5 —— lint 闸门（导出前执行）

使用 MCP 工具——它直接从会话状态读取注释和视图形状：

```
# show() each placed view compound under a stable name so the MCP tool can find them.
show(view_proj["front"][0], "front_placed")
show(view_proj["side"][0],  "side_placed")
show(view_proj["plan"][0],  "plan_placed")
show(iso,                   "iso_placed")

mcp__build123d-mcp__lint_drawing(
    drawing_scale=SCALE,
    view_shape_names=["front_placed", "side_placed", "plan_placed", "iso_placed"],
)
```

`view_shape_names` 列表用于启用 `view_annotation_overlap` 和 `view_overlap`
检查。如果只需要标签/重叠检查、不需要视图边界检测，可以省略它。

```python
# Alternatively, call the helper directly in execute() for more control:
all_anns = list(dims) + [ldr1, ldr2, tb]
set_page(PAGE_W, PAGE_H, margin=10)
view_shapes = [placed for placed, _ in view_proj.values()] + [iso]
issues = lint_drawing(all_anns, drawing_scale=SCALE, view_shapes=view_shapes)
if issues:
    for iss in issues: print(f"  [{iss.severity}] {iss.code}: {iss.message}")
else:
    print("Lint: OK")
```

在 lint 干净之前不要导出（或者已理解并接受全部问题）。

常见的 lint 失败及修正方法：
- `label_axis_swap` —— 尺寸端点被交换了（X↔Y）；检查坐标辅助函数的符号
- `label_mismatch` —— 标签字符串与几何距离不符；重新核对比例
- `page_bounds` —— 注释超出了 297×210 的页边距范围；调整视图位置
- `view_annotation_overlap` —— 注释的包围盒与视图轮廓重叠；移动该尺寸
- `view_overlap` —— 两个视图轮廓相互重叠；以更小比例或更大幅面重新运行 `suggest_view_layout`

---

## 手工 6 —— 导出 SVG 和 DXF

```python
part_color = Color(0, 0, 0)
hid_color  = Color(0.5, 0.5, 0.5)
dim_color  = Color(0, 0.2, 0.7)

svg_exp = ExportSVG(margin=10)
svg_exp.add_layer("part",   line_color=part_color, line_weight=0.5)
svg_exp.add_layer("hidden", line_color=hid_color,  line_weight=0.25,
                  line_type=LineType.HIDDEN)
svg_exp.add_layer("dims",   line_color=dim_color,  fill_color=dim_color,
                  line_weight=0.05)
for placed, _ in view_proj.values():
    svg_exp.add_shape(placed, layer="part")
svg_exp.add_shape(iso, layer="part")
for _, placed_hid in view_proj.values():
    if placed_hid:
        svg_exp.add_shape(placed_hid, layer="hidden")
if iso_h:
    svg_exp.add_shape(iso_h, layer="hidden")
for ann in all_anns:
    svg_exp.add_shape(ann, layer="dims")
svg_exp.write(str(output_dir / "part_name.svg"))

# Mandatory: fix the SVG viewBox so the full ISO page is preserved, not cropped
# to the content bounding box (build123d ExportSVG default).
from build123d_drafting import fix_svg_page_size
fix_svg_page_size(str(output_dir / "part_name.svg"), PAGE_W, PAGE_H)
```

然后导出 DXF（相同的图层结构；省略 `line_color`、`fill_color` 和 `line_type` 参数）：

```python
from build123d import ExportDXF

dxf_exp = ExportDXF()
dxf_exp.add_layer("part",   line_weight=0.5)
dxf_exp.add_layer("hidden", line_weight=0.25)
dxf_exp.add_layer("dims",   line_weight=0.05)
for placed, _ in view_proj.values():
    dxf_exp.add_shape(placed, layer="part")
dxf_exp.add_shape(iso, layer="part")
for _, placed_hid in view_proj.values():
    if placed_hid:
        dxf_exp.add_shape(placed_hid, layer="hidden")
if iso_h:
    dxf_exp.add_shape(iso_h, layer="hidden")
for ann in all_anns:
    dxf_exp.add_shape(ann, layer="dims")
dxf_exp.write(str(output_dir / "part_name.dxf"))
```

---

## 手工 7 —— 用 MCP 服务器验证 SVG

```
mcp__build123d-mcp__render_drawing(svg_path='drawings/part_name.svg', save_to='/tmp/dwg.png')
```

继续下一步前先检查渲染出的 PNG。

---

## 手工 8 —— 合并为 PDF（可选）

要把多张图纸的 SVG 组装成一个多页 PDF，先用 `resvg-py` 把每个 SVG 以 200 DPI
栅格化，再用 `fpdf2` 合并页面。

`PAGE_W` 和 `PAGE_H` 是手工 2 中选定的值（例如 A4 为 297/210，
A3 横向为 420/297）。全程使用它们，使 PDF 与图纸幅面一致。

```python
import resvg_py
from fpdf import FPDF

# PAGE_W, PAGE_H set in Manual 2
fmt = "A4" if PAGE_W < 400 else "A3"

png_bytes = resvg_py.svg_to_bytes(svg_path=str(svg_path), dpi=200)

pdf = FPDF(orientation="L", unit="mm", format=fmt)
pdf.add_page()
pdf.image(tmp_png_path, x=0, y=0, w=PAGE_W, h=PAGE_H)
pdf.output("drawings/output.pdf")
```

build123d 的 `ExportSVG` 写出的是 Y 轴向上的坐标；
`viewBox` 原点编码了内容在幅面上的位置。
要为 PDF（Y 轴向下、原点在左上角）还原正确的 Y 位置：

```python
vb_y = float(svg_root.get("viewBox").split()[1])   # negative in Y-up drawing coords
assert vb_y <= 0, f"Unexpected positive viewBox Y: {vb_y} — check ExportSVG output"
pdf_y = PAGE_H - abs(vb_y)
```

如果 assert 触发，说明该 SVG 是用另一套坐标约定生成的；在放置图像之前先检查
`viewBox`。

---

## 手工 9 —— 保存独立的重生成脚本（默认行为）

与步骤 4 相同的默认规则：除非用户明确选择退出，否则保存一个整洁、
可提交的 `scripts/drawings/<part>.py`，一次运行即可重新生成该图纸。
手工流水线没有 `generate_script()` 捷径，因此要手工组装脚本——
重建零件（导入其源模块，或加载 STEP），
然后依次执行上面的投影 / 注释 / 导出步骤。
保持脚本整洁、可复现，而不是把探索性会话粘贴过来。

---

## 布局经验法则

- 任意两个视图轮廓之间至少留出 ≥ 12 mm。
- 尺寸线放在所测量视图的下方/左侧；引线折点要避开几何体。
- 等轴测视图放在被正交视图占用最少的角落（通常是左下角或最右侧）。
- 标题栏：右下角，宽 150–170 mm，Y 锚点距底部 ≈ 11 mm。
- 不要在等轴测视图上标注尺寸——它只是示意图。

---

## 轴线符号速查表

`view_axes` 的输出驱动所有坐标辅助函数。常见情形：

| 相机（VIEWS 键） | Up | world_X | world_Y | world_Z |
|--------------------|----|---------|---------|---------|
| -Y（前视） | +Z | page_X (+1) | — | page_Y (+1) |
| +X（侧视）  | +Z | — | page_X (+1) | page_Y (+1) |
| +Z（俯视）  | +Y | page_X (+1) | page_Y (+1) | — |
| -X（备选）   | +Z | — | page_X (-1) | page_Y (+1) |

当相机位于负轴上时符号会翻转——始终用
`view_axes` 验证，不要凭假设。
