# Data Meta — Performance Queries

`query_swimming_performance` 工具的返回数据结构说明。

---

## performance_type = "stroke" → StrokePerformance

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

### PoolTechMetrics（嵌套于 by_pool）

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

### 数据解析要点

| 字段 | 单位 | 显示转换 |
|------|------|----------|
| `avg_pace_sec_per_100m` | 秒/100m | `125.4` → `2'05"` |
| `total_duration_seconds` | 秒 | `3600` → `1小时` / `60'00"` |
| `avg_stroke_rate` | 次/分钟 | 直接显示，如 `24次/分` |
| `avg_stroke_distance_cm` | 厘米 | 直接显示，如 `148cm` |
| `avg_swolf` | 无单位 | 越低越好，参考值：蛙泳<45，自由泳<35 |
| `pace_trend` | 字符串 | 直接展示，负数=进步，正数=退步 |

### 分析建议

当 `by_pool` 存在多个池长数据时：
1. 优先分析训练次数更多的池长
2. 25m 与 50m 配速不可直接对比（泳池转身次数不同）
3. SWOLF 在 25m 池中通常低于 50m（转身蹬壁加速影响）

### 下钻查询路径

```
best_pace_session_id / best_swolf_session_id
    └─→ get_swim_records_segments(record_numbers=[session_id])
            └─→ 查看该次训练的分段详情（配速、心率、划频按圈分布）
```

---

## performance_type = "training_type" → TrainingTypePerformance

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
    # ⚠️ list 格式，与 WeeklySummary/MonthlySummary 中的 stroke_summary（dict 格式）结构不同
    # 每个元素：
    # {
    #   "stroke": "仰泳",
    #   "sessions": 12,
    #   "distance": 1950,
    #   "avg_stroke_distance_cm": 175    # 仅保留划距，无 SWOLF/配速（池长敏感指标应在 StrokePerformance 中按池长查看）
    # }
```

### 数据解析要点

| 字段 | 单位 | 说明 |
|------|------|----------|
| `avg_heart_rate` | bpm | 时间加权，更准确反映训练负荷 |
| `max_heart_rate` | bpm | 瞬时最高值，直接取各次记录 max 的最大值 |
| `heart_rate_zone_pct` | % | 各区间占比，适合用 Pie Chart 展示 |
| `strokes_summary[].avg_stroke_distance_cm` | cm | 划距是该层唯一的技术效率指标，避免跨池长混用 SWOLF/配速 |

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
> - 任何训练类型（`TrainingTypePerformance`）返回的心率区间百分比（`heart_rate_zone_pct`）的键名，都**严格对应上表中的“手表区间名称”**。
> - 禁止使用任何通用心率公式（如“220-年龄”）推导或混淆此分区。

### 分析建议

1. 此视图不区分泳池长度（25m/50m），如需按池长分析技术指标，请使用泳姿表现查询（`performance_type="stroke"`）。
2. 心率区间分布是宏观负荷评估的核心，结合 `purpose` 可判断该类型训练是否达成了预期强度（如放松类应有氧为主）。
3. `strokes_summary` 仅展示各泳姿的参与情况与划距变化，配速和 SWOLF 趋势应通过泳姿表现查询进一步下钻。

---

## performance_type = "training_plan" → TrainingPlanPerformance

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

### 数据解析要点

| 字段 | 说明 |
|------|----------|
| `training_weeks` | 查询区间跨越的 ISO 周数，用于计算周均训练量 |
| `training_days` | 实际训练天数，可算出训练频率（如 12 天/32 天） |
| `training_types` | 仅含总体摘要，不包含各类型的内部心率或泳姿细节 |

### 分析建议

1. 先用计划表现了解整体负荷和完成度，再对具体训练类型或泳姿调用对应查询工具深入分析。
2. 对比 `total_duration_seconds` 与 `total_moving_duration` 的差异可评估休息/间歇占比。
3. 结合 `plan_weeks` 和已完成的 `training_weeks` 可判断计划进度。
