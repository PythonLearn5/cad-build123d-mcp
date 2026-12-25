# OpenHands 注入 MCP 系统提示词 / 默认提示词（framework / openhands-prompt-injection）

> 取证版本：OpenHands `openhands 1.16.0`（PyPI，pin `openhands-sdk==1.21.0`）+ Agent Canvas `1.33.0`；
> 官方 cookbook 的示例行号钉在 `software-agent-sdk@v1.50.1`。
> 本仓库侧：`build123d-mcp 0.3.94.dev0`（与 [capabilities.md](capabilities.md) 同一取证版本）。
> 数据来源：OpenHands 官方文档（`docs.openhands.dev` 的 custom-system-prompt / skills / mcp-settings 三组页面）
> + `software-agent-sdk` 仓库 issue 原文 + 本仓库 `src/build123d_mcp/cli.py`、`server.py`、`scripts/start-http-background.ps1` 源码。
> 复现方法见文末[附录 A](#附录-a如何自己复核)。取证日期 2026-12-23；2026-12-25 随 AGENTS.md 模板下线重写。

本文回答一件事：**怎样让 OpenHands 每次通过 build123d-mcp 建模时都遵守本仓库的默认提示词**，
并给出在 Agent Canvas 本地 GUI 里的完整操作步骤。

---

## 0. 结论先行

| 想做的事 | 在 OpenHands 上是否可行 | 落点 |
| --- | --- | --- |
| 长流程按需加载 | ✅ **本仓库唯一自动落点** | `.agents/skills/<name>/SKILL.md`（+ `triggers:` 关键词） |
| 每轮都生效的硬规则 | ⚠️ 平台支持，本仓库不提供内容 | 工作区根 `AGENTS.md`（进 `<MEMORY>` 块）——**由项目自己写** |
| 追加一小段固定提示 | ✅ | Agent profile 的 system prompt 选 **Default + your instructions** |
| 整块替换内置系统提示词 | ⚠️ 能做但不建议 | profile 的 Custom persona / `system_prompt_filename`（会丢内置安全块） |
| **靠 MCP server 的 `instructions` 字段兜底** | ❌ | OpenHands SDK 不读，见[第 3 节](#3-关键取证事实mcp-的-instructions--resources--prompts-在-openhands-不可用) |
| **靠 MCP `resources/list` 读 `build123d://quickref`** | ❌ | 同上；只能靠模型主动调 `read_resource`，而 SDK 未封装该工具 |
| **靠 MCP `prompts/list` 用 `start-cad-session` 开场** | ❌ | 同上；等价内容已在 `b123d-modeling` 技能正文里 |

一句话：**在 OpenHands 上，本仓库的提示词只落在文件系统的 `.agents/skills/` 里**，
既不能指望 MCP 协议自带的三个提示面，也不再附带一个每轮生效的常驻文件。
本仓库已经把这三面（`_INSTRUCTIONS`、11 个 resource、1 个 prompt）建好了，但对 OpenHands 客户端等于不存在，
因此由 `install_skill`（`target="openhands"`）把其中**可路由到具体任务**的那部分转换成技能形式，
`tests/test_install_skill.py` 负责验收。

> **为什么没有常驻件。** 0.3.94 之前，安装包内带一个 `skills/AGENTS.md` 模板，
> `install-skill --target openhands --all` 会把它写到工作区根，占住 `<MEMORY>` 通道（约 900 tokens / 每轮）。
> 该模板与 `install_agents_md()` 已整体移除：工作区根说明文件是**项目资产**，不是某个 MCP 服务器的资产。
> 一个 CAD 服务器去覆盖用户项目根的 `AGENTS.md`，风险始终大于它换来的那点确定性。
> 现在这个包只写 `.agents/skills/`，其余交给项目自己。

---

## 1. OpenHands 系统提示词的构成

OpenHands 的最终 system prompt 由**两个块**拼接，理解这个划分是省 token 的前提：

### 1.1 static 块（可被 Anthropic 前缀缓存命中）

内置顺序固定；用户内容在这块里唯一能常规写入的位置是 `<MEMORY>`（由工作区根 `AGENTS.md` 填充），
`<SKILLS>` 在 dynamic 块，见下。

```
<SOUL> <ROLE> <MEMORY> <EFFICIENCY> <FILE_SYSTEM_GUIDELINES> <CODE_QUALITY>
<VERSION_CONTROL> <PULL_REQUESTS> <PROBLEM_SOLVING_WORKFLOW> <SELF_DOCUMENTATION>
<SECURITY> <SECURITY_RISK_ASSESSMENT> <BROWSER_TOOLS> <EXTERNAL_SERVICES>
<ENVIRONMENT_SETUP> <TROUBLESHOOTING> <PROCESS_MANAGEMENT> <IMPORTANT>
```

`<MEMORY>` 是工作区根 `AGENTS.md` 的全文——**无条件、每一轮都在**。
这是 OpenHands 的平台行为，与本仓库无关：**本仓库不再往这个位置写任何东西**。
换句话说，默认装配下 static 块里没有任何 build123d 内容，建模规则全部走按需通道。

### 1.2 dynamic 块（每轮重新计费，放最后以保住 static 的缓存前缀）

```
<REPO_CONTEXT> <MEMORY_CONTEXT> <SKILLS> <原始 system_message_suffix>
<CUSTOM_SECRETS> <CURRENT_DATETIME>
```

`<CURRENT_DATETIME>` 被**故意放在最末尾**，就是为了让前面所有内容保持字节级稳定。
同理，你在 `system_prompt` / persona 里**绝不能内插 `datetime.now()`、会话 id、用户名**这类易变值，
否则整个前缀缓存每轮失效。自检：

```python
import hashlib; print(hashlib.sha256(system_prompt.encode()).hexdigest()[:12])
```

跨两次会话比对这个 12 位散列，相同才说明缓存前缀没被你自己打断。

---

## 2. 七条注入通道对照

前 5 条是文件系统 / profile 通道，第 6、7 条是 API 通道。本仓库只使用 3 和 4。

| # | 通道 | 落到哪个块 | 加载时机 | token 成本 | 本仓库是否使用 |
| --- | --- | --- | --- | --- | --- |
| 1 | `AGENTS.md`（工作区根） | `<MEMORY>` | 每轮，全量 | **每轮付费** | ❌ 不提供模板，也不写入 |
| 2 | `CLAUDE.md` / `GEMINI.md` | `<REPO_CONTEXT>` | 每轮，自动 | 每轮付费 | ❌ 反而是陷阱，见第 8 节 |
| 3 | `.agents/skills/<dir>/SKILL.md` | `<SKILLS>` 只进 name+description | 目录常驻，**正文按需** | 目录 ~几十字 / 命中才付正文 | ✅ **主载体** |
| 4 | skill 的 `triggers:` 关键词 | **user message** | 用户话里命中关键词时注入正文 | 命中才付 | ✅ **主载体** |
| 5 | skill 的 `paths:`（→ rule） | **tool result 的 `<EXTRA_INFO>`** | 触及匹配文件时注入正文 | 命中才付 | ❌ 与 4 互斥，见下 |
| 6 | `system_message_suffix` | dynamic 块原文 | 每轮 | 每轮付费 | ⚠️ 用户可自行配 3–6 行 |
| 7 | `system_prompt` / `system_prompt_filename`（Jinja2 `.j2`，支持绝对路径） | **整块替换 static** | 每轮 | 每轮付费 | ❌ 会丢内置 `<SECURITY>` 等 |

三条容易忽略的规则：

- **`paths:` 与 `triggers:` 同时写时，`paths:` 优先**，该 skill 不再出现在 `<available_skills>` 目录里，
  且强制不能被模型主动调用。所以本项目只写 `triggers:`，不写 `paths:`。
- `SKILL.md` 的 `name:` **必须等于目录名**，且用小写 + 连字符；不等会被 loader 拒绝或改名告警。
- 作用域优先级 **project（`.agents/skills/`）> user（`~/.agents/skills/`）> public（`OpenHands/extensions`）**，
  同名是**覆盖**而非合并。`OH_PUBLIC_SKILLS_ENABLED=false` / `OH_PUBLIC_CATALOG_ENABLED=false`
  需要 SDK / Agent Server 1.63.0+。
- 历史路径 `.openhands/skills/`、`.openhands/microagents/` 仍被读取，但新仓库一律用 `.agents/skills/`。

关于通道 7 的额外限制：**ACP agent 下 `system_prompt` 会被服务端忽略**，
并打出告警 `app_conversation_start:system_prompt_ignored_for_acp_agent`。
Cloud / Enterprise 从 1.62.0+ 才支持 `system_prompt`。这两点决定了「整块替换」不是可移植方案。

技能正文里可以用 `` !`command` `` 内联 shell，在渲染时求值（代码块内不执行、`\!` 转义、
失败返回 `[Error: ...]`、超过 50KB 截断）。本项目的技能刻意没用这个特性，
以免每次触发都触发一次进程创建。

### 2.1 放弃通道 1 的代价与补偿

只写技能意味着：**没有任何规则能在"模型没意识到这是 CAD 任务"时生效**。
`triggers:` 是关键词子串匹配，用户要是说「把这个东西弄高一点」而句中没有建模/CAD/零件等词，
正文就不会注入。补偿有三层，按可靠性递减：

1. **trigger 覆盖面**——`OPENHANDS_TRIGGERS` 每个技能 9–11 条中英关键词，尽量把同义说法铺满；
2. **profile 追加指令（通道 6）**——写 3–6 行「本工作区经 build123d-mcp 建模，几何只能走 MCP 工具」，
   这是唯一能恢复"每轮都生效"且成本可控（< 200 tokens）的手段；
3. **项目自有 `AGENTS.md`（通道 1）**——如果你确实要常驻硬规则，自己写在工作区根。
   本仓库对此不提供意见，也不会在安装/升级时碰它。

---

## 3. 关键取证事实：MCP 的 instructions / resources / prompts 在 OpenHands 不可用

这不是推测，是 SDK 的实现缺口，有两条 issue 佐证：

| 事实 | 证据 | 后果 |
| --- | --- | --- |
| SDK 的 `openhands/sdk/mcp/` **只支持 tools** | issue **#6191**：全仓库无 `list_resources` / `list_resource_templates` / `read_resource` / `list_prompts` / `get_prompt` 调用 | 本 server 的 11 个 `build123d://*` 资源、`start-cad-session` prompt 对 OpenHands 完全不可见 |
| 服务端 `instructions` 被丢弃 | issue **#5458**：`MCPClient` 继承 fastmcp `Client`，`initialize_result.instructions` 无人读取；多 server 场景由 `create_mcp_tools()` 用 `MCPConfigTransport` 挂成复合 server，各 server 的 instructions 根本取不到 | 本仓库 `server.py` 第 17-43 行的 `_INSTRUCTIONS`（第 103 行传入 `_BuildServer`）不会进模型上下文 |
| 候选通道尚未合并 | `ToolDefinition.prompt_guidance` 来自未合并的 PR **#5450** | 无法指望工具级说明绕过上述限制 |

对应源码位置：[_INSTRUCTIONS](file:///d:/GITHUB_3d/cad-build123d-mcp/src/build123d_mcp/server.py#L17-L43)、
[资源注册](file:///d:/GITHUB_3d/cad-build123d-mcp/src/build123d_mcp/server.py#L1311-L1497)、
[start_cad_session](file:///d:/GITHUB_3d/cad-build123d-mcp/src/build123d_mcp/server.py#L1532-L1574)。
计数详情见 [capabilities.md](capabilities.md) 第 4、5 节。

**补偿方案**（本项目采用）：把这三面中**能按任务路由**的内容抄写成技能形式；不能路由的，
就明确交回给用户和项目：

| server 侧原本靠 MCP 协议送达 | 补偿落点 |
| --- | --- |
| `instructions` 的工作流要求 | 分散进 `b123d-{modeling,edit,repair}` 正文，由 `triggers:` 命中后注入；**无常驻副本** |
| `start-cad-session` prompt 的 10 步开场 | `b123d-modeling` 技能正文 + `triggers:` 自动注入 |
| `build123d://skill/{modeling,edit,repair,drawing}` | 由 `install_skill` 从包内 `src/build123d_mcp/skills/` 复制成 `.agents/skills/` 并注入 `triggers:` |
| `build123d://quickref` / `selectors` / `bd_warehouse` / `session` | **不补偿**。这些是长参考，本仓库既不常驻注入也不落盘；需要时由项目写进自己的 `AGENTS.md`，或在会话里让模型调 `read_resource`（Claude Code / Cursor 等宿主原生支持） |

注意补偿是**单向**的：`capabilities.md` 列出的资源数量不会因此变化（服务器照旧对外声明 11 个资源），
变的只是 OpenHands 这一个客户端看不看得见。换到 Claude Code / Cursor 这类支持 resources 的宿主，
原生那套仍然有效，两套并存。

---

## 4. 本仓库的默认提示词资产

| 文件 | 角色 | 状态 |
| --- | --- | --- |
| [src/build123d_mcp/skills/](../../src/build123d_mcp/skills) | 提示词资产的**单一真源**：`b123d-{modeling,edit,repair,drawing}/SKILL.md` 四个 | 勿手改产物；包内数据资产，随 wheel 分发 |
| [src/build123d_mcp/tools/install_skill.py](../../src/build123d_mcp/tools/install_skill.py) | **唯一安装器**：MCP 工具 `install_skill` + CLI `install-skill`，`TARGETS=("claude","dot-agents","openhands")` | 三者共用 |
| [tests/test_install_skill.py](../../tests/test_install_skill.py) | frontmatter / `name==目录名` / triggers 的结构校验，以及「安装器不再碰工作区根」的回归守卫 | 验收闸门（`uv run pytest tests/test_install_skill.py -q`） |
| `default_prompt.md`（仓库根） | 原始完整提示词，~3.2k tokens | **不再是自动安装件**；仍适合手工粘进 profile 的 "Default + your instructions" |
| `PROMPT.md`（仓库根） | 历史文档 | 已标注不再维护 |

`src/build123d_mcp/skills/AGENTS.md` 已从包内删除，配套移除的还有 `install_agents_md()`、
`_load_agents_md()`、`AGENTS_MD_NAME`、`AGENTS_MD_MARKER`、`ALWAYS_ON_TOKEN_LIMIT`
以及 CLI 的 `--agents-md` 开关。`tests/test_install_skill.py` 里对应留了三个回归守卫：

- `test_no_agents_md_template_ships_with_the_package`——包内 `skills/` 目录不得再出现 `AGENTS.md`；
- `test_install_skill_exposes_no_agents_md_api`——安装器不得再导出上述符号；
- `test_install_openhands_leaves_the_workspace_root_alone`——安装只产 `.agents/`，
  已存在的工作区根 `AGENTS.md` 逐字节不动。

`openhands` 相对 `dot-agents` 的差别只有一处，但正是 OpenHands 需要的那一处：
**写入 `triggers:` 前置元数据**（关键词表在 `OPENHANDS_TRIGGERS` 里集中配置），让技能不依赖模型自觉，
而是在用户提到「建模 / 装配 / 齿轮 / repair …」时直接把正文注入 user message。
三个 target 都会把 Claude Code 专用的 `[SEND:]` / `[ASK:]` 标记改写成自然语言——`claude` 逐字照搬包内正文，
`dot-agents` / `openhands` 走 `_strip_claude_markers`，因为别的宿主不认这两个标记。
`drawing` 技能上游已废弃（issue #465，出图改用 draftwright），`install_openhands()` 默认不装，需 `include_drawing=True`。

工作区级装配函数（`install_openhands()`）**故意不注册为 MCP 工具**：
一次调用会往用户工作区写多个文件，不该由模型在会话里自作主张执行。
它只由 CLI 驱动。移除 AGENTS.md 之后，这条限制剩下的理由就纯粹是"批量写文件"了——
不再有"覆盖项目自有说明文件"这一层风险，因为根本不再往那个位置写。

---

## 5. 操作步骤（Agent Canvas 本地 GUI）

### 5.0 前置

- 装好 `uv`，Python 3.12；
- 决定**建模工作区**在哪个目录（下文记作 `<WORKSPACE>`）。

> 强烈建议 `<WORKSPACE>` **不要**选本 server 仓库根。理由见第 8 节陷阱 1。

### 5.1 安装注入件

```powershell
cd d:\GITHUB_3d\cad-build123d-mcp
uv run build123d-mcp install-skill --target openhands --all --workspace <WORKSPACE>
# 该命令写全部非废弃技能（每个都带 triggers:）；已有同名文件需要覆盖时加 --force
# 需要出图技能加 --include-drawing；只装单个技能改用 --skill modeling
```

产物结构（**只有 `.agents/` 这一个顶层条目**）：

```
<WORKSPACE>/
└── .agents/skills/
    ├── b123d-modeling/SKILL.md            <- 通道 3 + 4（含 triggers:）
    ├── b123d-edit/SKILL.md
    └── b123d-repair/SKILL.md
```

安装输出每个技能一行，形如
`Installed b123d-modeling skill for OpenHands → <WORKSPACE>\.agents\skills\b123d-modeling\SKILL.md  [11 triggers]`，
随后是一行成本汇总：`skill cost: ~N tokens total, charged only when a trigger matches
(nothing is injected on every turn)`，最后是 MCP server 配置与「新建会话」提示。
不再有词数/估算 token 的 always-on 报告，也不再有 `OVER BUDGET` 告警——那是给常驻件设的预算闸门。

技能本身的体量可以单独量：`modeling`（4267 词 ≈ 7.3k tokens）与 `repair`（4243 词 ≈ 7.3k）
超过官方建议的单技能 3000 词，属于已知待优化项——不影响每轮成本，但一次触发即 ~7.3k tokens。

**从旧版本升级的清理。** 若 `<WORKSPACE>` 根有此前本包写的 `AGENTS.md`（首行是
`<!-- managed-by: build123d-mcp ... -->`），安装器现在既不会更新也不会删除它。
手工处理：整份删掉，或只摘掉 `<!-- b123d-...:start --> … <!-- b123d-...:end -->` 之间的段落、
保留你自己的内容，再把它换成项目真正需要的常驻说明。安装输出里那条 legacy 清理提示说的就是这件事。

### 5.2 静态验收（不需要 OpenHands）

```powershell
uv run pytest tests/test_install_skill.py -q
```

校验项全部落在测试里：每个 `SKILL.md` 有合法 frontmatter、`name == 目录名`、有 `description`、
有 `triggers`；`triggers` 覆盖四个技能且避开已知的子串误触发词；包内不再有 `AGENTS.md` 模板、
安装器不再导出 AGENTS.md 相关 API、`install_openhands()` 对工作区根只读不写。
不通过即 exit 1。

安装命令自身报告的成本只有一行：每个技能注入了多少条 `triggers:`，加上上述"仅触发时付费"的总量。
每轮常驻的那部分现在是 **0**——除非你自己往通道 6 或通道 1 里添东西。

想确认某句 prompt 实际会命中哪些 trigger，OpenHands 的规则是**大小写不敏感的子串匹配**，一行即可复核：

```powershell
uv run python -c "from build123d_mcp.tools.install_skill import OPENHANDS_TRIGGERS as T; p='给这个减速器齿轮建模，然后检查它能不能装配到位'.lower(); print({k:[t for t in v if t.lower() in p] for k,v in T.items() if any(t.lower() in p for t in v)})"
```

上述样例命中 `modeling: ['建模','装配','齿轮']` → 触发 `b123d-modeling`。
要用 OpenHands 真正的 loader 复核，见[附录 A](#附录-a如何自己复核)。

### 5.3 配置 MCP server

打开 Agent Canvas → `Customize` → `MCP Servers` → `Add custom server`。两种传输各一套填法：

**A. STDIO（默认，开箱可用）**

| 字段 | 值 |
| --- | --- |
| Name | `build123d-mcp` |
| Command | `uv` |
| Command Arguments（每行一个） | `tool` / `run` / `--upgrade` / `--python` / `3.12` / `build123d-mcp` |
| Environment Variables | 按需：`BUILD123D_PART_LIBRARY`、`BUILD123D_EXEC_TIMEOUT`、`BUILD123D_TOOLS` |

与仓库根 [.mcp.json](file:///d:/GITHUB_3d/cad-build123d-mcp/.mcp.json) 的 `args` 完全一致，可直接抄。
源码模式（改了 `src/` 想立刻生效）把 Command 换成 `uv`，Arguments 换成
`run` / `--directory` / `d:/GITHUB_3d/cad-build123d-mcp` / `build123d-mcp`。

**B. SHTTP（常驻服务，跨会话保留 CAD 状态）**

| 字段 | 值 | 备注 |
| --- | --- | --- |
| URL | `http://127.0.0.1:8797/mcp` | 端口来自 `start-http-background.ps1` 默认 `PORT=8797`；**不是** cli.py 的 8000 |
| Authentication | `None` | 本机；对外才需要反代加鉴权 |
| Timeout | `>= 120` 秒 | 范围 1–3600；连接测试最多等 120 秒，OCC 内核首次加载慢 |

先把服务起起来：

```powershell
pwsh -File scripts\start-http-background.ps1 start          # 或 restart -Port 8899
pwsh -File scripts\start-http-background.ps1 probe          # POST initialize，期望 200 + serverInfo
pwsh -File scripts\start-http-background.ps1 status
```

该脚本用环境变量配置服务（`BUILD123D_TRANSPORT=http` 等），默认 `MAX_SESSIONS=4`、`IDLE_TIMEOUT=3600`。

> **改任何 MCP 配置只对新会话生效。** 会话一旦开始就不能换 agent profile，也不会重连 MCP。

HTTP 模式下可用的真实参数（摘自 [cli.py](file:///d:/GITHUB_3d/cad-build123d-mcp/src/build123d_mcp/cli.py#L152-L220)，环境变量为 CLI 的等价覆盖）：

| CLI flag | 环境变量 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--transport` | `BUILD123D_TRANSPORT` | `stdio` | `stdio` 或 `http`（Streamable HTTP/ASGI） |
| `--host` | `BUILD123D_HOST` | `127.0.0.1` | 仅 http |
| `--port` | `BUILD123D_PORT` | `8000` | 仅 http；脚本另设 8797 |
| `--max-sessions` | `BUILD123D_MAX_SESSIONS` | `1` | >1 时带 `Mcp-Cad-Session` 头的请求各得独立 session+worker；每份额外几百 MB |
| `--session-idle-timeout` | `BUILD123D_SESSION_IDLE_TIMEOUT` | `3600` | 空闲回收；0 关闭。被回收后同 handle 回来会得到**空 session** |
| `--allowed-hosts` / `--allowed-origins` | 同名 `BUILD123D_*` | 空 | DNS-rebinding 白名单追加，支持尾部 `:*` |
| `--allow-all` | `BUILD123D_ALLOW_ALL` | off | 关掉全部 Host/Origin 校验，仅反代场景 |
| `--exec-timeout` | `BUILD123D_EXEC_TIMEOUT` | `120` | `execute()` 用户代码时限 |
| `--in-process` | `BUILD123D_IN_PROCESS` | off | 宿主禁止建子进程时的降级模式（无崩溃隔离、无超时） |
| `--library` | `BUILD123D_PART_LIBRARY` | 空 | 设了才暴露 `search_library`/`load_part` |
| `--tools` / `--disable-tool-groups` / `--experimental` | 同名 `BUILD123D_*` | — | 收敛工具面，见 [capabilities.md 第 6 节](capabilities.md#6-可见性开关) |

### 5.4 配置 Agent profile 的 system prompt

`Agents` → 新建 profile（**不要改 `default`**：它不可重命名/删除，服务端会 reseed，改动可能被覆盖）。
在 profile 里，System prompt 三选一：

| 模式 | 行为 | 本项目建议 |
| --- | --- | --- |
| `OpenHands default` | 纯内置 | 可以。建模规则本来就只走 trigger，不靠这里兜底 |
| **`Default + your instructions`** | 内置保留，追加你的指令 | ✅ **推荐**。填 3–6 行「本工作区经 build123d-mcp 建模，几何只能走 MCP 工具，先 `reset()` 再 `execute()`」——这是替代原常驻件的那一层 |
| `Custom persona` | 整块替换 static | ❌ 会丢 `<SECURITY>`、`<SECURITY_RISK_ASSESSMENT>`、`<TROUBLESHOOTING>` 等内置块 |

同一 profile 里还要确认：

- **Skills 已启用**，且工作区指向 `<WORKSPACE>`，否则 `.agents/skills/` 不会被扫；
- `mcp_server_refs` 可以把该 profile 限制到只挂 `build123d-mcp`，避免其它 server 的 47+ 工具一起烧 context；
- tools / parallel tool calls / condenser / verification / Model Router 均为 profile 独占设置。

若走程序化（SDK / agent-server）而非 GUI，等价字段是 `system_message_suffix`（追加，通道 6）
与 `system_prompt_filename`（替换，通道 7）——保持与上表同样的取舍。

### 5.5 新建会话验证

1. 用该 profile **新建**会话（旧会话不会应用新配置）；
2. 在 `Customize > Skills` 里确认三个 `b123d-*` 出现在列表中（这是目录被扫到的直接证据）；
3. 首条消息带触发词，例如 `给这个法兰齿轮建模`；
4. 观察是否：工具列表里出现 `build123d` 前缀工具；回复里体现了 `reset()` / `from build123d import *` /
   参数块置顶 / `measure()` 数值确认；
5. 需要硬核证据时，读该会话第一条 `SystemPromptEvent`：技能名与 description 应出现在 skills 段
   （正文不在，这是渐进披露的正常表现）；`<MEMORY>` 段应当是**空的**——
   除非你自己写了工作区根 `AGENTS.md`，本包不会往里放东西；
6. 若技能没生效，回到 5.2 先跑 `uv run pytest tests/test_install_skill.py -q`，再用那里的一行
   脚本按同一句 prompt 复核 trigger——OpenHands 模拟的就是子串匹配，
   静态不通过则 OpenHands 侧一定不通过；静态通过而运行时不通过，优先查 `name` 是否等于目录名、
   profile 是否指向了含 `.agents/skills/` 的那个目录。

---

## 6. stdio 与 SHTTP 的取舍（这是有状态服务器）

`build123d-mcp` 的几何活在服务端一个持久 session 里（见 [capabilities.md 第 1 节](capabilities.md#1-总览)），
所以传输方式直接决定「模型还在不在」。

| 维度 | STDIO | SHTTP（常驻） |
| --- | --- | --- |
| 进程生命周期 | Canvas 每次启动 MCP 都新拉一个进程 | 由 `start-http-background.ps1` 常驻，Canvas 重启不影响 |
| CAD session | **重启即清空**，跨会话续作不可能 | 同一 session 可跨 Canvas 重启续作 |
| 崩溃隔离 | 有（worker 子进程） | 有；`--max-sessions>1` 时按 handle 分 worker |
| 端口/防火墙 | 无 | 默认仅 `127.0.0.1`，对外要 `-BindHost 0.0.0.0 -HostIp <ip>` + `New-NetFirewallRule` |
| 多 agent 并发 | 各进程各 session | `--max-sessions` + `Mcp-Cad-Session` 头 |
| 建议用途 | 一次性建模、试跑 | 长项目、多轮迭代、需要 `bank_candidate()` 兜底 |

两种模式下的通用保险：在关键节点用 `save_snapshot()` / `bank_candidate()` / `export()` 留下外部产物，
这样即使 session 丢了，也能从导出的 STEP 重新导入而不是从零重跑。
`--session-idle-timeout` 到期后同 handle 回来得到的是**空 session**，不会报错，这是最容易误判为「服务器坏了」的场景。

---

## 7. Token 预算

默认装配（只跑 `install-skill --target openhands --all`）的实际每轮开销：

| 项 | 量级 | 付费频率 |
| --- | ---: | --- |
| 本仓库写入的常驻内容 | **0** | —— |
| skill 目录（name+description 列表，3 个） | 每个几十 tokens | 每轮 |
| 47 个工具的 schema | 由 MCP 侧决定，挂 profile 时按 server 计 | 每轮 |
| `b123d-modeling` 正文 | ~7.3k tokens（4267 词） | **仅触发时** |
| `b123d-edit` 正文 | ~4.2k tokens（2350 词） | 仅触发时 |
| `b123d-repair` 正文 | ~7.3k tokens（4243 词） | 仅触发时 |
| `b123d-drawing` 正文（需 `--include-drawing`） | ~6.8k tokens（3714 词） | 仅触发时 |
| profile 追加指令（通道 6，可选） | 建议 < 200 tokens | 每轮 |
| 项目自写 `AGENTS.md`（通道 1，可选） | 你自己定 | 每轮 |

控制手段按性价比排序：① 用 `mcp_server_refs` 只挂必要 server；
② 服务端用 `--tools` / `--disable-tool-groups drawing` 把 47 降到 41 或更少；
③ 把 skill 长示例拆到 `references/`（官方建议单技能正文 < 3000 词）；
④ 永远不要把长参考放进 `AGENTS.md` 或 `system_message_suffix`——
它们都是每轮付费，这正是本仓库不再提供常驻件的原因。

---

## 8. 陷阱清单

1. **不要把本 server 仓库当建模工作区。** 仓库根有 `CLAUDE.md`（8.8KB，讲的是开发守则：不改导出产物、跑测试）
   和 `llms.md`（43KB）。OpenHands 会按通道 2 把 `CLAUDE.md` 当模型级仓库上下文自动加载，
   与建模规则混在一起，模型会分不清「改这个仓库的代码」和「用这个仓库建模型」。
2. **改了配置却仍在旧会话里试。** MCP servers 与 skill 目录都在**会话开始时**读取，运行中的会话不重读。
3. **同时写 `paths:` 和 `triggers:`。** `paths:` 会把技能从 `<available_skills>` 里挤出去并禁止模型主动调用。
4. **`name:` 与目录名不一致。** loader 告警甚至拒绝；`target="openhands"` 会强制改写为目录名，手改时注意别改回来。
5. **用 `Custom persona` 图省事。** 丢掉内置 `<SECURITY>` / `<SECURITY_RISK_ASSESSMENT>` 之后，
   模型对破坏性工具（本 server 有 `reset`、`destroy_session` 两个 `_DESTRUCTIVE`）就少了那道内置确认。
6. **在 ACP agent 下配 `system_prompt`。** 服务端忽略并告警，表现是「配了没反应」。
7. **把易变值插进 system prompt。** 见 1.2，缓存前缀被打断，成本整轮翻倍。
8. **指望 `build123d://quickref` 被自动读。** 在 OpenHands 上不会发生（第 3 节），
   而且现在也没有常驻件替你转述它。若确实需要那份内容，把它作为技能目录下的 `references/` 文件静态落盘，
   或在项目自己的 `AGENTS.md` 里指路。
9. **以为升级会自动清掉旧 `AGENTS.md`。** 不会。安装器现在对工作区根只读不写，
   旧版留下的 `managed-by: build123d-mcp` 文件会原样留在那里、继续每轮占 `<MEMORY>`。
   见 5.1 的清理说明。
10. **以为规则每轮都在。** 本仓库的建模规则**只在 trigger 命中时**进上下文。
    用户措辞绕开所有关键词时，模型看到的是技能目录（name + description）而已。
    要硬保证，就用 5.4 的 `Default + your instructions` 自己补一层。

---

## 9. 相关文档

| 文档 | 内容 |
| --- | --- |
| [capabilities.md](capabilities.md) | 服务器能力清单（工具/资源/提示词/开关计数） |
| [../../src/build123d_mcp/skills/](../../src/build123d_mcp/skills) | 四个技能正文（包内数据资产，单一真源） |
| [../../src/build123d_mcp/tools/install_skill.py](../../src/build123d_mcp/tools/install_skill.py) | 唯一安装器：`OPENHANDS_TRIGGERS` / `install_skill()` / `install_openhands()` |
| [../../README_install.md](../../README_install.md) | 环境配置与脚本启停 |
| [../adr/0003-http-cad-session-handles.md](../adr/0003-http-cad-session-handles.md) | HTTP 会话句柄模型 |
| [../live-viewer.md](../live-viewer.md) | `--viewer-socket` 实时查看（POSIX only） |

OpenHands 侧原文（取证所用，均为 `docs.openhands.dev`）：
`/cookbook/custom-system-prompt`、`/overview/skills`、`/overview/skills/creating`、
`/sdk/guides/skill`、`/sdk/guides/agent-file-based`、`/openhands/usage/settings/mcp-settings`；
issue：`software-agent-sdk` #6191（resources/prompts 未支持）、#5458（instructions 丢弃）、PR #5450（`prompt_guidance`，未合并）。

---

## 附录 A：如何自己复核

注入件结构（不依赖 OpenHands）：

```powershell
cd d:\GITHUB_3d\cad-build123d-mcp
uv run pytest tests/test_install_skill.py -q
uv run build123d-mcp install-skill --target openhands --all --workspace "$env:TEMP\b123d-oh-check"
Get-ChildItem -Recurse "$env:TEMP\b123d-oh-check" | Select-Object FullName
```

最后一条只应列出 `.agents\skills\b123d-*\SKILL.md`；工作区根不应出现任何文件。

技能目录与 trigger（临时目录带时间戳，避免复用旧产物）：

```powershell
$t = Join-Path $env:TEMP ("b123d-oh-" + (Get-Date -Format yyyyMMddHHmmss))
uv run build123d-mcp install-skill --target openhands --all --workspace $t
Select-String -Path "$t\.agents\skills\*\SKILL.md" -Pattern '^(name|triggers):'
```

服务侧能力计数（与 [capabilities.md 附录](capabilities.md#附录如何自己复核这些数字) 一致）：

```powershell
.\.venv\Scripts\python.exe -c "import asyncio; from build123d_mcp import server as S; print(len(asyncio.run(S.mcp.list_tools())))"
```

HTTP 探活（验证 SHTTP 那条 URL 真能握手）：

```powershell
pwsh -File scripts\start-http-background.ps1 probe
```

在 OpenHands 里复核「到底加载了什么」（最权威，需要 SDK 可用）：

```python
from openhands.sdk.skills import load_skills_from_dir
for s in load_skills_from_dir("<WORKSPACE>/.agents/skills"):
    print(s.name, "|", s.description[:60], "|", getattr(s, "triggers", None))
```

这段是「安装器视角」之外的最终裁决：包内测试（`uv run pytest tests/test_install_skill.py -q`）
只保证写出的文件格式正确，SDK 加载结果才能证明 Canvas 真的认了这些 trigger。若测试通过而
Canvas 不生效，基本只剩「profile 指向的目录不对」或「没开新会话」两种可能。
