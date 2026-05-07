# Data Meta — Swimming Coach MCP

工具返回数据的结构说明，供 Agent 正确解析和呈现数据使用。

---

## query_swimming_performance

### performance_type = "stroke" → StrokePerformance

```
StrokePerformance
├── query_period_start: str              # 查询开始日期 "YYYY-MM-DD"
├── query_period_end: str                # 查询结束日期 "YYYY-MM-DD"
├── stroke: str                          # 泳姿：自由泳 | 蛙泳 | 蝶泳 | 仰泳 | 混合泳
├── sessions_count: int                  # 总训练次数
├── total_distance_meters: int           # 总距离（米）
├── total_duration_seconds: float        # 总时长（秒）⚠️ 含休息时间
├── total_moving_duration: float         # 纯游动时长（秒）⚠️ 为 0 时配速基于 total_duration 计算
├── total_calories: int                  # 总热量（kcal）
│
├── distance_sessions_distribution: list[dict]
│   # 该泳姿各单次距离的训练次数分布，按 distance_meters 降序
│   # 格式：[{"distance_meters": 1500, "sessions": 8}, {"distance_meters": 1000, "sessions": 3}]
│
├── by_pool: list[PoolTechMetrics]
│   # 按泳池长度（25m / 50m）拆分的技术指标，见下方 PoolTechMetrics
│
└── medley_compositions: list[dict] | None
    # 仅 stroke="混合泳" 时非空
    # 格式：[
    #   {
    #     "combination_name": "自蛙 (125+25)",
    #     "description": "125米自由泳、25米蛙泳",
    #     "sessions_count": 4,
    #     "total_distance_meters": 4950
    #   }
    # ]
```

#### PoolTechMetrics（嵌套于 by_pool）

```
PoolTechMetrics
├── pool_length: str                     # "25m" 或 "50m"
├── sessions_count: int
├── total_distance_meters: int
│
├── 配速 Pace
│   ├── avg_pace_sec_per_100m: float | None    # 秒/100m ⚠️ 需转换显示
│   ├── best_pace_sec_per_100m: float | None   # 历史最佳配速（秒/100m）
│   ├── best_pace_date: str | None             # "YYYY-MM-DD"
│   ├── best_pace_session_id: str | None       # 可传入 get_swim_records_segments
│   └── pace_trend: str | None                 # 如 "improving (-3.2s/100m)" | "declining (+1.5s/100m)" | "stable"
│
├── 划水效率 Stroke Efficiency
│   ├── avg_stroke_rate: float | None          # 划频（次/分钟）
│   ├── avg_stroke_distance_cm: float | None   # 平均划距（厘米）
│   ├── best_stroke_distance_cm: float | None  # 最佳划距（厘米）
│   ├── best_stroke_distance_date: str | None
│   ├── best_stroke_distance_session_id: str | None
│   └── stroke_distance_trend: str | None      # 如 "improving (+5cm)"
│
└── SWOLF
    ├── avg_swolf: int | None                  # 平均 SWOLF（次数+秒数，越低越好）
    ├── best_swolf: int | None                 # 历史最佳 SWOLF
    ├── best_swolf_date: str | None
    ├── best_swolf_session_id: str | None
    └── swolf_trend: str | None                # 如 "improving (-2 points)"
```

#### 数据解析要点

| 字段 | 单位 | 显示转换 |
|------|------|----------|
| `avg_pace_sec_per_100m` | 秒/100m | `125.4` → `2'05"` |
| `total_duration_seconds` | 秒 | `3600` → `1小时` / `60'00"` |
| `avg_stroke_rate` | 次/分钟 | 直接显示，如 `24次/分` |
| `avg_stroke_distance_cm` | 厘米 | 直接显示，如 `148cm` |
| `avg_swolf` | 无单位 | 越低越好，参考值：蛙泳<45，自由泳<35 |
| `pace_trend` | 字符串 | 直接展示，负数=进步，正数=退步 |

#### 分析建议优先级

当 `by_pool` 存在多个池长数据时：
1. 优先分析训练次数更多的池长
2. 25m 与 50m 配速不可直接对比（泳池转身次数不同）
3. SWOLF 在 25m 池中通常低于 50m（转身蹬壁加速影响）

#### 下钻查询路径

```
best_pace_session_id / best_swolf_session_id
    └─→ get_swim_records_segments(record_numbers=[session_id])
            └─→ 查看该次训练的分段详情（配速、心率、划频按圈分布）
```

---

## query_swimming_performance

### performance_type = "training_type" → TrainingTypePerformance

