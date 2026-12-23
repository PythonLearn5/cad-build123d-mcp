#!/usr/bin/env bash
#
# 后台常驻启动 build123d-mcp（Streamable HTTP）。
#
# 用法：
#   bash scripts/start-http-background.sh start     # 启动（后台）
#   bash scripts/start-http-background.sh stop      # 停止
#   bash scripts/start-http-background.sh restart   # 重启
#   bash scripts/start-http-background.sh status    # 查看状态
#
# 用哪个用户运行，就用哪个用户执行本脚本（方式 A 用 b123d，方式 B 用 root），
# 并相应设置下面的 EXEC_BIN：
#   方式 B（root，默认）：EXEC_BIN=/root/.local/bin/build123d-mcp
#   方式 A（b123d）：     EXEC_BIN=/home/b123d/.local/bin/build123d-mcp
#
set -euo pipefail

# ---------- 配置（按需修改，也可用环境变量覆盖） ----------
APP_DIR="${APP_DIR:-/data/build123d-mcp}"                 # 工作目录：导出文件落这里，也是文件读写白名单根
EXEC_BIN="${EXEC_BIN:-/root/.local/bin/build123d-mcp}"    # 可执行文件（uv tool install 装出来的）
HOST_IP="${HOST_IP:-192.168.15.110}"                      # 对外访问地址，用于 Host 白名单
PORT="${PORT:-8797}"
MAX_SESSIONS="${MAX_SESSIONS:-4}"
IDLE_TIMEOUT="${IDLE_TIMEOUT:-3600}"
EXTRA_ROOTS="${EXTRA_ROOTS:-}"                            # 额外读写授权根，多个用 : 分隔，留空即不加
SPECIALIST_TOOLS="${SPECIALIST_TOOLS:-1}"                 # 启用专家诊断工具（check_model/inspect_interference/dfm_check），置 0 关闭
# ---------------------------------------------------------

RUN_DIR="${RUN_DIR:-$APP_DIR/.run}"                       # 存放 PID 与日志
PID_FILE="${PID_FILE:-$RUN_DIR/build123d-mcp.pid}"
LOG_FILE="${LOG_FILE:-$RUN_DIR/build123d-mcp.log}"

start() {
  if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "已在运行（PID $(cat "$PID_FILE")）。如需重启请执行 restart。"
    exit 0
  fi
  [ -x "$EXEC_BIN" ] || { echo "找不到可执行文件：$EXEC_BIN（先按部署文档步骤 2 安装）" >&2; exit 1; }
  [ -d "$APP_DIR" ] || { echo "工作目录不存在：$APP_DIR" >&2; exit 1; }

  mkdir -p "$RUN_DIR"

  export BUILD123D_TRANSPORT=http
  export BUILD123D_HOST=0.0.0.0
  export BUILD123D_PORT="$PORT"
  export BUILD123D_ALLOWED_HOSTS="${HOST_IP},${HOST_IP}:*"
  export BUILD123D_MAX_SESSIONS="$MAX_SESSIONS"
  export BUILD123D_SESSION_IDLE_TIMEOUT="$IDLE_TIMEOUT"
  export BUILD123D_SPECIALIST_TOOLS="$SPECIALIST_TOOLS"
  if [ -n "$EXTRA_ROOTS" ]; then
    export BUILD123D_ALLOWED_ROOTS="$EXTRA_ROOTS"
  fi

  echo "后台启动 build123d-mcp（$HOST_IP:$PORT），日志：$LOG_FILE"
  cd "$APP_DIR"
  nohup "$EXEC_BIN" >>"$LOG_FILE" 2>&1 &
  local pid=$!
  echo "$pid" >"$PID_FILE"

  sleep 1
  if kill -0 "$pid" 2>/dev/null; then
    echo "启动成功：PID $pid"
    echo "验证：curl -i http://$HOST_IP:$PORT/mcp"
  else
    echo "启动失败，日志末尾：" >&2
    tail -n 20 "$LOG_FILE" >&2 || true
    rm -f "$PID_FILE"
    exit 1
  fi
}

stop() {
  if [ ! -f "$PID_FILE" ]; then
    echo "未在运行（无 PID 文件）。"
    return 0
  fi
  local pid
  pid="$(cat "$PID_FILE")"
  if kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    local i
    for i in $(seq 1 10); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.5
    done
    if kill -0 "$pid" 2>/dev/null; then
      echo "优雅退出超时，强制结束。"
      kill -9 "$pid" 2>/dev/null || true
    fi
    echo "已停止（PID $pid）。"
  else
    echo "进程已不存在，清理 PID 文件。"
  fi
  rm -f "$PID_FILE"
}

status() {
  if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "运行中：PID $(cat "$PID_FILE")，监听 $HOST_IP:$PORT"
  else
    echo "未运行。"
  fi
}

case "${1:-start}" in
  start)   start ;;
  stop)    stop ;;
  restart) stop; sleep 1; start ;;
  status)  status ;;
  *) echo "用法：$0 {start|stop|restart|status}" >&2; exit 2 ;;
esac
