# Swimming Analysis MCP

个人游泳数据分析智能体 - 基于 MCP (Model Context Protocol) 的游泳数据分析系统

## 项目简介

这是一个私人项目，用于分析和跟踪个人游泳训练数据。支持多种数据库后端（SQLite、PostgreSQL、MySQL），提供数据存储、处理和分析功能。

## 功能特性

- ✅ 多数据库支持（SQLite/PostgreSQL/MySQL）
- ✅ 跨数据库架构（Schema）兼容
- ✅ 游泳训练数据记录
- ✅ 心率区间分析
- ✅ 训练趋势分析
- ✅ 个人基线指标追踪

## 快速开始

### 1. 环境要求

- Python >= 3.13
- [UV](https://github.com/astral-sh/uv) (推荐的包管理器)
- (可选) PostgreSQL 或 MySQL

### 2. 安装 UV
```bash
# macOS/Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"

# 或使用 pip
pip install uv
```

### 3. 项目设置
```bash
# 克隆项目
git clone git@github.com:jmingau/swimming-analysis-mcp.git
cd swimming-analysis-mcp

# 创建虚拟环境
uv venv

# 初始化项目（创建配置文件和目录）
make setup

# 安装依赖（包括开发工具和 PostgreSQL 支持）
make dev

# 或仅安装基础依赖
make install
```

### 4. 配置
```bash
# 编辑环境变量
nano .env

# 编辑数据库配置
nano conf/db.yaml
```

### 5. 初始化数据库
```bash
make init-db
```

### 6. 运行
```bash
# 使用命令行工具
make run

# 或直接运行
uv run swim-mcp --help
```

## 开发指南

### 项目结构
```
swimming-analysis-mcp/
├── conf/                        # 配置文件
├── data/                        # 数据文件（SQLite、上传等）
├── logs/                        # 日志文件
├── docs/                        # 项目文档文件
├── src/swim_mcp/                # 源代码
│   ├── db/                      # 数据库模型和工具
│   ├── services/                # 业务逻辑（ETL、分析、查询）
│   ├── servers/                 # MCP Server 定义（每个文件对应一个服务器）
│   │   ├── monitor.py           # swim 日志信息主服务器
│   │   └── coaching.py          # swim_coach 主服务器
│   ├── handlers/                # MCP 原语（按服务器分组）
│   │   ├── monitor/
│   │   └── coaching/            # swim_coach 服务器的 handlers
│   │       ├── tools/           # MCP Tools
│   │       ├── resources/       # MCP Resources
│   │       └── prompts/         # MCP Prompts
│   ├── skills/                  # 工具的Agent SKILLS
│   │   └── swim_coach/          # swim_coach的 Agent SKILLS
│   ├── api/                     # API 接口模块
│   └── utils/                   # 工具函数
├── tests/                       # 测试文件
└── scripts/                     # 工具脚本
```

### 数据库架构

项目使用三层数据架构：

1. **raw_files** - 原始文件层
  - 存储原始数据文件

2. **raw_data** - 原始数据层
   - 存储未处理的游泳训练原始数据
   - 原始数据文件解析后的原始数据

3. **processed_data** - 处理数据层
   - 维度表（日期、泳池、泳姿、训练类型等）
   - 事实表（训练记录、分段数据、心率区间）

4. **analysis_data** - 分析数据层
   - 周总结、月总结
   - 个人基线指标

### 常用命令
```bash
make help      # 查看所有可用命令
make dev       # 安装开发依赖
make test      # 运行测试
make test-cov  # 运行测试并生成覆盖率报告
make format    # 格式化代码
make lint      # 检查代码
make clean     # 清理生成文件
make shell     # 启动 IPython shell
```

### 依赖管理
```bash
# 添加新依赖
uv add sqlalchemy

# 添加开发依赖
uv add --dev pytest

# 添加可选依赖
uv add --optional postgres psycopg2-binary

# 同步依赖
make sync

# 更新所有依赖
uv lock --upgrade
```

### 运行脚本
```bash
# 使用 uv run 运行 Python 脚本
uv run python scripts/init_db.py

# 或使用 make 命令
make init-db
```

## UV 的优势

相比传统的 pip + venv，UV 提供：

- ⚡ **极快的速度** - 比 pip 快 10-100 倍
- 🔒 **确定性构建** - 锁定文件保证环境一致性
- 🎯 **简单易用** - 一个命令完成所有操作
- 🐍 **Python 版本管理** - 自动管理 Python 版本
- 📦 **更好的依赖解析** - 智能解决依赖冲突

## 技术栈

- **包管理**: UV
- **Python**: 3.13+
- **ORM**: SQLAlchemy 2.0+
- **数据库**: SQLite (开发) / PostgreSQL (生产)
- **配置**: YAML + python-dotenv
- **测试**: pytest
- **代码质量**: black, ruff

## 故障排除

### UV 找不到命令

确保 UV 在您的 PATH 中：
```bash
# 查看 UV 版本
uv --version

# 如果找不到，重新安装
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 依赖冲突
```bash
# 清理并重新安装
rm -rf .venv uv.lock
make dev
```

### Python 版本问题
```bash
# UV 会自动安装指定的 Python 版本
# 检查当前 Python 版本
uv run python --version
```