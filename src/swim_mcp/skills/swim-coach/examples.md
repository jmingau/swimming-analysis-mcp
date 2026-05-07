# Multi-Step Query Examples

复杂查询的多步骤示例，供 Agent 处理需要跨工具组合的场景时参考。

---

## 示例 1：查看某次训练的分段详情

适用场景：用户想深入了解某次训练的逐圈配速、划频、心率变化。

```
Step 1: get_swim_records(start_date, end_date)
        → 从返回结果中获取目标训练的 record_number
        → （若已通过其他方式获得 record_number，可直接用 get_swim_records_by_ids 查看完整记录）

Step 2: get_swim_records_segments(record_numbers=[record_number])
        → 获取该训练的分段详情
        → 若 has_more=true，传入 next_page_token 继续获取
```

---

## 示例 2：查看个人最佳成绩的分段详情

> 若需要完整训练记录而非分段，请先使用 `get_swim_records_by_ids`（见示例 2.1）。

适用场景：用户想了解创造 PB 时的配速分布、心率变化，作为训练参照。

```
Step 1: get_swim_best_records(strokes=["自由泳"], pool_length="50m", distance_expr=("=", 1500))
        → 从返回结果中获取 best_time_session_id 或 best_moving_time_session_id

Step 2: get_swim_records_segments(record_numbers=[best_time_session_id])
        → 查看 PB 那次训练的逐圈配速、心率、划频分布
```

---

## 示例 2.1：查看最佳成绩的完整训练记录

适用场景：从 PB 或表现分析中拿到 session_id，想看该次训练的完整数据（心率区间、主观感受等）。

```
Step 1: get_swim_best_records(...) 或 query_swimming_performance(...)
        → 获取 best_time_session_id 或 best_xxx_session_id

Step 2: get_swim_records_by_ids(record_numbers=[session_id])
        → 返回完整 SwimRecord，含所有字段（心率区间、主观感受、体能指标等）
```

---

## 示例 3：分析训练计划完成情况

适用场景：用户询问某训练计划的执行情况，需要先确认计划名称。

```
Step 1: get_training_plans(keyword="计划名称关键字")
        → 确认计划的精确名称、状态和日期范围

Step 2: query_swimming_performance(performance_type="training_plan", name="精确计划名称")
        → 获取该计划的整体负荷、训练类型分布、完成进度
```

---

## 示例 4：深入分析某训练类型的泳姿细节

适用场景：用户想了解某训练类型下各泳姿的技术表现（配速、SWOLF 趋势等）。

```
Step 1: query_swimming_performance(performance_type="training_type", name="训练类型名称",
                                   start_date, end_date)
        → 了解该类型整体负荷和 strokes_summary（泳姿参与情况）

Step 2: 对 strokes_summary 中的目标泳姿，调用：
        query_swimming_performance(performance_type="stroke", name="泳姿名称",
                                   start_date, end_date)
        → 获取该泳姿按池长拆分的配速、SWOLF、划距技术趋势
```

---

## 示例 5：录入新训练记录

适用场景：用户要求录入一次游泳数据。

```
Step 1: 向用户确认所有字段（日期、泳姿、训练类型、时长、距离等关键信息）

Step 2: 若 training_type 可能是新的 → get_training_types(keyword=...) 确认是否已存在
        若 training_plan 可能是新的 → get_training_plans(keyword=...) 确认是否已存在
        若 medley_style 可能是新的 → get_swim_medley_styles(keyword=...) 确认是否已存在

Step 3: 用户明确确认数据无误后，执行 record_swim_session(swim_sessions=[...])

Step 4: 反馈写入结果，并提醒用户：
        "数据已录入原始表，需等 ELT 处理完成后才可在查询工具中查到。"
```
