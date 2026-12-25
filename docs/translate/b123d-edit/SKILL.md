---
name: b123d-edit
description: 显式修改现有 build123d CAD 模型或脚本（参数、孔、凸台、间隙与配合），并使用 build123d-mcp 验证几何变化量与导出闸门有效性。
---

# 编辑现有 build123d 几何体（b123d-edit）

当任务是修改现有的 build123d 模型或脚本时，使用本技能（skill）：
"把这个支架加高 5 mm""把孔向内移动""添加一个沉孔"
"删掉这条筋""让它与这个配合件适配"，或"修复代码，使预期的
修改保持参数化"。

目标不是雕刻出最终的 B-rep。目标是做出保留设计意图的、显式且
可评审的代码修改，然后证明修改后的模型有效，并且预期的变化量
确实发生。

## 步骤 0 - 建立基线

在编辑之前，先记录当前存在的状态。

1. 读取源脚本，或用 `script()` 恢复会话中的代码。
2. 用 `execute()` 在 MCP 会话中运行当前模型。
3. 用 `show(part, "baseline")` 或有意义的名称注册待编辑目标。
4. 采集数值证据：

   ```python
   print(measure(part))
   ```

5. 对已注册的基线运行 MCP `validate()` 工具。若任务的交付物是导出的 STEP，
   则调用 `bank_candidate()` 并指定真实输出路径和 `snapshot_name="valid_baseline"`。
   它会先私有写入，运行"写入并重新导入"闸门，仅在 PASS 时才同时提升
   该文件与快照。对于其他 CAD 格式，把未改动的基线导出到一个安全的
   一次性路径，并读取导出闸门结果。对于仅脚本的工作，成功的重新构建
   加上 `validate()` 即为基线证明，除非任务之后还需要导出文件。
6. 如果基线未通过相应证明（仅脚本的工作用 `validate()`；导出实体的工作
   用 `validate()` 加一次性导出闸门），停止并切换到 `build123d://skill/repair`。
   在修复后的基线通过同一项证明之前，唯一允许的几何变更操作是最小限度的
   基线修补。基线仍然无效时，不要移动、切除、加长、删除或替换所请求的
   目标特征。除非所请求的修改本身就是修复，否则不要把特征编辑与几何
   修复混在一起。
7. 基线通过相应证明后，若 `bank_candidate()` 尚未保存快照，则保存一个
   快照，例如 `save_snapshot("valid_baseline")`。此后才能开始所请求的
   特征或参数编辑。

基于文件的工作要把唯一真实来源保留在 Python 文件中。MCP
会话是验证场，不是这次修改的唯一副本。

## 步骤 1 - 把需求翻译为代码意图

修改代码之前先给编辑分类：

- **参数编辑**：尺寸、半径、偏移、厚度、数量或角度。
  优先修改命名参数，而不是替换深埋在几何内部的字面量。
- **特征编辑**：添加/删除/移动孔、凸台、筋、凹槽、圆角、倒角、
  沉孔或阵列。优先编辑该特征的构造代码块。
- **装配 / 关联上下文编辑**：相对另一个零件移动或调整某个零件的尺寸。
  用 MCP `compare()` 工具配合 `kind="fit"` 或 `kind="align"` 和命名
  对象来验证配合。在 `execute()` 内部，底层 Python 辅助函数
  `clearance(a, b)` 和 `align_check(a, b)` 仍可用于代码中的分支判断。
- **有效性编辑**：修改构造方式，使输出保持流形。
  `validate()`、`locate_gate_defects()`、`find_bored_bosses()`、
  `repair_advice()` 和修复技能仅用于诊断与模式参考。
  加长任何带内孔的凸台之前，`find_bored_bosses()` 很有用：它会报告
  候选内孔轴线、端面盖、分裂端面和构造警告。当预期修改比较通用
  但对拓扑敏感时，`repair_advice()` 特别有用，例如延长带内孔的凸台、
  移动环形台阶，或修复布尔运算后导出往返产生的狭碎片。

如果所请求的修改含糊不清，先追问缺失的设计意图再动手猜测：以哪个
面为基准、哪一组孔阵列、哪个配合间隙，或应保持哪个尺寸不变。

