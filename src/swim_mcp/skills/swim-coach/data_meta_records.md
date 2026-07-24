# Data Meta — Records Queries

`get_swim_records`、`get_swim_records_by_ids`、`get_swim_records_segments`、`get_swim_best_records` 工具的返回数据结构说明。

---

## get_swim_records → SwimRecord

```
SwimRecord (单个游泳记录)
├── record_date: str                        # 游泳日期 "YYYY-MM-DD"
├── record_number: str                      # 记录编号 "YYYYMMDDHHmmss"，唯一标识，可作为 session_id 使用
│
├── 距离与时间
│   ├── distance_meters: int                # 距离（米），0 表示纯计时训练（如垂直打腿）
│   ├── duration_seconds: float             # 总运动时长（秒，含休息）
│   ├── moving_time_seconds: float          # 移动时间（秒，不含休息），当 distance_meters=0 时，moving_time_seconds 指有效训练累计时间（如垂直打腿的累计打腿时间），rest_time_seconds 指组间休息时间。
│   └── rest_time_seconds: float            # 休息时间（秒）。当 distance_meters=0 时，含义参见 moving_time_seconds 注释。
│
├── 配速与划水效率
│   ├── avg_pace_seconds_per_100m: float    # 平均配速（秒/100m）⚠️ 距离为 0 时为 0.0
│   ├── stroke_count: int                   # 总划水次数，打腿/分解等无划臂训练为 0
│   ├── stroke_distance_cm: int             # 平均划距（厘米），无划臂时为 0
│   ├── stroke_rate: int                    # 平均划频（次/分钟），无划臂时为 0
│   ├── swolf: int                          # 平均 SWOLF 值，无划臂时为 0
│   └── swolf_normalized_25m: int           # 标准化为 25m 池的 SWOLF（近似值），无划臂时为 0
│
├── 心率
│   ├── avg_heart_rate: int                 # 平均心率（bpm）
│   ├── max_heart_rate: int                 # 最大心率（bpm）
│   └── heart_rate_zones: str               # 心率区间分布字符串
│       # 格式："极限无氧区:0%,无氧耐力区:12%,有氧动力区:43%,有氧耐力区:18%,主动恢复区:26%"
│       # 解析：按逗号分割 → 每组 "区间名:百分比%"
│
├── 体能指标
│   ├── calories_burned: int                # 热量消耗（kcal）
│   ├── TSS(s): int                         # 训练压力评分（秒），基于心率/配速的训练负荷
│   ├── EPOC: int                           # 运动后过量氧耗
│   └── PTE: float                          # 峰值训练效果（0.0-5.0），越高强度越大
│
├── 训练环境
│   ├── pool_length: str                    # 泳池长度 "25m" | "50m"
│   └── water_temperature_celsius: int      # 水温（摄氏度）
│
├── 训练分类
│   ├── style_name: str                     # 泳姿：自由泳 | 蛙泳 | 蝶泳 | 仰泳 | 混合泳
│   ├── medley_style: str | None            # 混合泳组合名称，非混合泳时为 None
│   ├── training_type: str                  # 训练类型名称，如 "打腿练习"
│   ├── training_purpose: str | None        # 训练目的，如 "技术打磨"，可能为 None
│   ├── training_intensity: str | None      # 训练强度等级，如 "R3-阈值发展"，可能为 None
│   └── training_plan: str | None           # 所属训练计划名称，可能为 None
│
├── 主观记录
│   └── personal_feeling: str               # 主观感受文字
│
└── 分页信息（返回顶层）
    ├── has_more: bool                      # 是否还有更多记录
    └── next_page_token: str | None         # 下一页分页标记
```

### 数据解析要点

| 字段 | 单位 | 备注 |
|------|------|------|
| `record_number` | - | 14位定长字符 `YYYYMMDDHHmmss`，可直接传入 `get_swim_records_segments` |
| `distance_meters` | 米 | 0 时配速、划水指标均归零 |
| `avg_pace_seconds_per_100m` | 秒/100m | 显示时转换为 `mm'ss` 格式 |
| `swolf_normalized_25m` | - | 50m 池训练时为近似换算值；25m 池时与 `swolf` 相同 |
| `heart_rate_zones` | 字符串 | 按逗号分割，每段格式 `"区间名:百分比%"` |
| `PTE` | - | <2.0 轻松，2.0-3.0 中等，3.0-4.0 挑战，>4.0 高强度 |
| `TSS(s)` | 秒 | 值越大训练负荷越高 |

### 心率区间名称对照

记录使用的颂拓手表将心率划分为五个区间，所有分析和建议均基于此标准：

| 心率范围 | 手表区间名称 | 强度描述 |
|----------|--------------|----------|
| >159 bpm | 极限无氧区 | 冲刺极限强度 |
| 150 - 159 bpm | 无氧耐力区 | 较高强度训练 |
| 141 - 150 bpm | 有氧动力区 | 中等有氧强度 |
| 132 - 141 bpm | 有氧耐力区 | 轻松有氧基础 |
| <132 bpm | 主动恢复区 | 极轻松恢复 |

