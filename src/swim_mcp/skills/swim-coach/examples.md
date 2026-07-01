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

## 示例 1.1：从训练感受到分段诊断

适用场景：用户描述训练感受（吃力、不如上次等），需要下钻分段数据分析原因。

```
Step 1: get_swim_records(start_date, end_date)
→ 找到目标训练记录（如“4x100米自由泳”），获取其 record_number

Step 2: get_swim_records_segments(record_numbers=[record_number])
→ 获取逐圈分段数据（配速、划频、心率、SWOLF）

Step 3: 分析分段数据：

对比各圈配速变化趋势（是否后程掉速？）
检查心率是否与配速同步上升（体能还是技术问题？）
检查 SWOLF 是否稳定（划水效率是否下降？）
→ 给出具体诊断和建议
Step 4: （可选）如果用户提及“不如上次”，重复 Step 1-2 获取上次训练的分段，
然后对比两次的配速分布、心率曲线、SWOLF 变化。
```

---

## 示例 1.2：对比两次训练的分段表现

适用场景：用户比较两次类似训练的感受差异，需要分段对比分析。

```
Step 1: get_swim_records(start_date1, end_date1) 和 get_swim_records(start_date2, end_date2)
→ 分别获取两次训练的 record_number

Step 2: get_swim_records_segments(record_numbers=[id1, id2])
→ 一次性获取两次训练的分段数据

Step 3: 对比分析：

配速稳定性：哪次后程掉速更明显？
心率效率：相同配速下哪次心率更低？
SWOLF 变化：哪次划水效率更稳定？
→ 用数据解释主观感受的差异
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

---

## 示例 6：批量确认新数据流程的游泳记录草稿

适用场景：用户告知有新的游泳记录草稿待确认，或询问"帮我确认新游泳数据"。

### 流程概览

```
get_pending_drafts → 获取所有待确认草稿
↓
match_training_metadata → 为每条草稿智能预填训练类型/计划/混合泳
↓
展示确认清单（表格）→ 用户确认/修正
↓
confirm_drafts_batch → 批量提交确认
```

**理想情况：一次对话完成全部确认。**

### Step 1：获取待确认草稿并智能预填

```
Step 1a: get_pending_drafts(page_size=50)
→ 获取所有待确认草稿（含描述、分段泳姿、异常标记等）

Step 1b: 对每条草稿调用 match_training_metadata(
swimming_style,
description,
record_date,
stroke_count,
segment_strokes,
is_no_stroke,
anomaly_flags
)
→ 返回建议的训练类型、训练计划、混合泳类型
```

### Step 2：展示确认清单

大模型向用户展示一份汇总表格：

| # | 日期 | 识别泳姿 | 建议泳姿 | 距离 | 池长 | 心率 | 建议训练类型 | 建议计划 | 异常 |
|---|-----|---------|---------|-----|-----|-----|------------|---------|-----|
| 1 | 5/6 18:37	仰泳 | — | 100m | 50m | 138 | 仰泳放松游（技术感知） | 春季游泳计划 | — |
| 2 | 5/6 17:42	蝶泳 | — | 0m | 50m | 129 | 垂直打腿 | 春季游泳计划 | ⚠️无划臂 |
| 3 | 5/6 17:00	自由泳 | — | 400m | 25m | 135 | 自由泳技术间歇（阈值） | 冬季游泳计划 | — |
| 4 | 5/8 17:36	自由泳 | 蛙泳 | 200m | 50m | 125 | 蛙自混合热身 | 春季游泳计划 | ⚠️泳姿可疑|

> 共 4 条记录，其中 2 条有异常标记（已自动处理）。
> 你确认以上信息吗？或者需要修改某条？
>
> 全部确认 → 直接调用 `confirm_drafts_batch` 工具，不要仅返回“确认”文本
> 修改某条 → 回复"修改第4条，训练类型改为蛙泳技术练习"
> 查看某条详情 → 回复"查看第4条"
> 离线修改 → 回复"生成CSV模板"

### Step 3：用户确认/修正

```txt
用户："确认"
或
用户："确认，但第2条改训练类型为自由泳垂直打腿，第4条泳姿改蛙泳、训练类型改蛙泳技术练习"
或
用户："生成CSV模板" → 调用 generate_draft_template → 用户下载离线修改
→ 用户修改完成后 → 调用 upload_draft_corrections 上传修正数据
```

### Step 4：批量提交确认

```
confirm_drafts_batch(confirmations=[
{"session_id": 1, "training_type": "仰泳放松游（技术感知）", "training_plan": "2026年春季游泳计划（12周/50米池/自由泳专项）"},
{"session_id": 2, "training_type": "自由泳垂直打腿", "training_plan": "2026年春季游泳计划（12周/50米池/自由泳专项）"},
{"session_id": 3, "training_type": "自由泳技术间歇（阈值）", "training_plan": "2026年1月冬季游泳计划（12周/25米池/兼容蝶泳基础）"},
{"session_id": 4, "training_type": "蛙泳技术练习", "swimming_style_correction": "蛙泳", "training_plan": "2026年春季游泳计划（12周/50米池/自由泳专项）"},
])
```


### 异常处理

对于带有异常标记的草稿，大模型在 Step 1b 中已自动处理，在 Step 2 中向用户说明处理结果：

| 异常标记 | 大模型处理 | 展示方式 |
|---------|----------|---------|
| `no_stroke` | 自动识别为打腿/分解训练，预填训练类型为对应的基础练习 | 表格中标注"⚠️无划臂" |
| `split_merge` | 检测到误拆圈，已生成合并建议 | 表格中标注"⚠️需确认合并" |
| `stroke_mismatch` | 根据划频/配速推断正确泳姿，建议修正 | 表格中标注"⚠️泳姿可疑"，建议泳姿列有值 |
| `pool_length_wrong` | 已自动更正池长并重算距离 | 表格中标注"⚠️池长已更正" |
| `low_confidence` | 预填结果置信度低，需用户重点审核 | 表格中标注"⚠️需确认" |

### 离线批量模式

当草稿数量较多（>10条）或用户主动要求时，切换到离线模式：

```
用户："生成CSV模板"
→ generate_draft_template(format="csv")
→ 大模型返回 CSV 内容，用户下载离线修改
→ 用户修改完成后："这是我修正后的数据：[CSV内容或JSON]"
→ upload_draft_corrections(corrections=[...])
```

### 查看详情

仅在用户要求时才调用 get_draft_detail：

```
用户："查看第4条的详情"
→ get_draft_detail(session_id=4)
→ 返回完整分段数据和心率区间，大模型展示分析结果
```

---

## 示例 7：离线批量确认草稿（CSV模板模式）

> 本示例是示例 6 中“离线批量模式”的详细展开，供需要离线操作时快速参考。

适用场景：草稿数量较多（>10条）或用户希望离线仔细修改。

```
Step 1: generate_draft_template(format="csv")
→ 获取 CSV 模板内容
→ 大模型展示 CSV 内容或提供下载

Step 2: 用户离线修改 CSV（在 Excel/Numbers 中编辑）

Step 3: 用户将修改后的内容提供给大模型："这是我修正后的数据：{CSV内容}"

Step 4: 大模型解析 CSV，调用 upload_draft_corrections(corrections=[...])
→ 返回确认结果（成功/跳过/失败数量）
```