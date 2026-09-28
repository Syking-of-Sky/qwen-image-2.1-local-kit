#!/bin/zsh
# Qwen3-VL-8B-Instruct-abliterated（破甲版）本地服务 —— 提示词优化专用
# 端口 8081；空闲 60 秒自动休眠（睡着只占几十 MB，被调用时自动重载）
# 用法: ./serve-8b.sh [上下文长度]   默认 16384（单槽独占）
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

D="${MODEL_DIR:-$HOME/Models/q3vl-8b-abl}"
M=$D/Huihui-Qwen3-VL-8B-Instruct-abliterated.Q4_K_M.gguf
MM=$D/Huihui-Qwen3-VL-8B-Instruct-abliterated.mmproj-Q8_0.gguf
CTX=${1:-16384}
KEYFILE="${KEYFILE:-$HOME/.llm-api-key}"

[ -f "$KEYFILE" ] || { echo "缺少 $KEYFILE（放一行你自己的 API key 即可，llama-server 用它做 Bearer 校验）"; exit 1; }
KEY=$(cat "$KEYFILE")

# 只清理本实例（按端口找），绝不 pkill 其它 llama-server
pids=$(lsof -nP -iTCP:8081 -sTCP:LISTEN -t 2>/dev/null)
if [ -n "$pids" ]; then kill $pids 2>/dev/null; sleep 2; fi

exec llama-server \
  -m "$M" \
  --mmproj "$MM" \
  -ngl 99 \
  -fa on \
  -c "$CTX" \
  -np 1 \
  -ctk q4_0 -ctv q4_0 \
  -nkvo \
  --host 127.0.0.1 --port 8081 \
  --jinja \
  --api-key "$KEY" \
  --alias qwen3vl-8b-abl \
  --temp 0.7 \
  --repeat-penalty 1.03 \
  --repeat-last-n 256 \
  --sleep-idle-seconds 60
