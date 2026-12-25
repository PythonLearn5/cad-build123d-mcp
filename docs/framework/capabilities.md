# 能力清单（framework / capabilities）

> 取证版本：`build123d-mcp 0.3.94.dev0`
> 数据来源：直接内省 `src/build123d_mcp/server.py`（`mcp.list_tools()` / `list_resources()` / `list_prompts()`），
> 并用运行中的 Streamable HTTP 服务 `tools/list` 复核，两者逐项一致。
> 复现方法见文末[附录](#附录如何自己复核这些数字)。

本文按分类逐个说明服务器对外的全部能力：**工具（tools）**、**技能（skills）**、
**资源（resources）**、**提示词（prompts）**，以及控制它们可见性的开关。

---

## 1. 总览

| 能力面 | 代码内数量 | 默认对外暴露 | 说明 |
| --- | ---: | ---: | --- |
| 工具 tool | 49（+2 实验） | **47** | 未配 `--library` 时 `search_library`、`load_part` 自动隐藏 |
| 资源 resource | 11 | 11 | 速查表 / 手册 / 技能正文 / 会话状态 |
| 提示词 prompt | 1 | 1 | `start-cad-session` |
| 技能 SKILL.md | 4 | — | 既可当资源读，也可用 `install_skill` 落盘到项目 |

一句话定位：**这是一个有状态的 CAD 建模会话服务器**，而不是「把 build123d 函数逐个包成 RPC」的集合。
所有几何都活在服务端一个持久 session 里，靠 `execute()` 增量推进，靠度量类工具逐步确认。

按副作用分级（MCP 标准 tool annotations，客户端据此决定是否弹确认）：

| 级别 | 数量 | 语义 |
| --- | ---: | --- |
| `_READ_ONLY` | 35 | 不改会话状态，可随意调用 |
| `_MUTATING` | 7 | 改会话状态，但可恢复 |
| `_IDEMPOTENT` | 5 | 重复调用结果一致 |
| `_DESTRUCTIVE` | 2 | `reset`、`destroy_session` |

---

## 2. 工具分类详解

### 2.1 入口与自检

回答「我连上了吗、版本对不对、该怎么做」。

| 工具 | 级别 | 入参 | 用途 |
| --- | --- | --- | --- |
| `workflow_hints` | READ_ONLY | — | 返回这套工具的使用指引。**新会话第一个调用它**，不确定该用哪个工具时也调它 |
| `version` | READ_ONLY | — | 服务器版本 + 关键依赖（build123d、build123d-drafting-helpers）+ `execute()` 内可导入的伴生包（bd_warehouse、augura）。用于确认没连到旧安装 |
| `health_check` | READ_ONLY | — | 用一个极小 shape 实测四条链路：PNG 渲染（VTK）、SVG 渲染（build123d HLR）、STEP 导出、STL 导出，返回逐能力 ok/error。怀疑依赖缺失时在会话开头跑 |
| `list_sessions` | READ_ONLY | — | 运维向：当前进程持有几个 CAD 会话、配置上限、各自空闲多久。句柄是机密，永不返回。stdio 下恒为 1，只在 HTTP 模式有意义 |

### 2.2 会话执行（几何的产生方式）

| 工具 | 级别 | 入参 | 用途 |
| --- | --- | --- | --- |
| `execute` | MUTATING | `code` | **核心入口**。在持久 session 里跑 build123d Python。用 `show(shape, "name")` 注册命名对象，它会立刻打印体积和面数，确认 shape 非空。报错自带修复提示；导入和命名注册会自动绑定安全名，不覆盖 builtins |
| `execute_file` | MUTATING | `path`, `result_name`, `snapshot` | 执行一个规范的 build123d `.py` 文件，在**干净 namespace** 中跑并原子提升结果。语法/运行错误、超时、没产出 shape、没产出 `result_name` 时，自动回滚到之前活动的模型。文件里给 `result` 赋值或调 `show()` |
| `script` | READ_ONLY | `save_to` | 把本会话所有成功执行过的代码块拼成一份完整脚本（缺则补 `from build123d import *`）。用于把交互式建模沉淀成可复现文件 |
| `last_error` | READ_ONLY | — | 上次 `execute()` 失败的细节：异常类型、消息、行号、失败行前后 5 行摘录。**报错后立刻调它**比重新读提交的代码快 |
| `session_state` | READ_ONLY | — | 结构化快照：current_shape 指标、全部命名对象（取代了原 `list_objects`）、快照名列表、Python namespace 变量摘要。`reset`/`restore` 之后或多步建模中用来「我手上现在有什么」 |

### 2.3 会话生命周期（破坏性）

| 工具 | 级别 | 入参 | 用途 |
| --- | --- | --- | --- |
| `reset` | DESTRUCTIVE | — | 清空当前会话到空状态，**含所有快照** |
| `destroy_session` | DESTRUCTIVE | — | 关闭本客户端的 CAD 会话，丢弃 namespace/对象/快照并释放 worker 子进程；下次调用透明地用同一句柄起新会话。彻底弃坑才用它，只想清几何用 `reset`。仅 HTTP + 会话句柄模式下有意义 |

### 2.4 检查点与成果固化

| 工具 | 级别 | 入参 | 用途 |
| --- | --- | --- | --- |
| `save_snapshot` | IDEMPOTENT | `name` | 保存几何状态命名检查点（current_shape + `show()` 注册表）。**不保存 Python 变量区**。做危险实验前先存 |
| `restore_snapshot` | IDEMPOTENT | `name` | 回到某个快照：重新绑定注册对象、移除已不存在的绑定；其他 Python 变量/import 仍在作用域，旧 shape 的别名不会被改写 |
| `bank_candidate` | IDEMPOTENT | `filename`, `object_name`, `snapshot_name` | **安全产出的原子提升**：先写私有同名临时文件，对「已写出并重新导入的 STEP」跑权威门控，全 PASS 才替换 `filename`；FAIL 或未检的 mesh 门则删除候选、保留原有产物。传了 `snapshot_name` 时只在提升成功后存快照 |
| `export` | IDEMPOTENT | `filename`, `format`, `object_name` | 导出。`format` 支持 `step/stl/3mf/dxf/svg`，可逗号组合（`'step,stl'`）。3D 实体 → step/stl/3mf；2D（Sketch 与 build123d.drafting 组装的带标注图）→ dxf/svg。3mf 是面向切片软件的最小核心规格网格导出，要给 CAD 互操作请用 step |
| `import_cad_file` | MUTATING | `path`, `name` | 导入 STEP/STL/3MF 为命名对象，同时成为 current_shape。多对象 3MF 会注册聚合体 `name` 加成员 `name_1`、`name_2`…，结果含逐成员拓扑摘要 |

### 2.5 度量与验证（用数字确认，而不是靠看图）

| 工具 | 级别 | 入参 | 用途 |
| --- | --- | --- | --- |
| `measure` | READ_ONLY | `object_name`, `density`, `material` | 最完整的几何摘要：体积、表面积、拓扑（面/边/顶点数、solid 数、`through_openings`=穿通孔亏格、`voids`=内封闭腔）、包围盒及逐轴尺寸与中心、体积质心、6 分量惯性张量、面类型清单（Plane/Cylinder/Cone/Sphere/Torus/BSpline + 面积 + 参数）。给 `density` 或材料预设（steel/stainless/aluminum/6061/brass/copper/titanium/abs/pla/petg/nylon）追加质量并把惯性换算成 g·mm²。**验证几何优先用它而不是渲染**——数字没有歧义 |
| `validate` | READ_ONLY | `object_name` | 导出门控 PASS/FAIL + JSON（`passes_gate`、`n_solids`、`volume`、`is_manifold`、`brep_valid`、`reasons`）。门控对齐严格 CAD/mesh 消费端要求：BRepCheck 良构 + 水密 + 流形 + 体积非零。**准备交付的 shape，export 前必跑** |
| `locate_gate_defects` | READ_ONLY | `object_name` | `validate()` 说「哪里不对」但不说「在哪儿」；本工具带 3D 坐标逐条定位缺陷：`brep_invalid_face`、`open_edge`/`nonmanifold_edge`、若干 mesh 级非流形/未三角化/顶点偏移缺陷，每条附修复提示与 `diagnostic_class`/`repair_family`/`next_step`。进程外有界执行，超大模型返回预算错误而非挂死 |
| `cross_sections` | READ_ONLY | `object_name`, `axis`, `num_slices` | 沿 X/Y/Z 等间距切平面，返回 `{position, area}` 列表。查内腔、壁厚变化、截面轮廓是否符合参考 |
| `compare` | READ_ONLY | `a`, `b`, `kind`, `axis`, `mode`, `format` | 统一对比入口。`kind='fit'`：两个命名对象的空间关系（间隙、分离/接触/包含/干涉、包含关系、重叠体积）；`kind='align'`：沿 `axis` 检查对齐，`mode` = flush/center/clearance。比较 STEP 版本请改用 `diff_step` |
| `diff_step` | READ_ONLY | `old`, `new`, `render` | 用 specify-core 比较两个 STEP 路径或注册对象：适配/孤立/新增特征、度量变化、未变的解析面、未被解释的平面偏移与切向移动；列表有界但给精确计数。`render=True` 另返回差异叠加图（橙=改动、绿=新增、红=删除）。已加载件复用识别结果 |
| `inspect_part` | READ_ONLY | `object_name`, `section_axis`, `section_slices`, `expected` | 一次性的「生成检查点」清单：包围盒、实体/拓扑计数、孔按轴/径/深/底分组、凸台分组、已识别图案及其成员数、截面面积曲线。传 `expected`（从图纸/规格提炼的 JSON，支持 `bbox`、`solid_count`、`holes`/`bosses`/`patterns`、`section_varying`、`tolerance`）即对照判定 |

### 2.6 特征识别（拓扑级）

把 B-rep 翻译成人能说的工程特征，是「读图纸 → 建模 → 核对」链路的关键。

| 工具 | 级别 | 入参 | 用途 |
| --- | --- | --- | --- |
| `find_holes` | READ_ONLY | `object_name` | 识别钻孔：同轴内部圆柱归并为一条记录——钻头 + 沉孔 +  spotface 叠层、键槽分割的孔、被交叉孔打断的孔都只算一次。返回每条的 `axis`（钻孔方向）、`location`（开口点）、`diameter`、`depth`（排除钻尖锥）、`bottom`（是否通） |
| `find_hole_patterns` | READ_ONLY | `object_name` | 识别孔阵：≥3 个等距同规格孔共圆 → `bolt_circle`（圆心、分布圆直径 BCD）；等距共线 → `linear_array`（螺距、方向）。每个孔至多归一个图案 |
| `find_bosses` | READ_ONLY | `object_name` | 识别外部圆柱凸台（含车削件外径，想只要局部凸台请按直径对包络过滤）。返回 `axis`（基部指向自由端）、`location`（自由端点）、`diameter`、`height` |
| `find_bored_bosses` | READ_ONLY | `object_name` | 识别**带孔的**凸台并给出目标选择证据：孔口位置、深入零件的轴、外向轴、孔径孔深、孔口平面盖片、盖片是否被切成多面、构造建议。加长任何带孔凸台**之前**先调它；它只诊断，不证明你选对了目标 |
| `find_countersinks` | READ_ONLY | `object_name` | 识别沉头锥孔（`find_holes` 只会把它报成普通开口）：从钻孔向外扩张到更大开口、且与钻孔同轴的内部圆锥；排除钻尖锥与外缘倒角。返回开口中心、向内轴、大径等 |
| `inspect_features` | READ_ONLY | `target`, `families`, `feature_ids`, `max_features` | 对 STEP 路径或注册对象做特征清单。不带过滤 → 紧凑度量 + 各家族计数与尺寸范围；`families='holes,bosses,fillets'` → 带 id、位置、轴、尺寸的记录（不含原始 face 数组）；`feature_ids` → 调用者坐标系的解析面描述符 + 可执行的 `select_faces(shape, faces=...)` 示例。**它给出的 id（如 `holes:12@<digest>`）是 `edit_feature` 的输入** |
| `resolve` | IDEMPOTENT | `object_name`, `selector`, `label` | 对命名对象求值一个选择器表达式并返回几何描述符，`selector` 是接在对象后的 Python 表达式后缀，如 `.faces().filter_by(Axis.Z).last()`。给 `label` 则存入 `session.geometry_refs[label]` 并出现在 `session_state()` 中。返回 `{label, ref, object, selector, type, geom_type, area/length, center}`，`center` 是实体真实中心（圆弧取圆心） |

### 2.7 网格分析（无拓扑时用）

导入 STL 时没有 B-rep，上一组工具会返回空，改用它俩。

| 工具 | 级别 | 入参 | 用途 |
| --- | --- | --- | --- |
| `mesh_holes` | READ_ONLY | `object_name`, `min_diameter`, `max_diameter`, `slices`, `min_depth`, `tolerance`, `weld` | 沿三轴切片在**网格**上找紧固件孔，返回 `{axis, diameter, location, span, depth, through}`。是 `find_holes()` 的网格对应物—— remix 下载来的模型、需要知道它原有安装孔时的第一选择 |
| `mesh_section` | READ_ONLY | `object_name`, `axis`, `position`, `tolerance`, `weld` | 取网格单个截面平面上的闭合环（最大环优先），返回环点数、中心、尺寸、极值、`enclosed`，并用 `enclosed_passages` 统计奇数嵌套深度的环 = 该高度上穿过材料的通道数；开槽读作 0。对导入的 STL 壳与实体都可用 |

### 2.8 制造性与设计稳健性

| 工具 | 级别 | 入参 | 用途 |
| --- | --- | --- | --- |
| `analyze_printability` | READ_ONLY | `object_name`, `support_angle`, `nozzle`, `min_perimeters`, `build_volume`, `bed_tol`, `min_feature` | 用 augura 做 B-rep 精确的 FDM 可打印性分析：悬垂、流形/水密、倾倒风险、brim/raft 需求、最小竖直特征（→ 最大层高）、薄壁；可选按声明的成型体积（`'256 256 256'`）检查是否放得下。输出纯文本摘要 + 逐条发现（kind/severity/message/面积位置）的 JSON |
| `design_audit` | READ_ONLY | `epsilon`, `max_params` | 把会话程序当**设计**而非单个 shape 来审计：从 `script()` 组装出的代码里提取顶层数值参数（Θ），在硬边界子进程中逐个 ±epsilon（默认 ±10%）扰动重建并跑有效性门，**绝不改动 live session**。返回 `{parameters, baseline, audit[], summary{robust,brittle,inconclusive}}`；`brittle` 就是「几何有效但设计不可编辑」的薄壁/坐标硬编码失败模式。若找不到命名参数，说明常量都内联在表达式里，会提示你先提取参数块 |

### 2.9 编辑与修复

| 工具 | 级别 | 入参 | 用途 |
| --- | --- | --- | --- |
| `edit_feature` | MUTATING | `feature_id`, `diameter`, `object_name`, `result_name`, `protected_refs` | **事务式**改一个 `inspect_features` 识别出的普通圆柱通孔（如 `holes:12@<digest>`）。会重新解析当前 STEP 字节，拒绝无法解析的 id 或 live-face 描述符不匹配，拒绝有依赖关系的孔几何，并在登记结果前校验预测的环形体积、其余所有孔与包络。`protected_refs` 传当前 shape 上受保护特征 id 的 JSON 列表 |
| `repair_hints` | READ_ONLY | `error_text` | 针对错误文本给短平快的定点建议：常见 build123d 失误与门控失败（Location 语法、漏 `.part`、CadQuery 习惯写法、被拦的导入、退化布尔结果、圆角边选择、B-rep 缺陷、mesh 非流形/开口边…）。把 `execute()`/`last_error()`/`validate()`/`export()` 的完整文本传进来 |
| `repair_advice` | READ_ONLY | `error_text`, `goal`, `context` | 比 `repair_hints` 更重：输出**有序方案**（代码模式名、验收判据、停止条件），由你在 `execute()` 里显式实现。把完整的 `validate()`/`export()`/`last_error()` 文本作 `error_text`、想做的改动作 `goal`、`locate_gate_defects()`/`diff_step()` 的补充证据作 `context` |

### 2.10 渲染与看图

| 工具 | 级别 | 入参 | 用途 |
| --- | --- | --- | --- |
| `render_view` | READ_ONLY | `direction`, `objects`, `quality`, `clip_plane`, `clip_at`, `azimuth`, `elevation`, `save_to`, `format`, `label_objects`, `highlights`, `colors`, `mode` | 渲染并自动判定 3D/2D：实体走 VTK，平面图纸走 2D 管线。**渲染只能确认外观，不能确认几何**（数值核对用 `measure`）。`direction` = top/bottom/front/rear/side/left/right/iso；`quality` = preview/standard/high，standard/high 超时会自发降级重试一次为 coarse preview；`clip_plane` = x/y/z；`format` = png/svg/dxf/both；`label_objects`/`highlights`/`colors` 控制 PNG 标注与配色；`mode` = auto/2d/3d |
| `prepare_drawing` | READ_ONLY | `image_path`, `output_dir`, `max_regions`, `padding` | 把光栅工程图**预处理成可高效查看的材料**：检出显著区域，输出一张带标签总览 + 若干可读 PNG 局部图，并返回各自像素包围盒与路径。区域 id 只作布局证据——**不做 OCR、不做特征识别、不解读线条、不推断尺寸、不描几何**。开头调一次，代替反复手写 shell/PIL 裁剪脚本 |
| `crop_drawing` | READ_ONLY | `image_path`, `bbox_px`, `output_path`, `scale`, `autocontrast` | 把模型指定的一块原图区域按可用比例存成图。`bbox_px` 是精确的原图 `[x0,y0,x1,y1]`，`scale` 0.25..12；返回保存的 PNG 路径与精确的「裁剪像素 → 原图像素」变换，因此从放大图上读到的坐标仍然可用。**纯机械裁剪**，同样不含识别与推断 |

### 2.11 图纸工具（已废弃，正在迁往 draftwright）

#465：这 6 个仍可调用，但 **0.4.0 起默认关闭、0.5.0 移除**，调用时返回结果会前缀一条迁移公告
（对纯 JSON 返回的三个工具则塞进 `_deprecated` 字段，以免打断 `json.loads()`）。
图纸生成由 draftwright 承担，且可在 `execute()` 里直接 `from draftwright import make_drawing`。
它们同时构成 `--disable-tool-groups drawing` 的整组开关对象。

| 工具 | 级别 | 用途 |
| --- | --- | --- |
| `inspect_drawing` | READ_ONLY | 2D 图纸的结构化包围盒与标注报告。会话模式（默认）看 `annotate()`/`show()` 登记的对象；`svg_path` 模式解析外部 SVG |
| `lint_drawing` | READ_ONLY | 图纸结构质量检查，返回 `{violations:[...]}`：标注值与实测值分歧（轴向调转）、引线（Leader）问题、干涉等 |
| `view_axes` | READ_ONLY | 解析式给出某次 `project_to_viewport` 的「世界轴 → 页面轴」映射与符号（不做实际投影）。**投影渲染之前**先调它，可在图出来之前就抓住俯视图/侧视图的轴调转 |
| `suggest_view_layout` | READ_ONLY | 为多视图工程图自动计算安全的 VIEW_X/VIEW_Y 位置、`look_at`、相机与 up 向量，按第三角投影标准布局排布（含图框） |
| `render_drawing` | READ_ONLY | 用 resvg-py 把已存在的 SVG 光栅化为 PNG 并内联返回。补 `render_view` 之不足：它吃的是沙箱外写出的 SVG（通常由直接调 `ExportSVG` 的小脚本产生） |
| `save_drawing_annotations` | MUTATING | 在 SVG 旁写 `.dims.json` sidecar 保存标签元数据。build123d 把 Text 渲染成填充字形路径而非 `<text>` 元素，成品 SVG 里标签字符串不可恢复，因此需在 `annotate()` 标完后、导出前后调用 |

### 2.12 部件库（无 `--library` 时自动隐藏）

| 工具 | 级别 | 入参 | 用途 |
| --- | --- | --- | --- |
| `search_library` | READ_ONLY | `query` | 在部件库里按关键词匹配 name/description/tags/category（留空返回全部），返回基本信息与**完整参数规格**（类型、默认值、说明） |
| `load_part` | MUTATING | `name`, `params` | 按名载入库中部件进会话，`params` 传 JSON 覆盖参数（如 `'{"od": 8.0, "length": 20.0}'`，未给的用默认）。载入后既是命名对象也是 current_shape |

### 2.13 规格符合性（实验，`--experimental` 才注册）

这两个在源码里是**没有装饰器的裸函数**，仅由 `register_experimental_tools()` 补注册；
作者按 #362 刻意默认关闭——实测数据显示 `conforms: true` 容易被自主 agent 误读成「可以停了」。

| 工具 | 级别 | 入参 | 用途 |
| --- | --- | --- | --- |
| `verify_spec` | READ_ONLY | `spec`, `spec_path`, `object_name` | 对照声明的设计意图规格验证已建实体，回答「建的是不是要的」，与 `validate()`（solid 是否有效）正交。支持 `envelope_mm`、`solid`、`volume_mm3`、`features`（`hole_pattern`/`hole`/`boss`/`countersink`/`material_at_point`/`wall_thickness_at`）、`parameters`、`min_wall_mm`、`targets`。返回分层证据（measured/structural/recognised/unverified）的 `{conformance[], summary{pass,fail,unverified,conforms}}`；`conforms` = 无 FAIL，UNVERIFIED 不计为通过。**不是认证** |
| `suggest_spec` | READ_ONLY | `object_name` | 从当前（或命名）shape 反推出一份起手规格（包围盒与体积给 ±2% 带、参数给 ±10% 带），返回 `{spec, note}`；审完改值再喂给 `verify_spec()`。抓不住绝对位置，也抓不住识别器未覆盖的外观特征（圆角、倒角、凹槽、筋）——那些需手工补 |

---

## 3. 技能（skills）

技能是写死在包里的分步工作流正文（`src/build123d_mcp/skills/<name>/SKILL.md`），
有两条获取路径，用途不同：

1. **读**：作为资源 `build123d://skill/<name>` 直接取回正文，适合本次会话照做；
2. **装**：`install_skill` 把它按 Agent Skills 规范（含 YAML frontmatter）复制进当前项目，
   于是**后续会话**也能自动发现它。

| 技能 | 资源 URI | 正文规模 | 适用任务 |
| --- | --- | ---: | --- |
| `b123d-modeling`（默认） | `build123d://skill/modeling` | 499 行 | 用 build123d 建 3D 零件/装配：从文字描述、技术图纸（图片或 PDF）、尺寸规格或已有 STEP/STL 出发，含规格提取、增量 build/measure/render 验证、主导形（dominant form）修正、导出 |
| `b123d-edit` | `build123d://skill/edit` | 361 行 | **改**已有模型或脚本：「支架加高 5 mm」「孔往里移」「加沉孔」「去掉这根筋」「让它配得上对配件」「把代码修到能出有效实体」，并核对几何增量与导出门 |
| `b123d-repair` | `build123d://skill/repair` | 569 行 | `validate()`/`export()` 报 FAIL 时的诊断与修复流程：写显式的 build123d/OCP 修复代码、配合快照、以导出门为验收，目标水密 + 流形 + BRepCheck 有效 |
| `b123d-drawing` | `build123d://skill/drawing` | 694 行 | 从 build123d 几何出多视图 2D 工程图。**已随 #465 废弃**：`install_skill(skill="drawing")` 仍可装，但图纸生成已迁往 draftwright（draftwright 自己发布技能） |

`install_skill` 入参：`skill`（`modeling`/`edit`/`repair`/`drawing`，默认 `modeling`）、
`target`（`claude`/`dot-agents`/`openhands`，默认 `claude`）、`force`。
它是 MUTATING——会在项目里写文件。

`target="openhands"` 与 `dot-agents` 落盘位置相同（`.agents/skills/`），额外注入 OpenHands 私有的
`triggers:` 关键词表（`OPENHANDS_TRIGGERS`，命中后把技能正文追加进**用户消息**）。
工作区级装配（全部技能）只走 CLI，不注册为 MCP 工具——一次会往用户工作区写很多文件，
不该由模型在会话里自作主张执行。本包不提供任何工作区根说明文件模板：常驻指令归项目所有，
`install-skill` 只写 `.agents/skills/`。

```bash
uv run build123d-mcp install-skill --target openhands --all --workspace <PATH>
```

---

## 4. 资源（resources）

纯文档型能力，按需读，不占常驻 context。

| URI | 名称 | 内容 |
| --- | --- | --- |
| `build123d://quickref` | `build123d_quickref` | build123d 速查表。写建模代码前读一次（`initialize` 返回的 server instructions 也这么要求） |
| `build123d://session` | `build123d_session_state` | 当前会话状态的 JSON 视图（`application/json`，唯一非 text/plain 的资源） |
| `build123d://selectors` | `build123d_selectors_cookbook` | 选择器手册：怎么写 `.faces().filter_by(...)` 这类表达式 |
| `build123d://drafting` | `build123d_drafting_cookbook` | 出图（drafting）手册 |
| `build123d://drafting-api` | `build123d_drafting_api` | drafting API 参考 |
| `build123d://presentation` | `build123d_presentation_cookbook` | 表达/展示类手册 |
| `build123d://bd_warehouse` | `build123d_bd_warehouse` | bd_warehouse 伴生包用法：螺纹、紧固件、齿轮、轴承 |
| `build123d://skill/modeling` | `build123d_modeling_skill` | 见第 3 节 |
| `build123d://skill/edit` | `build123d_edit_skill` | 见第 3 节 |
| `build123d://skill/repair` | `build123d_repair_skill` | 见第 3 节 |
| `build123d://skill/drawing` | `build123d_drawing_skill` | 见第 3 节（已废弃） |

---

## 5. 提示词（prompts）

| 名称 | 用途 |
| --- | --- |
| `start-cad-session` | 用任务描述 + 工作流提醒预热一个新的 CAD 设计会话。客户端侧的「开场模板」，与 `workflow_hints` 工具互补：前者由客户端主动插入，后者由模型自己按需查询 |

---

## 6. 可见性开关

代码注册 49 个，对外暴露多少由 `cli.main()` 里 `configure()` 之后的两个调用决定
（见 `src/build123d_mcp/cli.py` 第 370-377 行）：

| 开关 | 环境变量 | 效果 |
| --- | --- | --- |
| `--library PATH` | `BUILD123D_PART_LIBRARY` | 未设置时摘掉 `search_library` + `load_part`（**−2**）。它们在没有库时只会回一句 “No part library configured”，纯烧 context |
| `--experimental` | `BUILD123D_EXPERIMENTAL` | 追加注册 `verify_spec` + `suggest_spec`（**+2**） |
| `--disable-tool-groups drawing` | `BUILD123D_DISABLE_TOOL_GROUPS` | 摘掉第 2.11 节整组（**−6**）。未知组名只警告不报错 |
| `--tools a,b,c` | `BUILD123D_TOOLS` | 白名单模式：只暴露列出的名字，其余全摘（**−其余全部**）。未知名逐个警告 |

由此得到的暴露数量：

| 配置 | 工具数 |
| --- | ---: |
| 默认 | **47** |
| `--library` | 49 |
| `--experimental` | 49 |
| `--library --experimental` | 51 |
| 默认 + `--disable-tool-groups drawing` | 41 |
| `--tools execute,measure,validate` | 3 |

> 注意 `--tools` 的语义是「从已注册集合里保留」，因此与 `--experimental` 组合时
> 才能把 `verify_spec` 放进白名单。

---

## 7. 推荐的调用回路

服务器在 `initialize` 的 `instructions` 字段里给的就是这套，工具设计也围绕它：

```
execute("from build123d import *")      # 起
  → 小步 execute(...) + show(part, "name")
  → measure()          每做一次布尔运算就确认数字
  → find_holes() / find_hole_patterns() / inspect_part()   与图纸意图比对
  → render_view()      只用于确认外观
  → validate()         export 前必跑；FAIL 则 locate_gate_defects() 定位
  → repair_hints / repair_advice → 回 execute() 显式修
  → save_snapshot()    在做危险实验之前
  → bank_candidate()   确立「安全底线」产物 / 最终交付
  → export()           普通诊断与互换用途的写出
```

三条容易踩空的约定：

1. **`show()` 是 session 内的 Python 函数，不是 MCP 工具**——它只在 `execute()` 的代码里有效；
   工具描述里大量出现的「named object from show()」指的是这个。
2. **数值优先于图像**：`measure`/`validate` 的结论是无歧义的，`render_view` 只证明「看起来对」。
3. **导入的 STL 没有拓扑**：`find_holes` 等一律返回空，请改用 `mesh_holes`/`mesh_section`。

---

## 8. 相关文档

| 文档 | 内容 |
| --- | --- |
| [openhands-prompt-injection.md](openhands-prompt-injection.md) | 在 OpenHands 里注入系统/默认提示词的步骤；含「第 4、5 节的资源与提示词 OpenHands 读不到」的取证 |
| [../adr/0001-worker-ipc-concurrency.md](../adr/0001-worker-ipc-concurrency.md) | 每会话一个 worker 子进程的 IPC 与并发模型 |
| [../adr/0002-worker-subprocess-crash-containment.md](../adr/0002-worker-subprocess-crash-containment.md) | 子进程崩溃的隔离 |
| [../adr/0003-http-cad-session-handles.md](../adr/0003-http-cad-session-handles.md) | HTTP 模式下的 CAD 会话句柄（对应 `list_sessions`/`destroy_session`） |
| [../tool-surface-consolidation-proposal.md](../tool-surface-consolidation-proposal.md) | 工具面收敛提案（为何有些能力合并成一个工具，如 `compare`） |
| [../design-conformance-proposal.md](../design-conformance-proposal.md) | 设计符合性提案（`verify_spec`/`suggest_spec` 的由来） |
| [../arko-t-design-state-analysis.md](../arko-t-design-state-analysis.md) | `design_audit` 背后的 Arko-T 设计状态分析 |
| [../live-viewer.md](../live-viewer.md) | 实时查看器（`--viewer-socket`，Linux/macOS 专用） |
| [../../README_install.md](../../README_install.md) | 环境配置与脚本启停 |

---

## 附录：如何自己复核这些数字

不依赖运行中的服务，直接内省本仓库源码：

```powershell
cd d:\GITHUB_3d\cad-build123d-mcp
.\.venv\Scripts\python.exe -c "import asyncio; from build123d_mcp import server as S; print(len(asyncio.run(S.mcp.list_tools())))"
```

只数装饰器（静态、无需导入依赖）：

```powershell
Select-String -Path src\build123d_mcp\server.py -Pattern '^\s*@mcp\.tool' | Measure-Object
```

> 别用宽松的 `@mcp.tool` 去匹配——源码注释与文档串里也有这个字面量，会多数 2 处（得 51 而非 49）。

对运行中的服务走协议：向 `/mcp` 依次发 `initialize` → `notifications/initialized` → `tools/list`，
`tools/list` 返回的数量即客户端真正看到的工具数（默认应为 47）。
