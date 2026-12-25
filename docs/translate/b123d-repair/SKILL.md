---
name: b123d-repair
description: 使用显式的 build123d/OCP 修复代码、快照和导出闸门验证，诊断并修复未通过 validate() 或导出闸门的无效 build123d 实体或导入 STEP 实体。
---

# 用 build123d 修复无效几何（b123d-repair）

当 `validate()` 或 `export()` 闸门对某个形状报告 FAIL 时——一个导入进来就是坏的
STEP，或一个被你自己的构造损坏的实体——而目标是在**不超出缺陷本身范围去改变几何**
的前提下，得到一个水密、流形、BRepCheck 有效且能通过导出闸门的实体，就使用本技能。

这里的每一条配方都在真实的缺陷件上验证过；每个条目都会说明它何时适用、何时失败，
以及下一步该试什么。按顺序爬这条阶梯——先试最便宜的修复——并用**导出闸门**验证
每一次尝试，而不是只用 `validate()`（Step 2 解释了原因）。

本技能刻意设计成由 agent 撰写代码的修复工作流，而不是自动修补器。MCP 服务器应当通过
回答以下问题来帮助你写出更好的 build123d/OCP 代码：

- `validate()` / `export()` —— 当前或已写入的形状在结构上是否可接受？
- `locate_gate_defects()` —— 失败的面、边或网格缺陷在哪里？
- `find_bored_bosses()` —— 当失败的编辑涉及延长带孔凸台时，存在哪些孔/端面候选，
  端面是否被拆分成多个面？
- `repair_advice()` —— 哪条经过实战验证的通用修复/编辑配方适合该缺陷与所请求的目标，
  并带有验收检查与停止条件？
- 本修复技能 —— 哪种通用修复模式适合该缺陷类别？

真正改变几何的修复本身应当是 `execute()` 中的显式代码，配有具名变量、打印出来的测量值、
`save_snapshot()` / 回滚检查点，以及可见的体积/bbox/闸门审计。不要把修复委托给一个
不透明的 MCP 工具，让它静默地操作 B-rep 并返回一个形状；这会阻碍 agent 对设计意图的
推理，并使一次成功的修复难以与一次意外的几何手术区分开来。

---

> **build123d 0.15+** 用 `nanocct` 取代了 `OCP`。下文示例中凡出现
> `from OCP.X import ...`，都改写成 `from nanocct.X import ...`；`version()` 会显示你
> 装的是哪个 build123d。

## Step 0 —— 先诊断，再动刀

不要盲目施加修复。先确定缺陷类别及其位置。

1. **精确读取闸门输出。** FAIL 原因会指明类别，而类别决定配方：
   - `B-rep is not well-formed (BRepCheck failed)` → 一个畸形面
     （通常不可定向、面积为零或朝向反转）—— Step 1 的第 1-4 级。
   - `N open edge(s) — not watertight` → 未缝合/缺失的面 —— 第 4-5 级。
   - `N non-manifold edge(s)` → 一条被 3 个以上面共享的边 —— 通常是重合面造成的
     构造缺陷；优先重新构造（Step 4）而不是做手术。
   - `mesh open edge(s)` / `mesh non-manifold` / `face(s) failed to
     tessellate` 并且 **`brep_valid: true`** → 纯网格缺陷（一个近乎零面积的
     不可网格化面，或一次自接触）—— 第 5 级。
   - `face(s) failed to tessellate at a finer mesh deflection`
     并且 **`brep_valid: true`** → 一个容差敏感的纯网格缺陷：该面在默认闸门挠度下
     能网格化，但当下游消费者要求更细的网格时就失败 —— 第 5 级，使用其中的
     重新补片/重新缝合变体。
   - `vertex(es) where a tessellated edge endpoint misses its BREP vertex`
     并且 **`brep_valid: true`** → 也是纯网格缺陷，但与上面两种不同：一个先前被补过/
     修过的面，其边界在拓扑上是闭合的（所以 BRepCheck 甚至 `mesh open edge(s)` 都能
     读出干净），但在几何上偏离顶点不到一毫米 —— 第 5 级，使用其中的
     更紧容差重新补片变体，而不是丢弃并缝合的那个。
