#!/bin/bash
# Sync and parse the raw data files.

set -e

echo "🏊 Swimming Analysis System - Sync Raw Files and Parse them"
echo ""

# 为crontab设置环境变量
export PATH="/usr/local/bin:/usr/bin:/bin:/usr/local/sbin:/usr/sbin"
export SHELL=/bin/bash
export LANG=en_US.UTF-8
export LC_ALL=en_US.UTF-8

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# 设置环境变量
export PYTHONPATH="$SCRIPT_DIR/..:$PYTHONPATH"

echo "📁 工作目录: $(pwd)"
echo ""

# 运行数据处理脚本
echo "🏃‍♀️ 从云端同步原始数据文件"
VENV_PYTHON="$SCRIPT_DIR/../.venv/bin/python3"
"$VENV_PYTHON" sync_raw_files.py --once
echo ""

# 记录同步状态
EXIT_CODE=$?
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

if [ $EXIT_CODE -eq 0 ]; then
    echo ""
    echo "✅ 原始文件同步工作完成于 $TIMESTAMP"
    echo ""
    echo "开始解析原始数据文件"
    "$VENV_PYTHON" run_file_parse.py -c
    CAL_EXIT_CODE=$?
    TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')
    if [ $CAL_EXIT_CODE -eq 0 ]; then
        echo ""
        echo "✅ 原始数据文件解析完成于 $TIMESTAMP"
    else
        echo ""
        echo "❌ 原始数据文件解析失败于 $TIMESTAMP (退出码: $CAL_EXIT_CODE)"
    fi
else
    echo ""
    echo "❌ 原始文件同步工作失败于 $TIMESTAMP (退出码: $EXIT_CODE)"
fi

exit $EXIT_CODE