#!/bin/bash
# Process raw sessions from raw_data into processed_data model.

set -e

echo "🏊 Swimming Analysis MCP - Processing Raw Sessions and Calculating PB"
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
echo "🏃‍♀️ 运行处理手动上传的游泳数据"
VENV_PYTHON="$SCRIPT_DIR/../.venv/bin/python3"
"$VENV_PYTHON" process_raw_sessions.py -c
echo ""

echo "🏃‍♀️ 运行处理自动解析的游泳数据"
"$VENV_PYTHON" process_auto_sessions.py -c
echo ""

# 记录处理状态
EXIT_CODE=$?
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

if [ $EXIT_CODE -eq 0 ]; then
    echo ""
    echo "✅ 数据处理完成于 $TIMESTAMP"
    echo ""
    echo "开始处理个人基准指标数据计算"
    "$VENV_PYTHON" calculate_personal_baseline.py -c
    CAL_EXIT_CODE=$?
    TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')
    if [ $CAL_EXIT_CODE -eq 0 ]; then
        echo ""
        echo "✅ 个人基准指标数据计算完成于 $TIMESTAMP"
    else
        echo ""
        echo "❌ 个人基准指标数据计算失败于 $TIMESTAMP (退出码: $CAL_EXIT_CODE)"
    fi
else
    echo ""
    echo "❌ 数据处理失败于 $TIMESTAMP (退出码: $EXIT_CODE)"
fi

exit $EXIT_CODE