2. **取得坐标。** `locate_gate_defects()` 返回失败边/面的 3D 位置和 B-rep 标识——
   修复那个确切的点，绝不盲目追缺陷。也要读它的顶层 `diagnosis` 块：`primary_kind`、
   `diagnostic_classes` 和 `repair_families` 告诉你该先试哪一级，而每个缺陷的
   `next_step` 说明该写什么样的显式 `execute()` 修复，并提醒你用 `export()` 验证写出的
   STEP。如果该缺陷属于已知的疑难模式，调用 `repair_advice()`，把闸门输出作为
   `error_text`、请求的编辑作为 `goal`、缺陷坐标作为 `context`。把返回的配方当作你自己
   `execute()` 代码的检查清单；不要把它当成一个会改变几何的工具。
3. **定位到面**：当失败来自 BRepCheck 时——在整个实体上构建一个分析器，
   而不是每个面建一个（`locate_gate_defects()` 本身之所以在进程外运行，正是因为逐面的
   BRepCheck 工作“在复杂零件上可能运行数分钟”；在 `execute()` 内对一个大型导入件逐面
   重建分析器有同样的超时风险）：

   ```python
   from OCP.BRepCheck import BRepCheck_Analyzer
   analyzer = BRepCheck_Analyzer(part.wrapped)   # one pass over the whole solid
   suspects = [
       (i, f.geom_type, round(f.area, 6), f.center())
       for i, f in enumerate(part.faces())
       if not analyzer.IsValid(f.wrapped) or abs(f.area) < 1e-6
   ]
   print(suspects)   # match centers against locate_gate_defects() coordinates
   ```

4. **判定：是继承来的还是自己引入的？** 如果形状在你上一个操作之前是有效的，那缺陷
   就是自己引入的——`restore_snapshot()` 回滚，然后改用 Step 4 的规避规则重建那一步，
   而不是在已受损的结果上继续操作。手术只用于那些你无法靠构造规避掉的缺陷（导入的文件，
   或重做代价过高的上游步骤）。

---

## Step 1 —— 修复阶梯（从最便宜的开始）

按顺序尝试每一级；每次尝试后都用 Step 2 验证；在第一个结果能通过导出闸门的级别停下。

下面每一级都把它的原始 OCCT 结果用 `as_solid()` 包装，而不是裸的 `Part(...)` 调用——
已观察到 `Part(raw_shape)` 在一个确实被修好的形状上静默报告 `volume=0`
（`IsDone()` 为 True，几何没问题），而裸的 `Solid(raw_shape)` 只要形状是 `Compound`
而不是纯 `Solid` 就会抛 `Standard_TypeMismatch`——对于用 build123d 自带算子构建的任何东西
（哪怕只是一个普通的 `Box()`）这都是常态，不只是导入的 STEP 文件。定义一次，然后在每一级复用：

```python
from build123d.topology.shape_core import downcast  # OCP 7 and 8 alike
from OCP.TopAbs import TopAbs_SOLID, TopAbs_SHELL, TopAbs_COMPOUND
from OCP.TopoDS import TopoDS_Iterator
from OCP.ShapeFix import ShapeFix_Solid

def as_solid(shape):
    """Wrap a raw TopoDS_Shape (Solid, Compound, or sewn Shell) with a correct volume."""
    st = shape.ShapeType()
    if st == TopAbs_SOLID:
        return Solid(downcast(shape))
    if st == TopAbs_SHELL:
        return Solid(ShapeFix_Solid().SolidFromShell(downcast(shape)))
    if st != TopAbs_COMPOUND:
        raise RuntimeError(f"no solid or shell found in shape of type {st}")

    # Walk direct children only (TopoDS_Iterator, not a recursive TopExp_Explorer),
    # recursing into nested compounds — so a solid sitting next to a stray shell/
    # face is rejected as mixed content instead of silently ignored.
    solids, shells, mixed = [], [], False
    stack = [shape]
    while stack:
        it = TopoDS_Iterator(stack.pop())
        while it.More():
            child = it.Value()
            cst = child.ShapeType()
            if cst == TopAbs_SOLID:
                solids.append(downcast(child))
            elif cst == TopAbs_COMPOUND:
                stack.append(child)
            elif cst == TopAbs_SHELL:
                shells.append(downcast(child))
            else:
                mixed = True
            it.Next()

    if mixed or (solids and shells):
        raise RuntimeError(f"mixed topology in a {st} — expected only solids or only shells")
    if len(solids) == 1:
        return Solid(solids[0])
    if len(solids) > 1:
        raise RuntimeError(
            f"expected 1 solid, found {len(solids)} in a {st} — "
            "the operation likely didn't fully merge"
        )
    if len(shells) == 1:
        return Solid(ShapeFix_Solid().SolidFromShell(shells[0]))
    if len(shells) > 1:
        raise RuntimeError(
            f"expected 1 shell, found {len(shells)} in a {st} — sewing likely split the part"
        )

    raise RuntimeError(f"no solid or shell found in shape of type {st}")
```