```
TrainingTypePerformance
├── query_period_start: str               # 查询开始日期 "YYYY-MM-DD"
├── query_period_end: str                 # 查询结束日期 "YYYY-MM-DD"
├── training_type: str                    # 训练类型名称，如 "活动后放松"
├── purpose: str                          # 训练目的，如 "积极恢复"
├── category: str                         # 活动大类：热身 | 持续游 | 练习 | 放松 | 其他
├── sessions_count: int                   # 该类型的训练次数
├── total_distance_meters: int            # 总距离（米）
├── total_duration_seconds: float         # 总时长（秒，含休息）
├── total_moving_duration: float          # 纯移动时间（秒，不含休息）
├── total_calories: int                   # 总热量（kcal）
│
├── avg_heart_rate: int | None            # 时间加权平均心率（bpm），基于各次训练的移动时间加权
├── max_heart_rate: int | None            # 所有训练记录中的瞬时最高心率（bpm）
├── heart_rate_zone_pct: dict[str,float] | None  # 五区间时间占比（%）
│   # 键名固定：主动恢复区 | 有氧耐力区 | 有氧动力区 | 无氧耐力区 | 极限无氧区
│   # 示例：{"主动恢复区": 24.0, "有氧耐力区": 34.5, "有氧动力区": 28.9, "无氧耐力区": 9.8, "极限无氧区": 2.8}
│   # 总和约 100%，缺失区间可能返回 0
│
└── strokes_summary: list[dict]
    # 该训练类型下各泳姿的宏观摘要（不嵌套完整泳姿表现）
    # 每个元素：
    # {
    #   "stroke": "仰泳",
    #   "sessions": 12,
    #   "distance": 1950,
    #   "avg_stroke_distance_cm": 175       # 注意：仅保留划距，无 SWOLF/配速（池长敏感指标应在 StrokePerformance 中按池长查看）
    # }
```

#### 数据解析要点

| 字段 | 单位 | 说明 |
|------|------|----------|
| `avg_heart_rate` | bpm | 时间加权，更准确反映训练负荷 |
| `max_heart_rate` | bpm | 瞬时最高值，直接取各次记录 max 的最大值 |
| `heart_rate_zone_pct` | % | 各区间占比，可用于评估训练强度分布 |
| `strokes_summary[].avg_stroke_distance_cm` | cm | 划距是该层唯一的技术效率指标，避免跨池长混用 SWOLF/配速 |

#### 分析建议

1. 此视图不区分泳池长度（25m/50m），如需按池长分析技术指标，请使用泳姿表现查询 (`performance_type="stroke"`)。
2. 心率区间分布是宏观负荷评估的核心，结合 `purpose` 可判断该类型训练是否达成了预期强度（如放松类应有氧为主）。
3. `strokes_summary` 仅展示各泳姿的参与情况与划距变化，配速和 SWOLF 趋势应通过泳姿表现查询进一步下钻。

---

## query_swimming_performance

### performance_type = "training_plan" → TrainingPlanPerformance

```
TrainingPlanPerformance
├── training_plan: str                    # 训练计划名称
├── plan_status: str                      # 状态：进行中 | 已完成 等
├── plan_weeks: int                       # 计划总周数
│
├── query_period_start: str               # 查询开始日期 "YYYY-MM-DD"
├── query_period_end: str                 # 查询结束日期 "YYYY-MM-DD"
├── query_period_days: int                # 查询区间总天数
├── training_weeks: int                   # 查询区间内跨越的 ISO 周数
├── training_days: int                    # 查询区间内有实际训练的天数
│
├── sessions_count: int                   # 查询区间内总训练次数
├── total_distance_meters: int            # 总距离（米）
├── total_duration_seconds: float         # 总时长（秒，含休息）
├── total_moving_duration: float          # 总移动时间（秒，不含休息）
├── total_calories: int                   # 总热量（kcal）
│
└── training_types: list[dict]
    # 各训练类型的宏观摘要（不嵌套完整 TrainingTypePerformance）
    # 每个元素：
    # {
    #   "type": "活动后放松",
    #   "purpose": "积极恢复",
    #   "category": "放松",
    #   "sessions": 14,
    #   "distance": 2150,
    #   "duration_seconds": 4838.2
    # }
```

#### 数据解析要点

| 字段 | 说明 |
|------|----------|
| `training_weeks` | 查询区间跨越的 ISO 周数，用于计算周均训练量 |
| `training_days` | 实际训练天数，可算出训练频率（如 12 天/32 天） |
| `training_types` | 仅含总体摘要，不包含各类型的内部心率或泳姿细节 |

#### 分析建议

1. 先用计划表现了解整体负荷和完成度，再对具体训练类型或泳姿调用对应查询工具深入分析。
2. 对比 `total_duration_seconds` 与 `total_moving_duration` 的差异可评估休息/间歇占比。
3. 结合 `plan_weeks` 和已完成的 `training_weeks` 可判断计划进度。

---

## query_swimming_summary

### summary_type = "weekly_summary" → WeeklySummary