## 步骤 2 - 找到该改的代码

修改拥有该特征的最高层级表达式。

理想的目标：

- 脚本顶部的命名参数
- 辅助函数，例如 `make_plate(width, height, thickness)`
- 单个特征代码块，例如创建螺栓阵列的循环
- 单个变换，例如用于移动子零件的 `Location((x, y, z))`

应当避免：

- 修改生成的 STEP/STL 输出而不是源代码
- 用一次性的导入实体替换参数化特征
- 针对所请求的设计改动而动用大范围的 OCP healing
- 为了让闸门通过而改动无关的尺寸

借助 `measure()` 的面清单、`find_holes()`、`find_hole_patterns()`、
`find_bosses()`、`find_bored_bosses()` 和 `find_countersinks()` 在代码中
定位该特征。对于空间性修改，先带标签渲染，或使用
`render_view(highlights=...)` 确认面/边索引，再修改构造。

对于导入的 B-rep，先调用 `inspect_features(target="part")` 得到紧凑清单，
再展开可能的特征族 `families="holes,bosses,fillets"`。记录和所选面描述符
使用导入模型的坐标系。以 `name="part"` 导入会把确切注册的对象绑定为
`execute()` 内的 `part`。响应中会显示 `execute_name`，或在命名冲突时
给出 `get_object("part")` 备选访问方式。用 `show(candidate, "part")`
注册的修复/编辑结果会把 `part` 重新绑定到该结果；快照恢复同样会
重新绑定已注册对象。

用 `feature_ids="holes:12@<digest>"` 请求描述符；把返回的面字典/列表
粘贴进 `execute()` 中的 `select_faces(part, faces=...)`。这会按解析几何
返回活跃的 `ShapeList` 面，而不依赖 STEP 索引。每个描述符必须唯一
匹配，否则抛出清晰的错误。关键字过滤会返回全部匹配项，例如
`select_faces(part, kind="cylinder", radius=4)`。默认长度容差为
max(1e-5 mm, bbox diagonal * 1e-7)，面积容差为 max(1e-5 mm², face area * 1e-7)，
方向/角度容差固定为 1e-5。`tol` 以 mm 为单位覆盖长度容差；此时面积容差为
2*sqrt(face area)*tol + tol²（mm²）。它绝不会放宽方向检查。圆锥的
`radius` 是曲面参数坐标系中的参考半径；圆环的 `radius` 是管半径。
描述符列表必须非空且解析为互不相同的面，且不能与关键字过滤混用。
变量被重新赋值时会告警，直到用 `show` 注册为止；注册会保留无关的
用户变量，并在拒绝绑定时报告 `get_object(name)` 作为访问路径。
ID 描述的是当前的 STEP 字节：改动几何之后要重新 inspect。
识别结果为空并不意味着可以拿附近的特征来顶替。要对照需求核查轴线、
位置和起始尺寸，并显式确认配合界面。

对于只有一层圆柱壁的普通通孔，使用
`edit_feature(feature_id="holes:12@<digest>", diameter=8, object_name="part",
protected_refs='["holes:13@<digest>"]')`。它会检查预测的材料变化、
所有其他孔和包络，并拒绝有依赖关系的孔堆叠或面不匹配。
对于其他特征，使用下述手动工作流，并用 `diff_step` 验证。

## 步骤 3 - 只做一次显式修改

做一次小的源代码修改，然后运行完整模型。

参数编辑：

```python
# Before
plate_thickness = 6.0

# After
plate_thickness = 8.0
```

移动特征时，保持几何关系清晰可见：

```python
hole_offset_x = old_hole_offset_x - 2.5
holes = [Pos(x, y) * Circle(hole_radius) for x, y in hole_centers]
```

配合修改时，为间隙和目标命名：

```python
target_clearance = 0.4
pin_radius = bore_radius - target_clearance / 2
```

不要叠加多个凭猜测做出的修改。如果第一次修改失败，先恢复快照或
回退该处源代码改动，再尝试下一种方案。

## 步骤 4 - 证明变化量

每次修改后，同时验证有效性与意图。

使用这个最小验证循环：

```python
show(part, "edited")
print(measure(part))
```