绝不在多个实体/壳中静默挑一个，也绝不忽视与某个实体并列存在的其他拓扑——一个含有多个
实体/壳的 compound，或一个实体外加游离壳/面的混合，几乎总是意味着该操作没有完全合并，
或者一次缝合把零件拆开了；随意挑一个候选，会重新引入这个辅助函数正是为了消除的那个
静默部分体积 bug。即便如此，每次都要拿包装后结果的体积与修补前的体积做一次校验——
无论你用哪个包装器，包装 bug 和一次真正糟糕的修补都以同样的方式显现
（体积错误或为零），所以这个检查才是真正区分二者的手段。

导入以及 `show(candidate, "repaired")` 会在该名字安全时，于 `execute()` 中把确切注册的结果
绑定为 `repaired`；否则使用响应所报告的 `get_object("repaired")`。替换一个名字会把它
重新绑定到修复结果。`restore_snapshot()` 会重新绑定被恢复的注册名；其他变量以及指向旧
几何的别名仍留在作用域内。`bank_candidate()` 会对所选对象执行导出/闸门检查，并可选地
保存一个快照；它不会注册另一个形状。

因为 build123d-mcp 的 `execute()` 命名空间在多次调用之间是持续存在的，某一级尝试抛出
异常**不会**清除上一级留下的 `healed`——在每次尝试之前重新赋值 `healed = None`，
并在信任它之前检查 `healed is not None`，而不是假定一个裸引用反映的就是你刚试的那一级。

### 第 1 级 —— `ShapeFix_Shape`（数秒，非破坏性）

修复朝向反转的面（一次布尔可能翻转一个很远的面——例如一个孔底球面报告负面积），
以及布尔在导入形状的其他地方留下的零面积狭缝面。

```python
from OCP.ShapeFix import ShapeFix_Shape
fix = ShapeFix_Shape(part.wrapped)
fix.Perform()
healed = as_solid(fix.Shape())
```

失败于：该面确实不可定向（它自己的 wire 不一致）—— ShapeFix 报告成功，但导出闸门仍然
FAIL。转到第 2 级。

这一级作用于整个形状，所以它是本阶梯“只碰缺陷”这条纪律唯一需要附加警示的地方：
**优先做定向的实体修复，而不是宽泛的形状修补**（全局修补可能重新定向面或使体积塌陷）
这条常设规则在这里仍然适用。把 `healed` 当作候选而不是结果—— Step 2 的体积/bbox 检查
正是让这一级可以放心先试的原因；如果它移动了缺陷自身的面以外的任何东西，丢弃它，
直接跳到第 3 级（defeature），那一级的构造方式本身就是定向的。

### 第 2 级 —— 一次干净的布尔能 heal B-rep

一个良构的 OCCT fuse 会强制对整个壳重新计算，从而可能顺带 heal 掉一个 BRepCheck
无效的导入。与一个小实体做 fuse，让它在不碍事的地方穿透零件（或者把零件的两半做 union）。

两条注意事项，都是实地观察到的：
- **布尔可能静默丢弃一个无效实体** —— 务必检查 `healed.volume` 与原体积的差距在
  零点几个百分点以内。
- 在一个**自相交**的导入上，build123d 的 `Part` 算子会虚增体积；改为对裸实体使用原始
  OCCT API：

  ```python
  from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
  op = BRepAlgoAPI_Fuse(part.solids()[0].wrapped, tool.wrapped)
  op.Build()
  healed = as_solid(op.Shape())
  ```

### 第 3 级 —— defeature 掉畸形面

`BRepAlgoAPI_Defeaturing` 会移除指定的面并延伸相邻面来闭合缺口——当缺陷是一个离散的
面、且其相邻面都健康时，这是正确的工具。它也能干净地移除某个特征的若干面（沟槽、孔）
而不需要堵塞。

```python
from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
df = BRepAlgoAPI_Defeaturing()
df.SetShape(part.wrapped)
df.AddFaceToRemove(bad_face.wrapped)
df.Build()
healed = as_solid(df.Shape())
```