```
WeeklySummary
├── start_date: str                        # 周开始日期（周一）"YYYY-MM-DD"
├── end_date: str                          # 周结束日期（周日）"YYYY-MM-DD"
├── total_sessions: int                    # 本周总训练次数
├── training_days: int                     # 本周有训练的天数
├── total_distance: int                    # 总距离（米）
├── total_duration: float                  # 总训练时长（秒，含休息）
├── total_moving_duration: float           # 总移动时间（秒，不含休息）
├── total_calories: int                    # 总热量（kcal）
├── avg_heart_rate: int                    # 本周时间加权平均心率（bpm）
├── avg_pace_sec_per_100m: float           # 平均配速（秒/100m）
│   # 计算方式：total_moving_duration / (total_distance / 100)
│   # ⚠️ 这是跨泳姿、跨池长的宏观值，不应用于精确技术对比
│
├── stroke_summary: dict                   # 泳姿宏观分布
│   # ⚠️ 此处为 dict 格式（按泳姿名索引），与 TrainingTypePerformance 中的 strokes_summary（list 格式）结构不同
│   # 格式：{
│   #   "自由泳": {"distance": 5000, "sessions": 8, "avg_stroke_distance_cm": 182},
│   #   "蛙泳": {"distance": 3000, "sessions": 4, "avg_stroke_distance_cm": 193}
│   # }
│
├── distance_sessions_distribution: list[dict]
│   # 本周各单次距离的训练次数分布，按 distance_meters 降序
│   # 格式：[{"distance_meters": 1500, "sessions": 2}, {"distance_meters": 400, "sessions": 5}]
│
└── updated_at: str                        # 更新时间 "YYYY-MM-DD HH:MM:SS"
```

#### 数据解析要点

| 字段 | 单位 | 说明 |
|------|------|----------|
| `start_date` | date | 查询时需用周一日期，如 "2026-03-02" |
| `avg_pace_sec_per_100m` | 秒/100m | 仅作宏观参考，不按泳姿或池长拆分 |
| `distance_sessions_distribution` | - | 反映本周训练距离结构 |
| `strokes_summary[].avg_stroke_distance_cm` | cm | 划距，该层唯一的技术效率指标 |

#### 分析建议

1. 周度表定位是"这周游得怎样"的宏观健康快照，不包含泳姿或池长级别的技术细节（SWOLF、划频、配速趋势等）。
2. 如需深入分析某个泳姿的技术趋势，请使用泳姿表现查询 (`performance_type="stroke"`)。
3. `training_days` 与 `total_sessions` 的比值（≤1）可反映单日多次训练的习惯。

### summary_type = "monthly_summary" → MonthlySummary

```
MonthlySummary
├── month_date: str                        # 月份日期（每月1日）"YYYY-MM-01"
├── total_sessions: int                    # 本月总训练次数
├── training_days: int                     # 本月有训练的天数
├── total_distance: int                    # 总距离（米）
├── total_duration: float                  # 总训练时长（秒，含休息）
├── total_moving_duration: float           # 总移动时间（秒，不含休息）
├── total_calories: int                    # 总热量（kcal）
├── avg_heart_rate: int                    # 本月时间加权平均心率（bpm）
├── avg_training_frequency_per_week: float # 平均周训练次数
│   # = total_sessions / (本月天数 / 7)
│
├── max_interval_days: int                 # 两次训练之间最长间隔天数
├── training_day_distribution: dict        # 训练日在星期几的分布
│   # 格式：{"monday": 3, "wednesday": 2, "friday": 4, "saturday": 1}
│   # 注意：统计的是训练日（去重），不是训练次数
│
├── stroke_summary: dict                   # 泳姿宏观分布
│   # ⚠️ 此处为 dict 格式（按泳姿名索引），与 TrainingTypePerformance 中的 strokes_summary（list 格式）结构不同
│   # 格式：{"自由泳": {"distance": 5000, "sessions": 8, "avg_stroke_distance_cm": 182}, ...}
│
├── distance_sessions_distribution: list[dict]
│   # 本月各单次距离的训练次数分布，按 distance_meters 降序
│   # 格式：[{"distance_meters": 1500, "sessions": 6}, ...]
│
├── pace_trend_analysis: str               # ⚠️ 历史分析快照
│   # 由大模型基于当月数据生成的配速趋势分析文字
│   # 仅用于纵向回顾历史。分析当前状态时，禁止将其作为数据依据，必须调用实时查询工具。
│
├── progress_highlights: str               # ⚠️ 历史分析快照
│   # 由大模型基于当月数据生成的进步亮点
│   # 仅用于纵向回顾历史。分析当前状态时，禁止将其作为数据依据，必须调用实时查询工具。
│
├── existing_issues: str                   # ⚠️ 历史分析快照
│   # 由大模型基于当月数据生成的存在问题
│   # 仅用于纵向回顾历史。分析当前状态时，禁止将其作为数据依据，必须调用实时查询工具。
│
├── analysis_generated_at: str             # 上述三个分析字段的生成时间
│   # 格式："YYYY-MM-DD HH:MM:SS"
│
├── analysis_model_version: str            # 生成分析所用的大模型版本标识
│   # 示例："DeepSeek-V3"
│
└── updated_at: str                        # 本行数据最后更新时间
```

