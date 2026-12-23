<#
.SYNOPSIS
  后台常驻启动 build123d-mcp（Streamable HTTP）—— 直接用仓库源码运行，不依赖 uv tool install。
  这是 scripts/start-http-background.sh 的 Windows / PowerShell 版本。

.DESCRIPTION
  与 sh 版的差异：
    1. 可执行文件不走 ~/.local/bin/build123d-mcp，而是先 `uv sync --extra http`
       在仓库里建出 .venv，再用 .venv\Scripts\build123d-mcp.exe（缺失时退回
       python -m build123d_mcp.cli）启动。
    2. 没有 nohup，用 Start-Process -WindowStyle Hidden + PID 文件模拟守护。
    3. sh 版里的 BUILD123D_SPECIALIST_TOOLS / BUILD123D_ALLOWED_ROOTS 在本仓库源码中
       并不存在（见 src/build123d_mcp/cli.py），因此不移植；其余 BUILD123D_* 一一对应。
    4. Windows 下 --memory-limit-mb / --cpu-limit-s / --viewer-socket 无效，未提供。

.EXAMPLE
  pwsh -File scripts/start-http-background.ps1 start
  pwsh -File scripts/start-http-background.ps1 -Action stop
  pwsh -File scripts/start-http-background.ps1 -Action restart -Port 8899
  pwsh -File scripts/start-http-background.ps1 -Action status
  # MCP 探活（发 initialize，返回 200 + serverInfo）：
  pwsh -File scripts/start-http-background.ps1 probe
  # 暴露到局域网（记得放行防火墙）：
  pwsh -File scripts/start-http-background.ps1 start -BindHost 0.0.0.0 -HostIp 192.168.15.110
  # 跳过 uv sync（已确认依赖就绪，想快速重启时）：
  pwsh -File scripts/start-http-background.ps1 restart -SkipSync
#>
[CmdletBinding()]
param(
  [Parameter(Position = 0)]
  [ValidateSet('start', 'stop', 'restart', 'status', 'probe')]
  [string] $Action = 'start',

  # ---------- 配置（也可用同名环境变量覆盖） ----------
  # 工作目录：导出文件落这里，也是文件读写的根
  [string] $AppDir,
  # 监听地址。默认只监听本机；要对外服务改 0.0.0.0 并设置 -HostIp
  [string] $BindHost,
  # 对外访问地址，用于 Host 白名单；留空即不加（SDK 自带 localhost 默认值）
  [string] $HostIp,
  [int]    $Port,
  [int]    $MaxSessions,
  [int]    $IdleTimeout,
  # 部件库目录，留空即不启用
  [string] $PartLibrary,
  # 跳过 uv sync，直接用现有 .venv
  [switch] $SkipSync
)

$ErrorActionPreference = 'Stop'

function EnvOr([string] $name, $fallback) {
  $v = [Environment]::GetEnvironmentVariable($name)
  if ([string]::IsNullOrWhiteSpace($v)) { return $fallback } else { return $v }
}

# 优先级：命令行参数 > 环境变量 > 默认值
$repoRoot   = Split-Path -Parent $PSScriptRoot
$APP_DIR    = if ($AppDir)      { $AppDir }                        else { EnvOr 'APP_DIR' $repoRoot }
$BIND_HOST  = if ($BindHost)    { $BindHost }                      else { EnvOr 'BIND_HOST' '127.0.0.1' }
$HOST_IP    = if ($PSBoundParameters.ContainsKey('HostIp')) { $HostIp } else { EnvOr 'HOST_IP' '' }
$PORT       = if ($Port)        { $Port }                          else { [int](EnvOr 'PORT' 8797) }
$MAX_SESS   = if ($MaxSessions) { $MaxSessions }                   else { [int](EnvOr 'MAX_SESSIONS' 4) }
$IDLE       = if ($IdleTimeout) { $IdleTimeout }                   else { [int](EnvOr 'IDLE_TIMEOUT' 3600) }
$LIBRARY    = if ($PartLibrary) { $PartLibrary }                   else { EnvOr 'PART_LIBRARY' '' }

$RUN_DIR    = EnvOr 'RUN_DIR' (Join-Path $APP_DIR '.run')
$PID_FILE   = Join-Path $RUN_DIR 'build123d-mcp.pid'
$LOG_FILE   = Join-Path $RUN_DIR 'build123d-mcp.log'
$ERR_FILE   = Join-Path $RUN_DIR 'build123d-mcp.err.log'