**体积检查是强制的**：defeature 可能静默*填充一个内孔*，只要该孔的壁包含被移除的那个面
（观察到：体积 +14% —— 一个被毁掉、却通过了闸门的零件）。只有当体积变化与缺陷本身
同量级（而不是与某个特征同量级）时，才接受这次修补。

失败于：狭缝面的相邻面无法延伸来闭合缺口；defeature 的输出未通过闸门；或者尽管
`IsDone()` 报告成功，（正确包装后的）healed 体积却回零或差异巨大——defeature 在一个
真正非平面/复杂的面之上可能静默产生退化形状，而不只是跑得慢或需要更长的超时。
不要用不同的容差重试；转到第 4 级。

**如果只是慢，不要干等——杀掉它继续往前走。** 一个顽固面的 `Build()` 在会话内可能超出
`execute()` 的超时，而把它作为独立脚本运行（Step 5）*同样*可能毫无输出地跑上好几分钟。
给独立尝试一次有限次数的检查（一次 `ps`/timeout，不是开放式盯守）；到那时仍未跑完的
defeature，与返回了坏结果的 defeature 一样具有诊断价值——杀掉进程并转到第 4 级，
而不要再继续等待。实地证据：在同一类缺陷上，几秒内就杀掉挂起的 defeature 并升级手段的
会话，还剩下预算去抵达一个可用的修复；而让独立 defeature 跑过它的超时窗口才放弃的
会话就没有了。

### 第 4 级 —— 针对不可定向狭缝面的 face surgery

极薄的狭缝面（一个退化的圆角残留，两条近似重合圆弧之间的一条带）是导入铸件上典型的
BRepCheck 杀手。按顺序逐级升级：

1. **若该面是平面的，直接从它自己的 wire 重建。** 最便宜、最直接——几何零改变，
   因为边界本身未被触碰。从*外* wire 重建，并显式重新加入任何内 wire——带一个孔的面
   不止一条 wire，只抓“某一条” wire 会静默丢掉其余的（已验证：在一块钻了孔的板上
   这样做，会重建成一块实心板，`IsDone()` 为 True，孔消失了，且不报错）：

   ```python
   from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
   from OCP.BRepTools import BRepTools_ReShape
   outer = bad_face.outer_wire()
   inner_wires = [w for w in bad_face.wires() if not w.wrapped.IsSame(outer.wrapped)]
   mk = BRepBuilderAPI_MakeFace(outer.wrapped, True)
   if not mk.IsDone():
       raise RuntimeError("MakeFace failed — non-planar wire, move to option 2")
   for w in inner_wires:
       mk.Add(w.wrapped)
   reshaper = BRepTools_ReShape()
   reshaper.Replace(bad_face.wrapped, mk.Face())
   healed = as_solid(reshaper.Apply(part.wrapped))
   ```

   在构造 `mk` 之后立刻检查 `IsDone()`，**在**加入任何内 wire **之前**——
   对一个已经失败的 builder 调用 `.Add()` 不会抛出可捕获的异常，而会让整个进程段错误
   （已验证：在非平面 wire 上直接复现，退出码 139）。只有当 wire（至少接近）平面时才
   有效——在一个真正非平面/BSpline 曲面上，`MakeFace` 会抛
   `Standard_Failure ... NULL shape`，或者 `IsDone()` 为 False，上面那条 `raise` 在任何
   `.Add()` 调用被执行之前就会触发。那个失败**就是**转到选项 2 的信号，
   而不是重试本选项的理由。