#### 数据解析要点

| 字段 | 单位 | 说明 |
|------|------|----------|
| `month_date` | date | 固定为每月1日，查询时用 "YYYY-MM-01" 格式 |
| `training_day_distribution` | 次数 | 小写星期几名称，统计的是训练日（去重后计数） |
| `pace_trend_analysis` | - | 历史快照，禁止用于当前状态分析，仅供历史纵向回顾 |
| `progress_highlights` | - | 历史快照，当前表现分析必须重新调用实时查询工具 |
| `existing_issues` | - | 同上，可用于纵向对比历史评价或发现长期重复问题，但不可替代实时分析 |

#### 分析建议

1. 月度表比周度表多出训练规律指标（`training_day_distribution`、`max_interval_days`、`avg_training_frequency_per_week`），适合评估训练节奏是否健康。
2. `progress_highlights`、`existing_issues` 和 `pace_trend_analysis` 是调用大模型生成后存入的文本，阅读它们可以了解上月总结，但**做当前诊断时必须重新基于实时数据**。
3. 月度表同样不包含池长级别的技术指标（SWOLF/划频/配速趋势），需要下钻时请使用泳姿表现查询。
4. 通过 `max_interval_days` 可以快速发现是否有过长的训练空白期（如超过 7 天），这可能是状态波动的线索。
5. `pace_trend_analysis` 提供了上个月的配速变化回顾，可与当月实时配速趋势对比，判断训练效果是否延续。

### 与表现查询模型的关系

| 模块 | 覆盖范围 | 职责 |
|------|------|----------|
| 周/月度汇总表 | 固定日历周期 | 宏观健康快照，不涉及池长区分和技术细节 |
| 泳姿表现查询 | 任意时间段 × 泳姿 × 池长 | 精确技术指标和趋势，用于实时深度分析 |
| 训练类型表现查询 | 任意时间段 × 训练类型 | 各类训练的负荷、心率、泳姿参与情况 |
| 计划表现查询 | 按训练计划筛选 | 计划完成度和总体负荷 |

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
│   ├── moving_time_seconds: float          # 移动时间（秒，不含休息）
│   └── rest_time_seconds: float            # 休息时间（秒）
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
│   └── personal_feeling: str               # 主观感受文字，如 "良好" 或更详细描述
│
└── 分页信息（返回顶层）
    ├── has_more: bool                      # 是否还有更多记录
    └── next_page_token: str | None         # 下一页分页标记，传入 get_swim_records 继续获取
```

### 数据解析要点

| 字段 | 单位 | 备注 |
|------|------|------|
| `record_number` | - | 14位定长字符，格式 `YYYYMMDDHHmmss`，可作为最佳成绩等查询的追溯 ID |
| `distance_meters` | 米 | 0 时表示该训练无有效游进距离（如垂直打腿），此时配速、划水指标均归零 |
| `avg_pace_seconds_per_100m` | 秒/100m | 显示时应转换为 `mm'ss` 格式，距离为 0 时该值为 0.0 |
| `swolf` | - | 0 时表示该训练无划臂（打腿/分解），不适用 SWOLF 评估 |
| `swolf_normalized_25m` | - | 若训练在 50m 池进行，此值为近似换算值；若在 25m 池，此值与 swolf 相同 |
| `stroke_count` | 次 | 0 时表示无划臂训练 |
| `stroke_distance_cm` | cm | 0 时表示无划臂训练 |
| `stroke_rate` | 次/分钟 | 0 时表示无划臂训练 |
| `heart_rate_zones` | 字符串 | 需按逗号解析，每段格式 `"Zone:Percent%"` |
| `PTE` | - | < 2.0 轻松，2.0-3.0 中等，3.0-4.0 挑战，> 4.0 高强度 |
| `TSS(s)` | 秒 | 训练压力评分，值越大训练负荷越高 |
| `personal_feeling` | - | 自由文本，可能包含当日状态、遇到问题等主观信息 |

### 零值处理规则

以下字段在**无划臂训练**（打腿、分解练习等）中均为 `0`：

- `stroke_count`、`stroke_distance_cm`、`stroke_rate`
- `swolf`、`swolf_normalized_25m`
- `distance_meters` 为 0 时，`avg_pace_seconds_per_100m` 也是 0.0