然后运行 MCP `validate("edited")` 工具。对于交接或最终 STEP 输出，运行
`bank_candidate("edited.step", object_name="edited", snapshot_name="final")`，
使写入的 STEP 只在通过其闸门后才替换安全兜底版本。诊断性写入或
非 STEP 格式使用 `export()`。

然后选择与本次修改匹配的证据：

- 包络变化：对比 `measure()["bbox"]`
- 体积变化：对比 `measure()["volume"]`
- 孔变化：运行 `find_holes()` 或 `find_hole_patterns()`
- 沉孔变化：运行 `find_countersinks()`
- 配合变化：运行 `compare(a="a", b="b", kind="fit")` 或
  `compare(a="a", b="b", kind="align", axis="Z", mode="flush")`
- 源代码级修改可能很脆弱：运行 `design_audit()`
- 形状本应与基线保持一致：运行
  `diff_step(old="before", new="edited")`

对于导入的 B-rep，使用 `diff_step(old="baseline", new="edited", render=True)`
检查被适配、被孤立和新增的特征，以及无归属的解析面变化。显式验证
所要求的尺寸和受保护界面；diff 的解析描述符并不能证明每条修剪轮廓
都未改变。在需要之处仍要保留有效性/导出闸门和精确的材料检查。

对于从 3MF 导入或由网格数据重建的网格衍生实体，在循环中加入
以下检查：

- 编辑之前记录基线实体数量和闸门结果。分面输入可能包含继承的接缝或
  近乎重合的壳体，它们只有在布尔运算迫使 OCC 重建拓扑时才会分离。
- 不要把切割体的边界恰好放在被移动的面上。将其向开放空间延伸一小段
  与模型尺度相称的距离，然后验证结果中不含零厚度碎片。把 `0.05 mm`
  当作观测到的示例，而非通用容差。
- 每次布尔运算后断言预期的实体数量。如果出现非预期的微观间隙，
  先诊断，再考虑带容差的融合；任何融合容差都应取自实测间隙，
  并在事后验证受保护尺寸。
- 解析识别器在分面圆柱上返回零是合理结果。在把空的 `find_holes()` 或
  `find_bosses()` 结果解读为特征不存在之前，先确认这些面是否为解析面。
- 在不干净的输入上，网格布尔运算和前后交集可能不稳定。要交叉核对
  结果的直接尺寸、实体数量和配合属性。对于受分面噪声影响的碰撞测试，
  应与未改动的对照组比较，并扫描一个小裕量，而不是轻信某个绝对
  重叠体积值。

`bank_candidate()` 内部的闸门是最终裁决，因为它检查已写入并重新
导入的 STEP，且失败时不会覆盖已有的正确输出。内存中通过
`validate()` 有用，但不是最终验收证明。如果编辑后的形状未通过该
闸门，在临时即兴动 OCP 手术之前先调用 `repair_advice(error_text=..., goal=...)`。
把返回的方案当作可见 `execute()` 实现的检查清单，而不是进行不透明
B-rep 变形的许可。

## 步骤 5 - 保留回归证据

收尾之前，报告：

- 修改了哪个源代码位置
- 保留了哪条设计意图
- 修改前后的尺寸或特征记录
- 验证/导出结果
- 任何已知的取舍或未经确认的需求

如果某次改动修复了缺陷，且仓库有测试框架，就补一个针对性测试或
小型复现脚本。测试应断言用户可见的几何或闸门结果，而不只是
脚本能跑通。

## 常用编辑模式

### 改变尺寸但不动参考面

增加厚度或高度时，先决定哪个面保持不动。对于底面留在 Z=0 的零件，
平移实体或草图原点，使新增材料只向上增长。

```python
height = 18.0
part = Pos(0, 0, height / 2) * Box(width, depth, height)
```

### 移动孔阵列

保持阵列生成逻辑不变，只修改其中心/间距。

```python
pattern_center = (new_x, new_y)
hole_centers = [
    (pattern_center[0] + dx, pattern_center[1] + dy)
    for dx, dy in offsets
]
```

用 `find_hole_patterns()` 或打印排序后的孔位置来验证。

### 添加间隙

把间隙建成命名参数。不要把它藏在半径字面量里。