2. **用一个新曲面填充边界。** 对于非平面面，构建一张跨越*同一条* wire 各边的全新曲面，
   而不要假定平面性——`BRepFill_Filling`，把 wire 的每一条边都 Add 进去，可以处理任意
   N 条边的边界（一个普通的 `BRepFill` 直纹面只能跨越恰好 2 条边——只有当狭缝面确实只有
   2 条长边界边时才用那个更简单的形式）。这仍然要求 wire 本身完好（它的边构成一条闭合环）——
   只有*曲面*被假定是垃圾；如果 wire 也是坏的，这里 `filling.IsDone()` 同样会返回 False，
   那就是转到选项 3 的信号，而不是换一组边连续性设置重试：

   ```python
   from OCP.BRepFill import BRepFill_Filling
   from OCP.GeomAbs import GeomAbs_C0
   from OCP.BRepTools import BRepTools_ReShape
   filling = BRepFill_Filling()
   for e in bad_face.edges():
       filling.Add(e.wrapped, GeomAbs_C0, True)
   filling.Build()
   if not filling.IsDone():
       raise RuntimeError("BRepFill_Filling failed — wire itself is broken, move to option 3")
   reshaper = BRepTools_ReShape()
   reshaper.Replace(bad_face.wrapped, filling.Face())
   healed = as_solid(reshaper.Apply(part.wrapped))
   ```

   `filling.IsDone()` 可能为 True，而 `BRepCheck_Analyzer` 仍然报告原始填充面无效——
   在这里这是预期内的；通过一次完整重缝合（见下）和导出闸门来验证，而不是原始面检查。
   补片之后，以小容差（0.005-0.05 mm）对所有面做一次跟进重缝合，往往能闭合单纯填充
   留下的残余缝隙——先从小容差开始，只有合不上时才把容差放大：

   ```python
   from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing
   sew = BRepBuilderAPI_Sewing(0.01)   # small tol — widen toward 0.05mm if needed
   for f in healed.faces():
       sew.Add(f.wrapped)
   sew.Perform()
   healed = as_solid(sew.SewedShape())
   ```

3. **替换为三角化微面补丁。** 当选项 2 *同样*无法产出有效的填充面时（一个确实不合作的
   BSpline，抗拒被重建为单一曲面），别再试图把它重建为一个单独曲面——把这个坏面网格化，
   改用许多小的*平面*三角面重建它。平面三角形不可能非平面或不可定向，所以这从根本上绕开
   了底层的病态，代价是那一小片补丁区域会变成多面体化（一个有界的、量级等于网格化容差的
   形状误差，而不是前两个选项给出的接近零的变化——这是本级中第一个不属于几何精确修复的
   选项）：

   ```python
   from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace, BRepBuilderAPI_Sewing
   from OCP.BRepCheck import BRepCheck_Analyzer
   from OCP.gp import gp_Pnt
   verts, tris = bad_face.tessellate(0.1)
   tri_faces = []
   for a, b, c in tris:
       pa, pb, pc = verts[a], verts[b], verts[c]
       poly = BRepBuilderAPI_MakePolygon(gp_Pnt(pa.X, pa.Y, pa.Z), gp_Pnt(pb.X, pb.Y, pb.Z), gp_Pnt(pc.X, pc.Y, pc.Z), True)
       mk = BRepBuilderAPI_MakeFace(poly.Wire())
       if mk.IsDone():
           tri_faces.append(mk.Face())   # skip degenerate triangles silently
   healed = None
   for tol in (0.005, 0.05, 0.1, 0.25):   # start small; widen only if it doesn't close
       sew = BRepBuilderAPI_Sewing(tol)
       for f in part.faces():
           if not f.wrapped.IsSame(bad_face.wrapped):
               sew.Add(f.wrapped)
       for tf in tri_faces:
           sew.Add(tf)
       sew.Perform()
       candidate = as_solid(sew.SewedShape())
       if BRepCheck_Analyzer(candidate.wrapped).IsValid():
           healed = candidate
           break
   if healed is None:
       raise RuntimeError("triangulated patch never closed — move to option 4")
   ```

   扫描一遍缝合容差，而不是押注某一个值——哪个容差能闭合缺口取决于网格化出来的粗细程度，
   不值得事先预测。照常用体积/bbox 检查验证，但对本选项放宽标准：量级约为坏面自身面积
   乘以网格化挠度的偏差，在这里是预期且可接受的，而不是像选项 1-2 那样属于红旗。
4. **丢弃 + 宽容差缝合。** 当 wire 本身是坏的（上述选项都失败），彻底删除该面，
   并用**大于狭缝面宽度的容差**缝合相邻面（例如 0.5 mm 的狭缝面用 0.6 mm），
   然后用 `ShapeFix_Solid` 为壳定向：

   ```python
   from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing
   sew = BRepBuilderAPI_Sewing(0.6)          # tol > sliver width
   for f in part.faces():
       if not f.wrapped.IsSame(bad_face.wrapped):
           sew.Add(f.wrapped)
   sew.Perform()
   healed = as_solid(sew.SewedShape())        # sewn result is a Shell; as_solid orients it
   ```