分析时应注意：**0 表示不适用，而非"表现极差"**。

### 分析建议

1. 利用 `training_type` 和 `training_purpose` 筛选特定类型的训练记录，结合 `PTE` 和 `avg_heart_rate` 评估训练负荷是否达成预期。
2. `moving_time_seconds` 与 `duration_seconds` 的差值即休息时间，可用于评估训练间歇结构。
3. `personal_feeling` 是主观指标，结合客观数据可发现"感觉差但数据好"或"感觉好但数据差"的不匹配，这是调整训练的重要线索。
4. 分页通过 `has_more` 和 `next_page_token` 实现，需连续请求直到 `has_more` 为 `false`。
5. `record_number` 可直接用于 `get_swim_records_segments` 查询该次训练的分段详情。

---

## get_swim_records_segments → SwimSegment

```
查询参数：
├── record_numbers: list[str]              # 必填，记录编号列表，如 ["20260112171100", "20260116171800"]
├── page_size: int (可选)                  # 每页返回的最多分段数，默认值按工具设定
└── page_token: str (可选)                 # 分页标记，传入上一页返回的 next_page_token 继续获取

SwimSegment (单个分段记录)
├── record_number: str                     # 所属训练记录的编号 "YYYYMMDDHHmmss"
├── segment_number: int                    # 分段序号（从 1 开始）
├── segment_type: str                      # 分段类型："基本" | "聚合" | "手动"
│   # "基本"：手表原始记录的每一圈（通常 25m 或 50m），由自动转身检测触发
│   # "聚合"：将多个基本圈按固定距离合并的分组（如每 150m 一组）
│   # "手动"：用户手动按键记录的分段，常见于打腿练习、分解训练、时间训练等
│
├── segment_distance: int                  # 该分段距离（米），时间训练（纯打腿等）时为 0
├── segment_duration: float                # 该分段用时（秒）
├── segment_stroke: str                    # 该分段泳姿/混合标识
│   # 单项泳姿："自由泳" | "蛙泳" | "蝶泳" | "仰泳"
│   # 混合泳："混合泳-自蛙" | "混合泳-标准" 等
│   # 手动训练可能带动作名，如 "蝶泳-垂直打腿"
│
├── segment_pace: float                    # 该分段配速（秒/100m），距离为 0 时为 0.0
│
├── 划水效率（无划臂训练时为 0）
│   ├── segment_swolf: int                 # 该分段 SWOLF 值，0 表示不适用
│   └── segment_stroke_rate: int           # 该分段划频（次/分钟），0 表示不适用
│
└── 心率（未提供时为 0）
    ├── segment_heart_rate: int            # 该分段平均心率（bpm）
    └── segment_max_heart_rate: int        # 该分段最大心率（bpm）

返回顶层：
├── records: list[SwimSegment]             # 本次返回的分段列表
├── has_more: bool                         # 是否还有更多分段
└── next_page_token: str | None            # 下一页分页标记
```

### 数据解析要点

| 字段 | 单位 | 备注 |
|------|------|------|
| `segment_type` | - | `"基本"` 为圈级数据，`"聚合"` 为合并后的阶段数据，`"手动"` 为人工标记的分段 |
| `segment_distance` | 米 | 手动分段中打腿/时间训练等纯计时项目可能为 0 |
| `segment_pace` | 秒/100m | 显示时应转换为 `mm'ss` 格式；距离为 0 时为 0.0 |
| `segment_swolf` | - | 无划臂训练（打腿/分解）时为 `0`，表示不适用 |
| `segment_stroke_rate` | 次/分钟 | 无划臂训练时为 `0`，表示不适用 |
| `segment_heart_rate` | bpm | 未提供时为 `0` |
| `segment_stroke` | - | 混合泳分段会标注组合简称，如 `"混合泳-自蛙"` |

### 分段类型说明

| 类型 | 触发方式 | 典型场景 | 距离 |
|------|------|------|------|
| `基本` | 手表自动检测转身 | 普通游泳每圈（25m/50m） | 通常为池长 |
| `聚合` | 系统合并多个基本段 | 长距离阶段分析（如每 150m 一组） | 50m-200m 不等 |
| `手动` | 用户按键记录 | 打腿练习、分解训练、垂直打腿等 | 可为 0（纯计时训练） |

### 分段有效性说明

一个分段被视为**有效分段**，必须满足以下**任一条件**：

- **常规分段**：同时包含距离（> 0）和用时（> 0）
- **时间训练分段**：包含用时（> 0）但距离为 0（如"25秒垂直打腿"）

如果备注中既不满足常规也不满足时间训练条件，则该条不产生分段数据。

### 零值处理规则

