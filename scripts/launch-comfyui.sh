#!/bin/zsh
# ComfyUI 低内存启动 —— 先确保提示词优化服务在跑，再拉起 ComfyUI，最后开浏览器
# 用法: ./launch-comfyui.sh   （桌面 .app 里用的就是这套逻辑）
export PATH="/usr/bin:/bin:/usr/sbin:/sbin"
PORT=${COMFY_PORT:-8188}
COMFY_DIR="${COMFY_DIR:-$HOME/ComfyUI}"
URL="http://127.0.0.1:${PORT}"
LOG="${COMFY_LOG:-$HOME/Library/Logs/qwen-comfyui.log}"

# ① 提示词优化服务（8B，8081）
if ! /usr/sbin/lsof -nP -iTCP:8081 -sTCP:LISTEN -t >/dev/null 2>&1; then
  /bin/launchctl load -w "$HOME/Library/LaunchAgents/com.local.qwen-image-8b.plist" 2>/dev/null
  for i in {1..45}; do
    /bin/sleep 2
    /usr/sbin/lsof -nP -iTCP:8081 -sTCP:LISTEN -t >/dev/null 2>&1 && break
  done
fi

# ② ComfyUI 本体（低内存配置）
if ! /usr/bin/curl -s -o /dev/null --max-time 2 "${URL}/"; then
  cd "$COMFY_DIR" || exit 1
  /usr/bin/nohup venv/bin/python main.py --port ${PORT} --disable-auto-launch \
      --force-fp16 --disable-smart-memory --cache-none >> "$LOG" 2>&1 &
  for i in {1..40}; do
    /bin/sleep 2
    /usr/bin/curl -s -o /dev/null --max-time 2 "${URL}/" && break
  done
fi
/usr/bin/open "${URL}"
