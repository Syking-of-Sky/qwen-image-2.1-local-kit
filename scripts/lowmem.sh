#!/bin/zsh
# 内存开关 —— 出图/剪辑前把本地 LLM 服务停掉，需要时再拉回来
#
#   lowmem.sh           停掉 4B（dsh 等其它用途），8B（提示词优化）保留   ← 默认
#   lowmem.sh max       4B + 8B 都停（最省；提示词优化会用不了）
#   lowmem.sh restore   两个都拉回来
#   lowmem.sh status    看状态
L8B=com.local.qwen-image-8b        # 8B 提示词优化服务（本仓库 plist 模板）
L4B=com.zcode.llm-server           # 4B 服务（按你自己的改装）
case "$1" in
  max)
    launchctl unload "$HOME/Library/LaunchAgents/$L8B.plist" 2>/dev/null
    launchctl unload "$HOME/Library/LaunchAgents/$L4B.plist" 2>/dev/null
    echo "已停：4B + 8B"
    ;;
  restore)
    launchctl load -w "$HOME/Library/LaunchAgents/$L4B.plist" 2>/dev/null && echo "✓ 4B 已拉回"
    launchctl load -w "$HOME/Library/LaunchAgents/$L8B.plist" 2>/dev/null && echo "✓ 8B 已拉回"
    ;;
  status)
    for p in 8080 8081; do
      w=$(lsof -nP -iTCP:$p -sTCP:LISTEN -t 2>/dev/null | head -1)
      case $p in 8080) n="4B";; 8081) n="8B 提示词优化";; esac
      echo "  $p  $n: ${w:-已停止}"
    done
    memory_pressure -Q 2>/dev/null | grep -i "free percentage"
    ;;
  ""|4b)
    launchctl unload "$HOME/Library/LaunchAgents/$L4B.plist" 2>/dev/null
    echo "已停 4B；要用时跑: lowmem.sh restore"
    ;;
  *) echo "用法: lowmem.sh [max|restore|status]（不带参数 = 停 4B）" ;;
esac