| 场景 | 归零字段 | 原因 |
|------|------|------|
| 打腿/分解训练 | `segment_swolf`, `segment_stroke_rate` | 无划臂动作，不适用 |
| 时间训练（无距离） | `segment_distance`, `segment_pace`, `segment_swolf`, `segment_stroke_rate` | 距离为 0，配速等无法计算 |
| 心率未采集 | `segment_heart_rate`, `segment_max_heart_rate` | 手表未记录或数据缺失 |

分析时必须区分：`0` 是"不适用"或"未采集"，而非"表现极差"。

### 查询流程

```
Step 1: get_swim_records(start_date, end_date)
    └→ 获取训练记录列表，提取感兴趣的 record_number

Step 2: get_swim_records_segments(record_numbers=[id1, id2])
    └→ 获取这些训练的分段详情
    └→ 若 has_more 为 true，用 next_page_token 继续获取
```

### 分析建议

1. **逐圈分析**：用 `segment_type="基本"` 的分段，查看配速稳定性、逐圈划频变化、心率上升曲线。
2. **阶段分析**：用 `segment_type="聚合"` 的分段，将长距离训练分成若干阶段，对比各阶段配速和心率，评估体能分配。
3. **技术练习分析**：`segment_type="手动"` 的分段用于分析打腿/分解训练的用时和心率，此时 SWOLF/划频为 0 属正常，重点关注配速趋势而非划水效率。
4. **配速-心率关系**：同一记录中观察各分段配速和心率的同步变化方向——配速稳定而心率持续攀升提示有氧能力瓶颈；配速下降而心率同步下降提示主动降速。
5. 混合泳分段中 `segment_stroke` 携带泳姿信息，可据此对比不同泳姿段落的效率差异。
6. **异常检测**：若基本分段中出现连续两段同名（实际为一圈被误拆），可结合 `segment_stroke` 变化和用时规律判断是否为记录异常。

---

## get_swim_best_records → BestRecord

```
查询参数：
├── strokes: list[str] (可选)             # 泳姿过滤，如 ["自由泳", "蛙泳"]
├── pool_length: str (可选)               # 池长过滤，"25m" | "50m"
├── distance_expr: tuple (可选)           # 距离条件，格式：(">=", 1500) 或 ("=", 200)
├── page_size: int (可选)                 # 每页返回记录数
└── page_token: str (可选)                # 分页标记，传入上一页返回的 next_page_token

BestRecord (单条最佳记录)
├── stroke: str                           # 泳姿：自由泳 | 蛙泳 | 蝶泳 | 仰泳 | 混合泳
├── distance_meters: int                  # 基准距离（米），如 50, 100, 200, 400, 800, 1500
├── pool_length: str                      # 泳池长度 "25m" | "50m"
│
├── 最佳总用时（含转身）
│   ├── best_time_seconds: float           # 最佳总用时（秒）
│   ├── best_time_date: str                # 创造最佳用时的日期 "YYYY-MM-DD"
│   ├── best_time_session_id: str          # 对应训练记录编号，可追溯分段
│   ├── best_pace_sec_per_100m: float      # 该次训练的平均配速（秒/100m）
│   ├── best_swolf: int | None             # 该次训练的 SWOLF，无划臂时为 null
│   └── best_time_training_type: str | None  # 创造 PB 时的训练类型名称，如 "自由泳技术间歇（阈值）"
│
├── 最佳移动时间（纯游进效率极限，可能来自不同训练）
│   ├── best_moving_time_seconds: float    # 全局最佳移动时间（秒），不含转身损耗
│   ├── best_moving_time_date: str         # 创造该移动时间的日期
│   └── best_moving_time_session_id: str   # 对应训练记录编号
│
└── 分页信息（返回顶层）
    ├── has_more: bool                     # 是否还有更多记录
    └── next_page_token: str | None        # 下一页分页标记
```

### 数据解析要点

| 字段 | 单位 | 备注 |
|------|------|------|
| `best_time_seconds` | 秒 | 该泳姿/距离/池长下的历史最快总用时（含转身），是个人成绩的锚点 |
| `best_pace_sec_per_100m` | 秒/100m | 创造 PB 那次训练的全程配速，可用于评估当次的体能分配 |
| `best_swolf` | - | 创造 PB 那次训练的划水效率，较低值通常意味着更好技术 |
| `best_moving_time_seconds` | 秒 | 全局最低移动时间，可能来自非 PB 训练，反映纯游进效率极限 |
| `best_time_session_id` / `best_moving_time_session_id` | - | 可直接传入 `get_swim_records_segments` 下钻分析 |
| `best_time_training_type` | - | 表明 PB 是在何种训练场景下创造，如 "R4-最大摄氧" |

### 重要规则

