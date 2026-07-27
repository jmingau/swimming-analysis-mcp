# Data Meta — Input (Write Operations)

`record_swim_session` 工具的输入字段说明。仅在执行录入操作时需要加载本文件。

---

## record_swim_session → SwimSession (Input)

```
SwimSession (单次游泳记录输入)
├── record_date: str (必填)                # 游泳日期时间，格式："YYYY-MM-DD HH:MM:SS"
│   # ⚠️ 唯一约束：同一 record_date 只能存在一条记录（upsert，不会重复插入）
├── swimming_style: str (必填)             # 泳姿：自由泳 | 蛙泳 | 仰泳 | 蝶泳 | 混合泳 | 反蛙泳
├── medley_style: str (可选)               # 混合类型名称，如 "自蛙 (150+25)"，非混合泳时可为空
├── training_type: str (必填)              # 训练项目名称，如 "自由泳技术"
├── training_plan: str (可选)              # 训练计划名称，如 "基础训练计划"
├── anomaly_flags: list[str] (可选)        # 异常标记，如：["休息时间异常"]
│
├── 距离与时间
│   ├── distance: int                      # 距离（米）。打腿等计时训练填 0
│   ├── duration: str                      # 运动时长，格式：mm'ss[.ss]，如 "45'30" 或 "7'56.0"
│   ├── moving_time: str                   # 移动时间，格式同 duration，当 distance=0 时，moving_time 指有效训练累计时间（如垂直打腿的累计打腿时间），rest_time 指组间休息时间。原地间歇训练（如垂直打腿）：moving_time = 组数 × 每组训练时间；rest_time = duration - moving_time
│   ├── rest_time: str                     # 休息时间，格式同 duration，可为空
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
│       # 格式：每行一个区间 "范围 : 百分比%, 时间\n"
│       # 示例："141 - 150 : 0%, 00.0\n132 - 141 : 10%, 41.6\n<132 : 90%, 05'51"
│
├── 体能指标
│   ├── calorie_burnt: int                 # 热量消耗（kcal）
│   ├── tss: int                           # 训练压力分数
│   ├── epoc: int                          # 运动后过量氧耗
│   └── pte: float                         # 泳池训练效果（0.0-5.0）
│
├── 训练环境
│   ├── pool_length: str                   # "25m" | "50m"（必须带单位，不能只写数字）
│   └── temperature: int                   # 池水温度（摄氏度）
│
└── 主观记录
    ├── personal_feeling: str              # 个人感觉（200字符上限）
    └── remark: str                        # 备注信息（2000字符上限）

返回：CoachingResponse
├── success: bool
├── message: str                           # 如 "登记成功！Processed 2 rows"
└── data: any                              # 当前为 None
```

---

## 数据完整性规则

| 训练类型 | 必填字段 |
|------|------|
| 常规游泳（含划臂） | `record_date`, `swimming_style`, `training_type`, `duration`, `distance` |
| 计时训练（无距离） | 同上，`distance=0` |
| 打腿/分解训练（无划臂） | 同上，`stroke_rate`/`stroke_distance`/`stroke_count`/`swolf` 均设为 0 |

---

## 字段映射：录入字段与查询返回字段对照

| 录入字段 (SwimSession) | 查询字段 (SwimRecord) | 说明 |
|------|------|------|
| `record_date` | `record_date` | 相同，但录入含时分秒 |
| `swimming_style` | `style_name` | 命名不同 |
| `distance` | `distance_meters` | 命名不同 |
| `duration` | `duration_seconds` | 录入为字符串 `"mm'ss"`，查询为秒数 float |
| `moving_time` | `moving_time_seconds` | 同上 |
| `rest_time` | `rest_time_seconds` | 同上 |
| `average_pace` | `avg_pace_seconds_per_100m` | 录入为字符串 `"2'05"`，查询为数值 `125.0` |
| `stroke_distance` | `stroke_distance_cm` | 命名不同 |
| `average_heart_rate` | `avg_heart_rate` | 命名不同 |
| `min_heart_rate` | - | 仅在原始记录中存在，查询不返回 |
| `heart_rate_zone_distribution` | `heart_rate_zones` | 录入含时间信息，查询返回简版百分比格式 |
| `calorie_burnt` | `calories_burned` | 命名不同 |
| `tss` | `TSS(s)` | 命名不同 |
| `epoc` | `EPOC` | 命名不同 |
| `pte` | `PTE` | 命名不同 |
| `temperature` | `water_temperature_celsius` | 命名不同 |
| `remark` | - | 仅在原始记录中存在，查询不返回 |

---

## 数据流转

```
record_swim_session()
    └→ 写入原始数据表（raw_data）
        └→ ELT 处理流程
            └→ 写入事实表（processed_data）
                └→ 可在各查询工具中查询
```

⚠️ **写入后需等 ELT 处理完成，才可在查询工具中查到对应记录，非实时可用。**

---

## 操作流程

```
Step 1: 向用户确认所有字段数据（日期、泳姿、训练类型、时长等关键字段）
Step 2: 若 training_type / training_plan 可能为新增，先调用 get_training_types / get_training_plans 确认是否已存在
Step 3: 若 medley_style 可能为新增，先调用 get_swim_medley_styles 确认是否已存在
Step 4: 用户明确确认后，执行 record_swim_session
Step 5: 写入成功后告知用户"数据需经 ELT 处理后才可在查询中使用"
```

> ⚠️ **写入规则**：只写入用户提供的字段，禁止编造数据。未经确认禁止执行写操作。

---

## 注意事项

1. **数据延迟**：写入后不要立即查询验证，需等 ELT 处理完成。
2. **备用渠道**：用户通常使用自动脚本上传数据，仅在被明确要求时才调用此工具。
3. **字段命名差异**：录入字段名与查询返回字段不一致（见映射表），调用时使用录入字段名。
4. `pool_length` 必须带单位，写 `"25m"` 或 `"50m"`，不能只写数字。
5. `min_heart_rate` 仅存于原始表，所有查询工具均不返回此字段。