5. **补片 + 小容差缝合。** 在一个*宽*的狭缝面（约 2-3 mm）上，丢弃+缝合会变成非流形
   （大容差把本不该相接的面焊在了一起）。取而代之，用一个填充面填满狭缝面的边界 wire，
   再以小容差重新缝合（按顺序执行选项 2 的两段代码）。
6. **把它切掉。** 当狭缝面内生于几何（两条近似重合圆弧之间的一条弯曲带）时，内存内的
   修补只会*假 heal*——闸门在导出往返之后再次失败。物理移除该区域：用一个包住该狭缝面的
   薄盒做布尔减。这会改变相当于狭缝面自身（接近零）体积的几何，这是最后的手段。

### 第 5 级 —— 仅网格闸门失败（B-rep 有效，网格检查 FAIL）

一个 BRepCheck 有效的导入仍可能在一个近乎零面积的**不可网格化**面上失败（常见于退化的
BSpline）：网格化后的边界合不上。丢弃那个面（以及任何相邻的不可定向狭缝面），缝合，
并用 `ShapeFix_Solid` 定向——机制与第 4 级相同，只是由网格类原因触发而不是 BRepCheck。
一个只在导出闸门上失败的零面积*圆环面*残留，也用同样的方式 heal。

**顶点偏移**失败是另一种纯网格情形：惹事的面并非不可网格化，而是*补错了位*——
一次先前的修复（一次狭缝面缝合、一次靠容差糊过去的补片）让它的边界在拓扑上闭合，
但落点偏离它自己的 BREP 顶点不到一毫米，因此它对 BRepCheck 甚至对开边计数都读作闭合，
而一个严格的网格合理性检查仍会拒绝它。`locate_gate_defects()` 给出该顶点的确切坐标。
不要丢弃这个面——这种不匹配是补丁质量问题，不是不可网格化问题（选项 4 的丢弃并缝合
在这里是错误的工具）：对这个确切的面，用比留下此状态的那次修复所用容差更紧的容差重新
补片（第 4 级选项 2 或 3）或以小容差重新缝合（选项 5），然后用导出闸门重新验证。

一个**细化后未三角化的面**（`locate_gate_defects()` 返回的
`mesh_refined_untriangulated_face`）同样是容差敏感的面质量问题：基础网格可能掩盖它，
但更细的下游网格化不会。把被报告的面当作脆弱的狭缝面或低质量补丁处理。优先用第 4 级
选项 2/3 沿同一边界重新补片，或以更紧、受控的容差重新缝合那个局部面，之后才动用破坏性的
丢弃并缝合。然后用导出闸门验证，因为该失败可能只在 STEP 往返和更细网格化之后才出现。

---

### 针对已诊断网格尖点的显式内部弦分割

当闸门把一处粗糙网格自相交定位到某一个原本有效的平面/解析面上时，一条内部接缝可以在
不移动材料的情况下改变网格化结果。在你自己的 `execute()` 代码中使用注入的
`split_face_chord`；这是一个显式的修复原语，不是自动修补器。先诊断并选定面/弦，
并保存一个回滚快照。

```python
# Example coordinates for a centered 20 x 30 x 10 block; use the diagnosed face
# and measured boundary points on the actual part.
top = select_faces(part, kind="plane", direction=(0, 0, 1))[0]
repaired = split_face_chord(part, top, (-10, 0, 5), (10, 0, 5))
print(part.volume, repaired.volume, len(part.faces()), len(repaired.faces()))
show(repaired, "repair_candidate")
```

该辅助函数包装了 `BRepFeat_SplitShape`，要求边界端点距该面在 1e-7 mm 以内，检查整条
直线弦是否始终留在面内（不穿过孔），并拒绝超过 1e-9 相对值的体积漂移、拓扑丢失或未通过
有效性闸门。一条直线弦通常留下的仍是曲面；请改用真正的直线母线，或选择阶梯的其他级别。
它返回一个新的 Solid，并且绝不注册、入库或显示它。调用
`diff_step(old="part", new="repair_candidate")`，检查新的接缝和体积，然后用导出闸门
验证写出的 STEP（Step 2）。一次成功的分割本身并不能证明被诊断的网格缺陷已被修复。

---

## Step 2 —— 用导出闸门验证每一次修补