1. **仅持续游**：此表仅统计 `training_category` 为"持续游"的训练记录，热身、练习、放松类不纳入。
2. **混合泳仅标准**：混合泳 PB 仅针对标准组合（蝶仰蛙自），自由组合（如"自蛙 (125+25)"）不纳入。
3. **池长隔离**：25m 池与 50m 池的成绩各自独立存储，不跨池对比。
4. **最佳用时 vs 移动时间**：`best_time_seconds` 和 `best_moving_time_seconds` 可能来自不同记录，其差值可揭示转身损耗。
5. **同值取早**：若多次训练成绩相同，取日期最早的记录。

### 分析建议

1. **成绩锚点**：用 PB 记录作为基准，对比近期配速趋势（通过 `query_swimming_performance` 获取），判断当前水平距 PB 的距离。
2. **转身效率诊断**：如果 `best_time_seconds` 与 `best_moving_time_seconds` 来自不同记录，差值即转身损耗潜力。例如总用时 PB 5'30，移动时间 PB 5'14，差 16 秒，说明转身可提升。
3. **技术背景追溯**：通过 `best_time_session_id` 查看该次训练的分段详情，分析 PB 时的配速分布、划频稳定性、心率变化，作为目标训练的参照。
4. **训练类型关联**：观察 PB 对应的 `best_time_training_type`，可了解在哪种强度/类型下更容易发挥最佳水平。
5. **空缺分析**：如果某个泳姿/距离组合没有 PB 记录，说明该专项缺乏持续游训练，可作为制定新训练计划的依据。

---

## record_swim_session → SwimSession (Input)

```
SwimSession (单次游泳记录输入)
├── record_date: str (必填)                # 游泳日期时间，格式："YYYY-MM-DD HH:MM:SS"
│   # ⚠️ 唯一约束：同一 record_date 只能存在一条记录
├── swimming_style: str (必填)             # 泳姿，可选：自由泳 | 蛙泳 | 仰泳 | 蝶泳 | 混合泳 | 反蛙泳
├── medley_style: str (可选)               # 混合类型名称，如 "自蛙 (150+25)"，非混合泳时可为空
├── training_type: str (必填)              # 训练项目名称，如 "自由泳技术"
├── training_plan: str (可选)              # 训练计划名称，如 "基础训练计划"
│
├── 距离与时间
│   ├── distance: int                      # 距离（米），如 2000。打腿等计时训练可填 0
│   ├── duration: str                      # 运动时长，格式：mm'ss[.ss]，如 "45'30" 或 "7'56.0"
│   ├── moving_time: str                   # 移动时间，格式同 duration
│   ├── rest_time: str                     # 休息时间，格式同 duration，可能为空
│   └── average_pace: str                  # 平均配速（/100m），格式：mm'ss，如 "2'05"
│
├── 划水效率（无划臂训练时填 0）
│   ├── stroke_rate: int                   # 划频（次/分钟）
│   ├── stroke_distance: int               # 划水距离（cm）
│   ├── stroke_count: int                  # 划水次数
│   └── swolf: int                         # SWOLF 值
│
├── 心率
│   ├── average_heart_rate: int            # 平均心率（bpm）
│   ├── max_heart_rate: int                # 最大心率（bpm）
│   ├── min_heart_rate: int                # 最小心率（bpm）
│   └── heart_rate_zone_distribution: str  # 心率区间分布
│       # 格式：每行一个区间，格式 "范围 : 百分比%, 时间\n"
│       # 示例："141 - 150 : 0%, 00.0\n132 - 141 : 10%, 41.6\n<132 : 90%, 05'51"
│
├── 体能指标
│   ├── calorie_burnt: int                 # 热量消耗（kcal）
│   ├── tss: int                           # 训练压力分数
│   ├── epoc: int                          # 运动后过量氧耗
│   └── pte: float                         # 泳池训练效果（0.0-5.0）
│
├── 训练环境
│   ├── pool_length: str                   # 泳池长度，"25m" | "50m"
│   └── temperature: int                   # 池水温度（摄氏度）
│
└── 主观记录
    ├── personal_feeling: str              # 个人感觉
    └── remark: str                        # 备注信息，自由文本

返回：CoachingResponse
├── success: bool                          # 录入是否成功
├── message: str                           # 结果信息，如 "登记成功！Processed 2 rows"
└── data: any                              # 附加数据（当前为 None）
```

### 数据流转

```
record_swim_session()
    └→ 写入原始数据表
        └→ ELT 处理流程
            └→ 写入数据事实表
                └→ 可在各查询工具中查询
```

**注意：写入后要经过 ELT 处理，才会有查询结果，非实时可用。**

### 字段映射：录入字段与查询返回字段对照