> **关键说明**：
> - 上表是记录使用的颂拓手表实际设置，是进行心率分析的**唯一权威标准**。
> - 记录详细（`SwimRecord`）的心率区间分布字符串（`heart_rate_zones`）的区间名，都**严格对应上表中的“手表区间名称”**。
> - 禁止使用任何通用心率公式（如“220-年龄”）推导或混淆此分区。

### 零值处理规则

以下字段在**无划臂训练**（打腿、分解练习等）中均为 `0`，表示"不适用"而非"表现极差"：

- `stroke_count`、`stroke_distance_cm`、`stroke_rate`、`swolf`、`swolf_normalized_25m`
- `distance_meters` 为 0 时，`avg_pace_seconds_per_100m` 也是 0.0

### 分析建议

1. 利用 `training_type` 和 `training_purpose` 筛选特定类型记录，结合 `PTE` 和 `avg_heart_rate` 评估训练负荷。
2. `moving_time_seconds` 与 `duration_seconds` 的差值即休息时间，可评估训练间歇结构。
3. `personal_feeling` 结合客观数据可发现"感觉差但数据好"或"感觉好但数据差"的不匹配。
4. `record_number` 可直接用于 `get_swim_records_segments` 查询该次训练的分段详情。

---

## get_swim_records_by_ids → SwimRecord

```
查询参数：
├── record_numbers: list[str]              # 必填，训练记录编号列表，如 ["20260105165300"]
├── page_size: int (可选)                  # 每页记录数，默认100，最大100
└── page_token: str (可选)                 # 分页标记
```

### 数据解析要点

| 字段 | 单位 | 备注 |
|------|------|------|
| `record_number` | - | 14位定长字符 `YYYYMMDDHHmmss`，可直接传入 `get_swim_records_segments` |
| `distance_meters` | 米 | 0 时配速、划水指标均归零 |
| `avg_pace_seconds_per_100m` | 秒/100m | 显示时转换为 `mm'ss` 格式 |
| `swolf_normalized_25m` | - | 50m 池训练时为近似换算值；25m 池时与 `swolf` 相同 |
| `heart_rate_zones` | 字符串 | 按逗号分割，每段格式 `"区间名:百分比%"` |
| `PTE` | - | <2.0 轻松，2.0-3.0 中等，3.0-4.0 挑战，>4.0 高强度 |
| `TSS(s)` | 秒 | 值越大训练负荷越高 |


### 返回结构

与 `get_swim_records → SwimRecord` **完全相同**。字段定义、单位、零值规则、分析建议均参见上方 `get_swim_records` 条目。

### 逻辑说明
- 传入 `record_numbers` 后，忽略所有基于时间、泳姿、训练类型等过滤条件。
- 支持最多 1000 个编号，超出报错。
- 分页方式：对编号去重并按时间排序，然后截取当前页需要的子集查询数据库，避免大范围扫描。

### 使用场景
- 从 `get_swim_best_records` 返回的 `best_time_session_id` / `best_moving_time_session_id` 反查完整记录。
- 从 `query_swimming_performance`（泳姿表现）的 `best_*_session_id` 字段追溯具体训练。

---

## get_swim_records_segments → SwimSegment

```
查询参数：
├── record_numbers: list[str]              # 必填，记录编号列表，如 ["20260112171100", "20260116171800"]
├── page_size: int (可选)                  # 每页返回的最多分段数
└── page_token: str (可选)                 # 分页标记

SwimSegment (单个分段记录)
├── record_number: str                     # 所属训练记录的编号 "YYYYMMDDHHmmss"
├── start_time: datetime                   # 分段开始时间，格式："YYYY-MM-DD HH:mm:ss"
├── end_time: datetime                     # 分段结束时间，格式："YYYY-MM-DD HH:mm:ss"
├── group_number: int                      # 所属训练组编号，如是持续游，则所有分段都为 1，间歇游则从 1 开始递增
├── segment_number: int                    # 分段序号（从 1 开始）
├── segment_type: str                      # 分段类型："基本" | "聚合" | "手动"
│   # "基本"：手表原始记录的每一圈（通常 25m 或 50m），由自动转身检测触发
│   # "聚合"：将多个基本圈按固定距离合并的分组（如每 150m 一组）
│   # "手动"：用户手动按键记录的分段，常见于打腿练习、分解训练、时间训练等
│
├── segment_distance: int                  # 该分段距离（米），时间训练时为 0
├── segment_duration: float                # 该分段用时（秒）
├── segment_swim_style: str                # 该分段泳姿/混合标识
│   # 单项泳姿："自由泳" | "蛙泳" | "蝶泳" | "仰泳"
│   # 混合泳："混合泳-自蛙" | "混合泳-标准" 等
│   # 手动训练可能带动作名，如 "蝶泳-垂直打腿"
│
├── segment_avg_pace_per_100m: float       # 该分段配速（秒/100m），距离为 0 时为 0.0
├── segment_stroke_count: int              # 该分段划水次数，0 表示无划臂训练
│
├── 划水效率（无划臂训练时为 0）
│   ├── segment_swolf: int                 # 该分段 SWOLF 值，0 表示不适用
│   ├── segment_stroke_distance_cm         # 该分段划水距离（厘米），0 表示不适用
│   └── segment_stroke_rate: int           # 该分段划频（次/分钟），0 表示不适用
│
└── 心率（未提供时为 0）
    ├── segment_heart_rate: int            # 该分段平均心率（bpm）
    └── segment_max_heart_rate: int        # 该分段最大心率（bpm）

返回顶层：
├── records: list[SwimSegment]
├── has_more: bool
└── next_page_token: str | None
```

