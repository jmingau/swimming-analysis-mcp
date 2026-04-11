#!/bin/bash
# Process raw sessions from raw_data into processed_data model.

set -e

echo "🏊 Swimming Analysis MCP - Processing Raw Sessions"
echo ""

# 为crontab设置环境变量
export PATH="/usr/local/bin:/usr/bin:/bin:/usr/local/sbin:/usr/sbin"
export SHELL=/bin/bash
export LANG=en_US.UTF-8
export LC_ALL=en_US.UTF-8

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Check UV installation
if ! command -v uv &> /dev/null; then
    echo "❌ UV is not installed"
    echo "Please install UV first:"
    echo "  curl -LsSf https://astral.sh/uv/install.sh | sh"
    exit 1
fi

# 设置环境变量
export PYTHONPATH="$SCRIPT_DIR/..:$PYTHONPATH"

echo "📁 工作目录: $(pwd)"
echo "🐍 使用 UV 运行数据处理脚本"
echo ""

# 运行数据处理脚本
uv run python process_sessions.py 

# 记录处理状态
EXIT_CODE=$?
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

if [ $EXIT_CODE -eq 0 ]; then
    echo ""
    echo "✅ 数据处理完成于 $TIMESTAMP"
else
    echo ""
    echo "❌ 数据处理失败于 $TIMESTAMP (退出码: $EXIT_CODE)"
fi

exit $EXIT_CODE