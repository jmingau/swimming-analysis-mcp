# Data Meta — Summary Queries

`query_swimming_summary` 工具的返回数据结构说明。

---

## summary_type = "weekly_summary" → WeeklySummary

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
│   # ⚠️ 跨泳姿、跨池长的宏观值，不应用于精确技术对比
│
├── stroke_summary: dict                   # 泳姿宏观分布
│   # ⚠️ dict 格式（按泳姿名索引），与 TrainingTypePerformance 中的 strokes_summary（list 格式）结构不同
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

### 数据解析要点

| 字段 | 单位 | 说明 |
|------|------|----------|
| `start_date` | date | 查询时需用周一日期，如 `"2026-03-02"` |
| `avg_pace_sec_per_100m` | 秒/100m | 仅作宏观参考，不按泳姿或池长拆分 |
| `stroke_summary[].avg_stroke_distance_cm` | cm | 划距，该层唯一的技术效率指标 |
| `training_days` vs `total_sessions` | - | 比值 ≤1，反映单日多次训练习惯 |

### 分析建议

1. 周度表定位是"这周游得怎样"的宏观健康快照，不包含泳姿或池长级别的技术细节（SWOLF、划频、配速趋势等）。
2. 如需深入分析某个泳姿的技术趋势，请使用泳姿表现查询（`performance_type="stroke"`）。
3. `training_days` 与 `total_sessions` 的比值可反映单日多次训练的习惯。

---

## summary_type = "monthly_summary" → MonthlySummary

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
│   # ⚠️ dict 格式（按泳姿名索引），与 TrainingTypePerformance 中的 strokes_summary（list 格式）结构不同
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
├── analysis_generated_at: str             # 上述三个分析字段的生成时间 "YYYY-MM-DD HH:MM:SS"
├── analysis_model_version: str            # 生成分析所用的大模型版本标识，如 "DeepSeek-V3"
└── updated_at: str                        # 本行数据最后更新时间
```

### 数据解析要点

| 字段 | 单位 | 说明 |
|------|------|----------|
| `month_date` | date | 固定为每月1日，查询时用 `"YYYY-MM-01"` 格式 |
| `training_day_distribution` | 次数 | 小写星期几名称，统计的是训练日（去重后计数） |
| `pace_trend_analysis` | - | 历史快照，禁止用于当前状态分析，仅供历史纵向回顾 |
| `progress_highlights` | - | 历史快照，当前表现分析必须重新调用实时查询工具 |
| `existing_issues` | - | 历史快照，可用于纵向对比发现长期重复问题，但不可替代实时分析 |

### 分析建议

1. 月度表比周度表多出训练规律指标（`training_day_distribution`、`max_interval_days`、`avg_training_frequency_per_week`），适合评估训练节奏是否健康。
2. `progress_highlights`、`existing_issues` 和 `pace_trend_analysis` 是历史存档文字，可用于了解上月总结，但**做当前诊断时必须重新基于实时数据**。
3. 月度表不包含池长级别的技术指标（SWOLF/划频/配速趋势），需要下钻时请使用泳姿表现查询。
4. 通过 `max_interval_days` 可以快速发现是否有过长的训练空白期（如超过 7 天）。

---

## 与表现查询模型的关系

| 模块 | 覆盖范围 | 职责 |
|------|------|----------|
| 周/月度汇总 | 固定日历周期 | 宏观健康快照，不涉及池长区分和技术细节 |
| 泳姿表现查询 | 任意时间段 × 泳姿 × 池长 | 精确技术指标和趋势，用于实时深度分析 |
| 训练类型表现查询 | 任意时间段 × 训练类型 | 各类训练的负荷、心率、泳姿参与情况 |
| 计划表现查询 | 按训练计划筛选 | 计划完成度和总体负荷 |
