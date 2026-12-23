# build123d-mcp 安装与启停指南

面向**从源码仓库跑 HTTP 服务**的场景。只想在 Claude / Cursor / VS Code 里用 stdio
方式的请看 [README.md](README.md)，不需要本文。

---

## 1. 环境要求

| 项 | 要求 |
| --- | --- |
| Python | 3.11 – 3.14（本仓库实测 3.14.10） |
| 包管理器 | [uv](https://github.com/astral-sh/uv)（推荐）或 pip |
| 磁盘 | 虚拟环境约 1 GB（含 OCP 内核 + VTK） |
| 网络 | 首次安装需从 PyPI 下载约 200 MB |

装 uv（Windows，PowerShell）：

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

装完重开终端，确认 `uv --version` 有输出。

---

## 2. 安装项目环境

```powershell
git clone https://github.com/pzfreo/build123d-mcp.git
cd build123d-mcp
uv sync --extra http
```

`--extra http` 装的是 uvicorn，HTTP 模式必需；不加只能跑 stdio。

验证：

```powershell
.venv\Scripts\build123d-mcp.exe --version    # 期望输出 build123d-mcp 0.3.94.dev0
```

不想用 uv 的话：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[http]"
```

启动脚本查找 `.venv\Scripts\build123d-mcp.exe`，找不到会退回
`.venv\Scripts\python.exe -m build123d_mcp.cli`，两条路都可用。

---

## 3. 启动 / 关闭（脚本）

Windows 用 [scripts/start-http-background.ps1](scripts/start-http-background.ps1)，
Linux / macOS 用 [scripts/start-http-background.sh](scripts/start-http-background.sh)。

### Windows

```powershell
# 启动（首次会自动 uv sync）
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 start

# 看状态 / 探活 / 重启 / 关闭
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 status
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 probe
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 restart -SkipSync
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 stop
```

依赖已就绪时加 `-SkipSync` 跳过 `uv sync`，重启快很多。

### Linux / macOS

```bash
bash scripts/start-http-background.sh start
bash scripts/start-http-background.sh status
bash scripts/start-http-background.sh restart
bash scripts/start-http-background.sh stop
```

> sh 版走的是 `uv tool install` 装出来的全局可执行文件，且默认 `HOST_IP` 指向原作者
> 的局域网地址。用之前先按脚本头部的注释改 `EXEC_BIN` 和 `HOST_IP`。

---

## 4. 可调参数（Windows 脚本）

优先级：**命令行参数 > 同名环境变量 > 默认值**。

| 参数 | 环境变量 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `-AppDir` | `APP_DIR` | 仓库根目录 | 工作目录，导出文件落这里 |
| `-BindHost` | `BIND_HOST` | `127.0.0.1` | 监听地址，`0.0.0.0` 表示对外 |
| `-Port` | `PORT` | `8797` | 监听端口。**不要选 7897**，见第 10 节 |
| `-HostIp` | `HOST_IP` | 空 | 对外访问地址，写入 Host 白名单 |
| `-MaxSessions` | `MAX_SESSIONS` | `4` | 并发会话数，每会话约占数百 MB |
| `-IdleTimeout` | `IDLE_TIMEOUT` | `3600` | 空闲会话回收秒数 |
| `-PartLibrary` | `PART_LIBRARY` | 空 | 部件库目录 |
| `-SkipSync` | — | 关 | 跳过 `uv sync` |

---

## 5. 客户端接入

HTTP-capable 的 MCP 客户端填：

```text
http://127.0.0.1:8797/mcp
```

`probe` 动作会发一个 `initialize` 请求，返回 `HTTP 200` 即通了。
注意**不要**用 `GET /mcp` 验证——那是 SSE 长连接，会一直挂着不返回。

---

## 6. 暴露到局域网

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 start `
  -BindHost 0.0.0.0 -HostIp 192.168.15.110

# 放行防火墙（管理员权限）
New-NetFirewallRule -DisplayName build123d-mcp -Direction Inbound -LocalPort 8797 -Protocol TCP -Action Allow
```

`-HostIp` 是必需的：MCP SDK 有 DNS-rebinding 防护，只放行 localhost 的 Host 头，
用别的地址访问会被拒。

> HTTP 模式没有内置鉴权，且带代码执行工具。除非网络层完全可信，否则不要暴露到公网。

---

## 7. 日志与文件位置

| 内容 | 路径 |
| --- | --- |
| 进程号 | `.run/build123d-mcp.pid` |
| 标准输出 | `.run/build123d-mcp.log` |
| 错误输出 | `.run/build123d-mcp.err.log`（启动失败先看这个） |
| 导出的 STEP/STL 等 | `-AppDir` 指定目录下 |

`.venv/` 和 `.run/` 已在 [.gitignore](.gitignore) 中。

---

## 8. 常见问题

**端口已被占用 / 起不来**

```powershell
Get-NetTCPConnection -LocalPort 8797 -State Listen | Select-Object OwningProcess
```

拿到 PID 后 `Stop-Process -Id <PID>`，或换端口 `-Port 8899`。

**`stop` 之后仍有 python 进程**

脚本会先按父进程回收 worker 子进程。若进程是被外部强杀导致 PID 文件失效，
按上面的端口查询手动清理。

**PowerShell 报中文解析错误 / 乱码**

`.ps1` 必须是 **UTF-8 with BOM**。Windows PowerShell 5.1 读无 BOM 的 UTF-8 会按
ANSI 解码，中文注释会破坏字符串边界。`pwsh` 7 无此问题。

**`uv sync` 卡在下载**

主要是 `vtk`（约 79 MB）和 `cadquery-ocp-novtk`（约 44 MB）。换国内镜像：

```powershell
$env:UV_INDEX_URL = "https://pypi.tuna.tsinghua.edu.cn/simple"
```

**硬链接警告 `Failed to hardlink files`**

uv 缓存和项目在不同盘导致的，只影响安装速度，可忽略；想消掉就设
`$env:UV_LINK_MODE = "copy"`。

---

## 9. 不用脚本，前台手动起

调试时直接前台跑，日志就在控制台：

```powershell
$env:BUILD123D_TRANSPORT = "http"
$env:BUILD123D_HOST = "127.0.0.1"
$env:BUILD123D_PORT = "8797"
.\.venv\Scripts\build123d-mcp.exe
```

或用命令行参数（等价，且不依赖环境变量）：

```powershell
.\.venv\Scripts\build123d-mcp.exe --transport http --host 127.0.0.1 --port 8797
```

全部可选项见 `--help`。Windows 上 `--memory-limit-mb`、`--cpu-limit-s`、
`--viewer-socket` 无效（依赖 RLIMIT / AF_UNIX，属 Linux/macOS 特性）。

---

## 10. 换端口：先避开代理端口

改默认端口只要动一行：ps1 的 `$PORT` 默认值、sh 的 `PORT=`，或直接用
`-Port <端口>` / 环境变量 `PORT`。

**选端口前先查占用**，尤其是代理端口 —— `7890 / 7897 / 10809 / 10808` 这些是
Clash、v2rayN 等客户端的常用 HTTP/SOCKS 端口。本机默认端口是 `8797`，
注意别和代理的 `7897` 写反（一位数字之差）。

```powershell
Get-NetTCPConnection -LocalPort 7897 -State Listen |
  Select-Object OwningProcess, @{n='进程';e={(Get-Process -Id $_.OwningProcess).ProcessName}}
```

占用代理端口有两个后果：一是 `build123d-mcp` 绑定失败，二是系统代理
（`设置 → 网络 → 代理`，或 `HKCU\...\Internet Settings\ProxyServer`）会把
**所有** 走代理的应用流量导向这个端口，你的 MCP 服务会收到一堆
`CONNECT xxx:443` 请求，同时这些应用的联网全部失效。

脚本在启动前会检查端口是否空闲，被占用时直接报错退出，不再误报成功；
`probe` 也已强制直连（`-Proxy $null`），不受系统代理影响。