function Get-ServerPid {
  if (-not (Test-Path $PID_FILE)) { return $null }
  $raw = (Get-Content $PID_FILE -ErrorAction SilentlyContinue | Select-Object -First 1)
  $p = 0
  if (-not [int]::TryParse("$raw", [ref] $p)) { return $null }
  if (Get-Process -Id $p -ErrorAction SilentlyContinue) { return $p }
  return $null
}

function Test-PortListening([int] $port) {
  try {
    $c = [System.Net.Sockets.TcpClient]::new()
    $task = $c.ConnectAsync('127.0.0.1', $port)
    # 必须在 Close/Dispose 之前读 Connected，否则永远返回 false
    $ok = $task.Wait(1000) -and (-not $task.IsFaulted) -and $c.Connected
    $c.Close()
    return $ok
  } catch { return $false }
}

function Resolve-ServerExecutable {
  # 返回 @{ Exe = ...; Args = @(...) }
  $exe = Join-Path $APP_DIR '.venv\Scripts\build123d-mcp.exe'
  if (Test-Path $exe) { return @{ Exe = $exe; Args = @() } }
  $py = Join-Path $APP_DIR '.venv\Scripts\python.exe'
  if (Test-Path $py) { return @{ Exe = $py; Args = @('-m', 'build123d_mcp.cli') } }
  return $null
}

function Start-Server {
  $existing = Get-ServerPid
  if ($existing) {
    Write-Host "已在运行（PID $existing）。如需重启请执行 restart。"
    return
  }
  if (-not (Test-Path $APP_DIR)) { throw "工作目录不存在：$APP_DIR" }

  # 源码启动：用 uv 把本仓库（含 http extra = uvicorn）装进 .venv
  if (-not $SkipSync) {
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
      throw "找不到 uv。请安装 uv，或先用 pip install -e '.[http]' 建好 .venv 再加 -SkipSync。"
    }
    Write-Host "同步依赖：uv sync --extra http（在 $APP_DIR）"
    Push-Location $APP_DIR
    try { uv sync --extra http; $code = $LASTEXITCODE } finally { Pop-Location }
    if ($code -ne 0) { throw "uv sync 失败（退出码 $code）" }
  }

  $resolved = Resolve-ServerExecutable
  if (-not $resolved) {
    throw ('找不到 .venv 里的启动入口：' + $APP_DIR + '\.venv\Scripts\build123d-mcp.exe（先去掉 -SkipSync 跑一次）')
  }
  $exe = $resolved.Exe
  $preArgs = $resolved.Args

  # 启动前先看端口是不是空的：Test-PortListening 无法区分"我们起来了"和
  # "别的进程占着这个口"，会让下面的探活误判成启动成功
  $occupier = Get-NetTCPConnection -LocalPort $PORT -State Listen -ErrorAction SilentlyContinue |
              Select-Object -First 1 -ExpandProperty OwningProcess
  if ($occupier) {
    $name = (Get-Process -Id $occupier -ErrorAction SilentlyContinue).ProcessName
    throw "端口 $PORT 已被 PID $occupier（$name）占用。换端口 -Port <其他>，或先停掉它。"
  }

  New-Item -ItemType Directory -Force -Path $RUN_DIR | Out-Null

  # 与 sh 版一致：靠环境变量配置服务
  $env:BUILD123D_TRANSPORT = 'http'
  $env:BUILD123D_HOST = $BIND_HOST
  $env:BUILD123D_PORT = "$PORT"
  $env:BUILD123D_MAX_SESSIONS = "$MAX_SESS"
  $env:BUILD123D_SESSION_IDLE_TIMEOUT = "$IDLE"
  if ($HOST_IP) {
    $env:BUILD123D_ALLOWED_HOSTS = "${HOST_IP},${HOST_IP}:*"
  } elseif (Test-Path Env:BUILD123D_ALLOWED_HOSTS) {
    # 清掉继承来的旧白名单，否则 restart 后会残留上次的地址
    Remove-Item Env:BUILD123D_ALLOWED_HOSTS -ErrorAction SilentlyContinue
  }
  if ($LIBRARY) { $env:BUILD123D_PART_LIBRARY = $LIBRARY }

  Write-Host "后台启动 build123d-mcp（${BIND_HOST}:${PORT}），日志：$LOG_FILE"
  # -ArgumentList 不接受空数组，需分支
  $spParams = @{
    FilePath             = $exe
    WorkingDirectory     = $APP_DIR
    WindowStyle          = 'Hidden'
    RedirectStandardOutput = $LOG_FILE
    RedirectStandardError  = $ERR_FILE
    PassThru             = $true
  }
  if ($preArgs) { $spParams.ArgumentList = $preArgs }
  $proc = Start-Process @spParams
  $proc.Id | Out-File -FilePath $PID_FILE -Encoding ascii

  # 轮询端口，最多等 20 秒（OCC 内核加载慢，比 sh 版的 sleep 1 更可靠）
  $ready = $false
  for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Milliseconds 500
    if (-not (Get-Process -Id $proc.Id -ErrorAction SilentlyContinue)) { break }
    if (Test-PortListening $PORT) { $ready = $true; break }
  }

  if ($ready) {
    Write-Host "启动成功：PID $($proc.Id)"
    Write-Host '验证：powershell -ExecutionPolicy Bypass -File scripts/start-http-background.ps1 probe'
    if ($BIND_HOST -ne '127.0.0.1') {
      Write-Host "提示：对外提供服务需放行防火墙，例如：New-NetFirewallRule -DisplayName build123d-mcp -Direction Inbound -LocalPort $PORT -Protocol TCP -Action Allow"
    }
  } else {
    Write-Host "启动失败。stderr 末尾：" -ForegroundColor Red
    if (Test-Path $ERR_FILE) { Get-Content $ERR_FILE -Tail 20 }
    if (Test-Path $LOG_FILE) { Get-Content $LOG_FILE -Tail 20 }
    Remove-Item $PID_FILE -ErrorAction SilentlyContinue
    throw "build123d-mcp 未能监听端口 $PORT"
  }
}