```python
clearance_diametral = 0.5
bore_radius = shaft_radius + clearance_diametral / 2
```

用 `compare(a="shaft", b="bore_part", kind="fit")` 或实测剖面来验证。

### 删除特征

优先删除该特征的构造代码块，而不是用补偿布尔把材料加回来。
如果必须修补被删除的切割，先证明最终的面和体积符合预期设计，
再对结果走导出闸门。

对于导入模型的圆角或倒角去除，当这些圆滑面是显式的解析曲面片时，
把该工作当作去特征处理。精确识别圆环面、圆锥面或小型过渡面，
删除这些面，让相邻的圆柱面/平面延伸或合并。面数更少/更干净的
有效去特征结果，通常优于留下额外圆柱带或接缝面的保拓扑切割体。
只有在写入式导出闸门通过、且变化量证明显示被删材料局限于所请求的
圆角/倒角之后，才接受该去特征结果。

### 局部移动一组导入面

当没有可编辑的源特征、且大范围切割会破坏其他过渡面或封闭内腔时
使用此法。这些辅助函数是 `execute()` 内的显式操作，不是自动编辑
工具。先建立有效基线。

1. 调用 `inspect_features("part", families="bosses,fillets")`，然后按所选的
   内容绑定特征 ID 请求面描述符。核对起始高度、轴线和圆角半径。
2. 把返回的端面盖及其顶部圆角的面数组拷入 `execute()` 内的
   `cap_descriptors` 和 `top_blend_descriptors`。用这些描述符进行选择；
   不要用更宽泛的关键字过滤替代：


   ```python
   cap = select_faces(part, faces=cap_descriptors)
   top_blend = select_faces(part, faces=top_blend_descriptors)
   assert len(cap) == 1 and len(top_blend) == 1
   edited = translate_faces(part, cap + top_blend, (0, 0, -5))
   ```

3. 用 `show(edited, "candidate")` 注册一个待评审候选；调用
   `diff_step(old="part", new="candidate")`，验证预期的凸台高度、保留的
   R3 过渡面以及未改变的内腔/特征。接受该变化量后，调用
   `show(edited, "part")`，然后通过写入式闸门 bank/export。

`translate_faces` 保留被刚性移动的曲面片，并延伸/修剪相邻的
平面/圆柱面。相切的过渡面要与移动的壁/端面盖一起选中；凹槽壁
及其两个转角圆角可以一起移动而不改变半径。
`offset_faces(part, selected, 2)` 则施加沿法向朝外的偏移（例如
圆柱壁会改变半径）。两者都返回经过闸门检查的新 Solid，不注册
任何东西，并且保留输入不变。它们会拒绝不支持的邻接面/连接曲线、
面塌缩、相切偏移传播和自相交。当圆锥、球或圆环邻接面未改变的
支撑曲面无法容纳平移后的边界时，也会被拒绝。当显式局部操作被
拒绝时，恢复基线并修改源构造；不要接受附带产生的改动。

### 拓扑敏感编辑

对于常产生开口壳体、重复内部面或分离实体的修改，在尝试各种
变体之前先向 MCP 请求方案：

```text
repair_advice(
  error_text="<validate/export failure text>",
  goal="lengthen the flanged boss and its through bore by 8mm",
  context="<locate_gate_defects or diff_step(old='before', new='candidate') notes>"
)
```

典型匹配项包括：分裂端面的带孔凸台延长、导出往返产生的狭碎片清理、
网格易碎面的重新修补，以及自接触布尔的重新设计。返回结果应用于
指导 `execute()` 中显式的 build123d/OCP 代码。

延长带孔凸台之前，先在基线上运行 `find_bored_bosses()`。如果它报告
`is_split_cap=true` 或多个 `cap_faces`，不要拉伸单个端面盖：从实测的内孔
轴线和开口平面构造完整的延长套筒/轮廓，然后连续重新切出贯穿新旧
材料的内孔。拒绝那些填死内孔、产生第二段孔段或留下多于一个实体的
候选。

### 保持可编辑性

如果所请求的修改迫使大量联动的数值改动，把它们提升为命名参数和
派生表达式。当模型将来可能再次修改时，运行 `design_audit()`。