| 录入字段 (SwimSession) | 查询字段 (SwimRecord) | 说明 |
|------|------|------|
| `record_date` | `record_date` | 相同，但录入含时分秒 |
| `swimming_style` | `style_name` | 命名方式不同 |
| `medley_style` | `medley_style` | 相同 |
| `training_type` | `training_type` | 相同 |
| `training_plan` | `training_plan` | 相同 |
| `distance` | `distance_meters` | 命名方式不同 |
| `duration` | `duration_seconds` | 录入为字符串格式 ("mm'ss")，查询为秒数 (float) |
| `moving_time` | `moving_time_seconds` | 同上 |
| `rest_time` | `rest_time_seconds` | 同上 |
| `average_pace` | `avg_pace_seconds_per_100m` | 录入为字符串 ("2'05")，查询为数值 (125.0) |
| `stroke_rate` | `stroke_rate` | 相同 |
| `stroke_distance` | `stroke_distance_cm` | 命名方式不同 |
| `stroke_count` | `stroke_count` | 相同 |
| `swolf` | `swolf` | 相同 |
| `average_heart_rate` | `avg_heart_rate` | 命名方式不同 |
| `max_heart_rate` | `max_heart_rate` | 相同 |
| `min_heart_rate` | - | 仅在原始记录中存在，查询不返回 |
| `heart_rate_zone_distribution` | `heart_rate_zones` | 格式不同：录入为多行区间格式，查询为逗号分隔百分比简版 |
| `calorie_burnt` | `calories_burned` | 命名方式不同 |
| `tss` | `TSS(s)` | 命名方式不同 |
| `epoc` | `EPOC` | 命名方式不同 |
| `pte` | `PTE` | 命名方式不同 |
| `pool_length` | `pool_length` | 相同 |
| `temperature` | `water_temperature_celsius` | 命名方式不同 |
| `personal_feeling` | `personal_feeling` | 相同 |
| `remark` | - | 仅在原始记录中存在 |

### 表字段约束

| 字段 | 数据类型 | 约束 | 说明 |
|------|------|------|-----|
| `record_date` | TIMESTAMP(6) | NOT NULL, UNIQUE | 唯一记录标识 |
| `duration` / `moving_time` / `rest_time` | CHAR(12) | 格式 mm'ss.s | 纯时间字段为 STRING 存储 |
| `average_pace` | CHAR(12) | 格式 mm'ss | 纯pace字段为 STRING 存储 |
| `pool_length` | CHAR(3) | - | 仅 "25m" / "50m" |
| `distance` / `stroke_*` / 心率等 | SMALLINT | - | 均为整数存储 |
| `heart_rate_zone_distribution` | CHAR(200) | - | 定长字符串 |
| `personal_feeling` | CHAR(200) | - | 200 字符上限 |
| `remark` | CHAR(2000) | - | 最长达 2000 字符 |

### 数据完整性规则

| 训练类型 | 必填字段 |
|------|------|
| 常规游泳（含划臂） | `record_date`, `swimming_style`, `training_type`, `duration`, `distance` |
| 计时训练（无距离） | `record_date`, `swimming_style`, `training_type`, `duration` (distance=0) |
| 打腿/分解训练（无划臂） | 同上，`stroke_rate`/`stroke_distance`/`stroke_count`/`swolf` 均设为 0 |

### 操作流程

```
Step 1: 向用户确认所有字段数据（日期、泳姿、训练类型、时长等关键字段）
Step 2: 若 training_type / training_plan 可能为新增项目，先调用 get_training_types / get_training_plans 确认是否已存在
Step 3: 若 medley_style 可能为新增，先调用 get_swim_medley_styles 确认是否已存在
Step 4: 用户明确确认后，执行 record_swim_session 写入
Step 5: 反馈写入结果。写入成功后提醒用户"数据需经 ELT 处理后才可在查询中使用"
```

> ⚠️ **写入规则**：
>
> - 只写入用户提供的字段，禁止编造数据
> - 未经用户明确确认，禁止执行任何写操作
> - 此工具写入原始表，不直接更新事实表或汇总表
> - `record_date` 有时间戳唯一约束，同一条记录会以更新（upsert）方式覆盖，非重复插入

### 注意事项

1. **数据延迟**：写入后需等 ELT 处理完成，才可在查询工具中查到对应记录。不在写入后立即查询验证。
2. **字段命名差异**：录入字段名称与查询返回字段不完全一致（参见映射表），调用此工具时使用录入字段名。
3. **备用渠道**：用户通常使用自动脚本上传数据。大模型应仅在被明确要求时才调用此工具，不要主动建议以此替代用户的常规上传流程。
4. `heart_rate_zone_distribution` **格式**：录入时包含时间信息（如 `"41.6"` 表示 41.6 秒），查询汇总时返回的是百分比格式，结构不同。
5. `min_heart_rate` **仅存于原始表**：查询工具均不返回此字段。
6. `pool_length` **带单位**：务必写 `"25m"` 或 `"50m"`，不能只写数字。