function Stop-Server {
  $pid_ = Get-ServerPid
  if (-not $pid_) {
    Write-Host '未在运行（无 PID 文件或进程已退出）。'
    Remove-Item $PID_FILE -ErrorAction SilentlyContinue
    return
  }
  # 先收 worker 子进程，再收服务进程，避免遗留几百 MB 的 OCC 子进程
  $children = @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$pid_" -ErrorAction SilentlyContinue)
  foreach ($c in $children) { Stop-Process -Id $c.ProcessId -Force -ErrorAction SilentlyContinue }
  Stop-Process -Id $pid_ -Force -ErrorAction SilentlyContinue

  for ($i = 0; $i -lt 20; $i++) {
    if (-not (Get-Process -Id $pid_ -ErrorAction SilentlyContinue)) { break }
    Start-Sleep -Milliseconds 500
  }
  if (Get-Process -Id $pid_ -ErrorAction SilentlyContinue) {
    Write-Host '进程仍在，强制结束。' -ForegroundColor Yellow
    Stop-Process -Id $pid_ -Force -ErrorAction SilentlyContinue
  }
  Write-Host "已停止（PID $pid_）。"
  Remove-Item $PID_FILE -ErrorAction SilentlyContinue
}

function Show-Status {
  $pid_ = Get-ServerPid
  if ($pid_) {
    $listening = if (Test-PortListening $PORT) { '监听中' } else { '端口未监听（可能仍在加载）' }
    Write-Host "运行中：PID ${pid_}，${BIND_HOST}:${PORT}（$listening）"
    Write-Host "日志：$LOG_FILE / $ERR_FILE"
  } else {
    Write-Host '未运行。'
  }
}

function Invoke-Probe {
  # GET /mcp 会开 SSE 长连接不返回，必须用 POST initialize 探活
  $body = @'
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}
'@
  $probeHost = if ($BIND_HOST -eq '0.0.0.0') { '127.0.0.1' } else { $BIND_HOST }
  $url = "http://${probeHost}:${PORT}/mcp"
  try {
    # -Proxy $null 强制直连：本机若设了系统代理（常见于 7890/7897/10809），
    # 否则请求会被代理截走，探活结果不可信
    $r = Invoke-WebRequest -Uri $url -Method Post -Body $body -ContentType 'application/json' `
                           -Headers @{ Accept = 'application/json, text/event-stream' } `
                           -Proxy $null -TimeoutSec 15 -UseBasicParsing
    Write-Host "HTTP $($r.StatusCode)  $url"
    ($r.Content -split "`n" | Select-Object -First 5) | ForEach-Object { Write-Host $_ }
  } catch {
    Write-Host "探活失败：$($_.Exception.Message)" -ForegroundColor Red
    exit 1
  }
}

switch ($Action) {
  'start'   { Start-Server }
  'stop'    { Stop-Server }
  'restart' { Stop-Server; Start-Sleep -Seconds 1; Start-Server }
  'status'  { Show-Status }
  'probe'   { Invoke-Probe }
}