### 分段类型说明

| 类型 | 触发方式 | 典型场景 | 距离 |
|------|------|------|------|
| `基本` | 手表自动检测转身 | 普通游泳每圈（25m/50m） | 通常为池长 |
| `聚合` | 系统合并多个基本段 | 长距离阶段分析（如每 150m 一组） | 50m-200m 不等 |
| `手动` | 用户按键记录 | 打腿练习、分解训练、垂直打腿等 | 可为 0（纯计时训练） |

### 零值处理规则

| 场景 | 归零字段 | 原因 |
|------|------|------|
| 打腿/分解训练 | `segment_swolf`, `segment_stroke_rate` | 无划臂动作，不适用 |
| 时间训练（无距离） | `segment_distance`, `segment_pace`, `segment_swolf`, `segment_stroke_rate` | 距离为 0，无法计算 |
| 心率未采集 | `segment_heart_rate`, `segment_max_heart_rate` | 手表未记录或数据缺失 |

`0` 是"不适用"或"未采集"，而非"表现极差"。

### 分析建议

1. **逐圈分析**：用 `segment_type="基本"` 查看配速稳定性、逐圈划频变化、心率上升曲线。
2. **阶段分析**：用 `segment_type="聚合"` 对比各阶段配速和心率，评估体能分配。
3. **技术练习**：`segment_type="手动"` 时 SWOLF/划频为 0 属正常，重点关注配速趋势。
4. **配速-心率关系**：配速稳定而心率持续攀升提示有氧能力瓶颈；两者同步下降提示主动降速。
5. 混合泳分段中 `segment_stroke` 携带泳姿信息，可对比不同泳姿段落的效率差异。

---

## get_swim_best_records → BestRecord

```
查询参数：
├── strokes: list[str] (可选)             # 泳姿过滤，如 ["自由泳", "蛙泳"]
├── pool_length: str (可选)               # 池长过滤，"25m" | "50m"
├── distance_expr: tuple (可选)           # 距离条件，格式：(">=", 1500) 或 ("=", 200)
├── page_size: int (可选)
└── page_token: str (可选)

BestRecord (单条最佳记录)
├── stroke: str                           # 泳姿
├── distance_meters: int                  # 基准距离（米），如 50, 100, 200, 400, 800, 1500
├── pool_length: str                      # "25m" | "50m"
│
├── 最佳总用时（含转身）
│   ├── best_time_seconds: float           # 最佳总用时（秒）
│   ├── best_time_date: str                # 创造最佳用时的日期 "YYYY-MM-DD"
│   ├── best_time_session_id: str          # 对应训练记录编号，可传入 get_swim_records_segments
│   ├── best_pace_sec_per_100m: float      # 该次训练的平均配速（秒/100m）
│   ├── best_swolf: int | None             # 该次训练的 SWOLF，无划臂时为 null
│   └── best_time_training_type: str | None  # 创造 PB 时的训练类型名称
│
├── 最佳移动时间（纯游进效率，可能来自不同训练）
│   ├── best_moving_time_seconds: float    # 全局最佳移动时间（秒），不含转身损耗
│   ├── best_moving_time_date: str
│   └── best_moving_time_session_id: str   # 可传入 get_swim_records_segments
│
└── 分页信息（返回顶层）
    ├── has_more: bool
    └── next_page_token: str | None
```

### 重要规则

1. **仅持续游**：仅统计 `training_category` 为"持续游"的训练，热身/练习/放松不纳入。
2. **混合泳仅标准**：混合泳 PB 仅针对标准组合（蝶仰蛙自），自由组合不纳入。
3. **池长隔离**：25m 与 50m 成绩各自独立，不跨池对比。
4. **同值取早**：多次成绩相同时取日期最早的记录。

### 分析建议

1. **成绩锚点**：用 PB 作为基准，对比近期配速趋势，判断当前水平距 PB 的距离。
2. **转身效率诊断**：`best_time_seconds` 与 `best_moving_time_seconds` 的差值即转身损耗潜力。
3. **技术背景追溯**：通过 `best_time_session_id` → `get_swim_records_segments` 查看 PB 时的逐圈数据。
4. **空缺分析**：某泳姿/距离无 PB 记录，说明该专项缺乏持续游训练，可作为制定计划的依据。