- **导出闸门是权威的。** 内存中的修补可能是假的：对活动形状 `validate()` 通过，
  但写入并重新导入的 STEP 却失败。务必 `export()` 到一个一次性路径并读取它的闸门判定；
  在一个巨大的形状上，`validate()` 自己的网格检查可能返回 `mesh_check: "skipped"`
  （太大，即使在进程外也无法缝合）并带一条 “not verified” 警告，因此
  把它的 PASS 当作筛查，而不是判定。
- **修补不得改变几何——除非它本就被设计成不改变。** 前后对比 `volume` 和包围盒：
  对大多数级别而言，可接受的偏差是缺陷的量级（狭缝面那接近零的体积），绝不能是某个特征的
  量级；一次增益或损失了真实体积的修补，是拿另一个零件替换掉了你的零件。第 4 级选项 1 是
  刻意的例外——它从该面自己已有的 wire 重建这个面，所以体积/拓扑/bbox *本应*返回完全相同
  的值；在那里，`show()` 的 “shape was rebound but volume/topology/bbox unchanged” 警告
  是预期内的，并不意味着修补失败，因此判断该选项要看导出闸门现在是否通过，
  而不是看是否有数值发生了变化。对每一个其他级别，同一条警告确实意味着这次尝试什么都没改
  ——只是一次重新包装，而非一次修复——所以原缺陷依然在那里，尽管没有抛出错误；
  转到下一级，而不是信任它。
- **绝不在无效实体上继续迭代。** 如果某级的尝试未通过闸门，在尝试下一级之前先
  `restore_snapshot()` 回到尝试前的状态——叠加失败的修复会相互放大。
- 在每个诊断级别之前 `save_snapshot()`。当候选对象打算成为一份持久的 STEP 保底文件时，
  优先用 `bank_candidate()`，这样一次失败的闸门既不能覆盖那份保底，也不会产生误导性的快照。

---

## Step 3 —— 编辑无效导入：先 heal，再编辑

当任务是*修改*一个导入件、而它的 STEP 已经无效时，不要把 heal 和编辑交错进行：

1. 导入、`validate()`，如果 FAIL，**先**跑本技能的阶梯。
2. 调用 `bank_candidate()` 并设 `snapshot_name="valid_baseline"`；只有当写入并重新导入的
   闸门通过时，它才会把 heal 后的导入提升到真正的输出路径并保存快照。从这一刻起，
   无论后来发生什么，磁盘上都存在一个有效的产物。
3. 然后在 heal 后的基线上执行所请求的编辑，照例每一步之后重新校验；只在 PASS 时重新导出。

如果一次重型 heal（对大型导入做大规模 ShapeFix 或布尔）超出 `execute()` 的超时，
把那一个操作作为独立脚本通过 shell 运行，然后用 `import_cad_file()` 把结果导入回来——
与重型构建相同的模式。

---

## Step 4 —— 一开始就不要引入缺陷

大多数自造的闸门失败都出自下面这些构造之一；修构造，而不是修尸体：

- **完全重合的面不会 fuse。** 一个 union，其面与基体的面共面（一个底面与特征底面齐平的
  方块、一个顶在同一半径凸轮段上的凸台、一个牙底正好落在孔壁上的螺纹），可能通过
  `validate()` 却以非流形或开边在导出闸门上 FAIL。让它们互相穿入：把新增特征埋进基体
  1-2 mm，把轮廓做大 2-3 mm，或者越出边界再用一次平面切割修平。
- **当一个特征既可以做成加法也可以做成减法时，优先做减法。** 通过*在既有边界上 union 新
  材料*来抬升/移动一个面，会直接撞上上面的重合面陷阱——新材料必须与已有的东西严丝合缝地
  融合。用*切掉材料*达到同样可见的结果（例如把一个面的移动当作加深一个内部台阶/台肩，
  而不是添加一个外部凸台），只需要干净地移除材料，没有容易做错的齐平融合边界。
  当规范在加法解读和减法解读之间确实含糊时，减法那个是更安全的默认。
- **相切会留下开边。** 一个孔与同轴轮毂壁相切、一个凸台轻擦圆环面圆角——把位置挪动
  约 0.3 mm，或者让凸台与相邻的直圆柱同轴延长，使相交变得干净。
- **阵列特征必须融合成一个实体。** 如果 fuse 一片翼/肋阵列之后留下两个不相交的实体，
  把每个特征的底部埋入 1-2 mm 使其互相穿入。
- 每次布尔之后 `measure()`，确认面数发生变化且体积朝正确方向移动——
  一次静默失败的布尔就是明天的闸门失败。
