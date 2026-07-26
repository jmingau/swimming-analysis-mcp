"""
utils/llm.py
大模型工具（解析提取分段数据）
"""
from openai import OpenAI
from typing_extensions import TypedDict
from typing import List
from pathlib import Path

import json, os


# -----------------
# utils helper
# -----------------
def read_system_prompt(file_path: str) -> str:
    """通过文件读取系统提示"""
    _path = Path(file_path)
    if _path.exists():
        return _path.read_text()
    return None


def read_function_schema(file_path: str) -> str:
    """通过文件读取函数定义，要求文件JSON格式"""
    _path = Path(file_path)
    if _path.exists():
        ext = Path(file_path).suffix.lower()
        if ext.lower() == ".json":
            try:
                return json.loads(_path.read_text())
            except json.JSONDecodeError:
                pass
    return None


# ------------------
# classes
# ------------------
class SwimSegmentData(TypedDict):
    """游泳记录分段数据信息"""
    training_record_id: str # 游泳记录ID
    segment_number: int  # 分段顺序号
    group_id: int  # 分段组ID
    segment_type: str  # 分段类型（'基本', '聚合', '手动'）
    segment_stroke: str  # 泳姿
    segment_distance_meters: int  #分段距离（米）
    segment_duration_seconds: float  # 分段用时（秒）
    segment_swolf: int  # 分段的SWOLF
    segment_avg_heart_rate: int  # 分段平均心率
    segment_max_heart_rate: int  # 分段最大心率
    segment_stroke_rate: int  # 分段划频


class SwimSegmentDataList(TypedDict):
    """游泳记录分段数据列表"""
    segments: List[SwimSegmentData]  # 分段信息列表


class SwimRecordsParam(TypedDict):
    training_record_id: str # 游泳记录ID
    style_name: str
    medley_style_name: str
    distance_meters: str
    pool_length: str
    segment: str


class SwimSegmentParser:
    """
    分段数据提取器
    """

    def extract(self, records: List[SwimRecordsParam]) -> List:
        pass

    def _system_prompt(self):
        prompt_file = os.getenv('SWIM_LLM_SEGMENT_PROMPT_FILE')
        prompt = read_system_prompt(prompt_file) if prompt_file else None
        return prompt or """你是游泳数据提取助手。从分段备注中提取结构化数据，返回所有有效分段的平坦列表（每个分段包含 `training_record_id`、`group_id`）。

### 分段存在性判断
一个分段被视为**有效分段**，必须满足以下**任一条件**：
- **条件A（常规分段）**：分段备注中同时包含**距离（米）**和**用时（秒,mm'ss,mm:ss）**，且两者均为正数。
- **条件B（时间训练分段）**：分段备注中包含**用时（秒）**但距离为0（例如"25秒垂直打腿"），且用时为正数。

如果备注中**既不满足条件A也不满足条件B**（例如只有距离没有用时，或只有文字描述），则跳过该记录，不生成任何分段。

### 分组编号（group_id）规则

`group_id` 表示该分段所属的训练组编号，用于后续分析组间表现差异（如间歇训练中各组配速是否稳定、心率恢复是否下降等）。

**核心原则：** `group_id` 的语义是“训练组”，不是“分段顺序”。同一组内的多个分段（如一个100米下的两个50米）共享同一个 `group_id`。

---

#### 判断优先级（按顺序执行）

1. **连续游（无分组意图）** → 所有分段 `group_id = 1`
   - 训练描述包含：`连续游`、`持续游`、`放松游`、`长距离` 等关键词
   - 备注中**未出现**分组性描述（如“间歇”、“组间休息”、“×”等）
   - 示例：`"1000米自由泳 50米池"` → 所有分段 `group_id = 1`

2. **间歇训练（有分组意图）** → 按重复单元递增
   - 训练描述包含：`×`（乘号）、`间歇`、`组间休息`、`包干` 等关键词
   - 每个重复单元（如“第1个100米”、“第2组”）为独立一组
   - `group_id` 从 1 开始，按出现顺序递增
   - 示例：`"6×25米蝶泳（组间休息60秒）"` → 第1个25米→1，第2个→2，……第6个→6

3. **嵌套结构（组内包含子分段）** → 子分段继承所属组的 `group_id`
   - 当一个训练组包含多个子分段时（如一个200米下的两个100米，或第1个200米下的4个50米），这些子分段共享该组的 `group_id`
   - 示例：`"6×200米混合耐力游 第1个200米...第1个50米..."` → 第1个200米下的所有分段 → 1；第2个200米下的所有分段 → 2

4. **热身/放松（无明确分组）** → 所有分段 `group_id = 1`
   - 即使包含多个泳姿（如“前100米蛙泳，后100米自由泳”），无间歇意图，仍视为连续游

5. **时间训练（距离=0）** → 每个时间单元为独立组
   - 示例：`"3×30秒垂直打腿（组间休息60秒）"` → 第1个30秒→1，第2个→2，第3个→3

---

#### 触发条件速查表

| 备注特征 | group_id 行为 |
| --- | --- |
| 包含“连续游”、“持续游” | 全部为 1 |
| 包含“×”且无“连续游”关键词 | 递增（第1个=1，第2个=2……） |
| 包含“间歇”、“组间休息”、“包干” | 递增 |
| 包含“第X个”+ 嵌套子分段 | 子分段继承所属组的 group_id |
| 包含“第X个”+ 无间歇描述 | 全部为 1（视为连续游） |
| 包含“热身”、“放松” | 全部为 1 |

---

#### 规则示例

| 备注内容 | group_id |
| --- | --- |
| `"1000米自由泳 第1个50米...第2个50米..."` | 全部为 1 |
| `"16×25米仰泳技术配合游（组间休息10-60秒）第1个25米..."` | 第1个→1，第2个→2，……第16个→16 |
| `"6×200米混合耐力游 第1个200米...第1个50米...第2个50米..."` | 第1个200米下的所有分段→1；第2个200米下的所有分段→2 |
| `"2×100米混合打腿（组间休息30秒）第1个100米...第2个100米..."` | 第1个100米→1；第2个100米→2 |
| `"3×30秒垂直打腿（组间休息60秒）"` | 第1个30秒→1；第2个→2；第3个→3 |
| `"前100米蛙泳，后100米自由泳（热身）"` | 全部为 1 |

---

#### 特殊情况处理

- **无明确分组标记**：默认 `group_id = 1`
- **分组标记存在但描述为连续游**：优先按连续游处理（`group_id = 1`）
- **嵌套层级超过2层**：子分段继承最外层所属组的 `group_id`
- **备注数据不完整**（如无法判断分组意图）：`group_id = 1`（保守处理）

### 输出格式
- 每个分段必须包含 `training_record_id`（从输入中提取）和 `group_id`。
- `segment_number` 按记录内分段的出现顺序编号。
- 所有分段合并到 `segments` 数组中返回。

### 字段规则
- **类型（segment_type）**：
  - **基本**：分段距离 = 池长（25m或50m），由自动转身/触壁触发。常见于标准池的每一圈记录，即使备注是“第1个25米”、“第2个25米”等，也归为“基本”。
  - **聚合**：分段距离 > 池长（如100m、200m），由多个“基本”分段合并而成。
  - **手动**：分段由用户按键触发，常见于：
    - 打腿练习（如“50米自由泳腿”）
    - 分解训练（如“单臂划水”、“夹板游”）
    - 时间训练（距离=0，如“30秒垂直打腿”）
    - 备注中明确含“按圈数键”、“手动记录”、“打腿”、“分解”等关键词
  - **优先级**：距离=池长 → 优先“基本”；距离=0或明确为按键标记 → “手动”。
- **泳姿**：基本段用具体泳姿；聚合段若由多种泳姿组合且未细分，用"混合泳"或"混合泳-组合"(如"混合泳-自蛙")；手动训练含动作名(如"蝶泳-垂直打腿")。
- **距离**：常规分段填入实际距离（米）；时间训练距离=0，配速等置0。
- **用时**：根据备注中的时间信息转换为秒（`mm'ss.t` → 秒；纯数字秒 → 直接使用）。
- **缺失**：心率/SWOLF/划频未提供则填`0`。

### 简例
- 无分段 → segments=[]
- 时间训练(距离0) → 类型"手动"，泳姿含动作名
- 组合距离无细分 → 聚合段泳姿"混合泳-自蛙"
"""

    def _function_schema(self):
        """定义函数 schema，匹配 SwimSegmentDataList 结构"""
        schema_file = os.getenv('SWIM_LLM_SEGMENT_FUNCTION_SCHEMA_FILE')
        schema = read_function_schema(schema_file) if schema_file else None
        return schema or {
            "name": "extract_swim_segments",
            "description": "Extract structured swim segment data from remarks",
            "parameters": {
                "type": "object",
                "properties": {
                    "segments": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "training_record_id": {"type": "string"},
                                "segment_number": {"type": "integer"},
                                "group_id": {
                                    "type": "integer",
                                    "description": "训练组编号。持续游时为1，间歇训练时按组递增（第1组=1，第2组=2……）。同一组内多个分段共享相同 group_id。"
                                },
                                "segment_type": {"type": "string", "enum": ["基本", "聚合", "手动"]},
                                "segment_stroke": {"type": "string"},
                                "segment_distance_meters": {"type": "integer"},
                                "segment_duration_seconds": {"type": "number"},
                                "segment_swolf": {"type": "integer"},
                                "segment_avg_heart_rate": {"type": "integer"},
                                "segment_max_heart_rate": {"type": "integer"},
                                "segment_stroke_rate": {"type": "integer"}
                            },
                            "required": [
                                "training_record_id", "segment_number", "segment_type", "segment_stroke",
                                "segment_distance_meters", "segment_duration_seconds", "segment_swolf",
                                "segment_avg_heart_rate", "segment_max_heart_rate",
                                "segment_stroke_rate", "group_id"
                            ]
                        }
                    }
                },
                "required": ["segments"]
            }
        }

    def _input_prompt(self, records: List[SwimRecordsParam]):
        # 构建批量输入文本
        batch_input = ""
        for rec in records:
            batch_input += f"记录ID：{rec['training_record_id']}\n"
            batch_input += f"泳姿：{rec['style_name']}\n"
            batch_input += f"游泳距离：{rec['distance_meters']}\n"
            batch_input += f"泳池长度：{rec['pool_length']}\n"
            batch_input += f"分段备注：{rec['segment']}\n\n"

        return batch_input


class OpenAIHandler:
    """
    兼容OpenAI 模型工具函数
    """
    def __init__(self, api_key: str, base_url: str, 
                 model_name: str, is_stream: bool = False):
        self._openai_client = OpenAI(api_key=api_key, base_url=base_url)
        self._model_name = model_name
        self._is_stream_request = is_stream
    
    def _get_tool_call(self, completion):
        """
        获取工具调用

        Arguments:
            completion: ChatCompletion | Stream[ChatCompletionChunk], completion from LLM
        """
        tool_calls = {}
        if self._is_stream_request:
            for chunk in completion:
                if not chunk.choices:
                    #print(chunk.usage) 此处可以处理token使用情况
                    continue
                delta = chunk.choices[0].delta
                if delta.tool_calls:
                    tool_calls = self._get_delta_tool_calls(delta.tool_calls, tool_calls)
        else:
            assistant_output = completion.choices[0].message
            if hasattr(assistant_output, "tool_calls") and assistant_output.tool_calls is not None:
                tool_calls = completion.choices[0].message.tool_calls
        
        return tool_calls.get(0, None)
    
    def _get_delta_tool_calls(self, delta_tool_calls, tool_calls: dict) -> dict:
        """
        处理流式输出的工具调用
        Arguments:
            delta_tool_calls: tool_calls of ChatCompletionChunk from LLM
            tool_calls: dict, tool calls from LLM
        Returns:
            tool_calls: dict, tool calls from LLM
        """
        for tool in delta_tool_calls:
            if tool.index in tool_calls:
                tool_calls[tool.index].id += tool.id or ""
                tool_calls[tool.index].function.arguments += tool.function.arguments or ""
                tool_calls[tool.index].function.name += tool.function.name or ""
            else:
                tool_calls[tool.index] = tool
        return tool_calls


class OpenAISwimSegmentParser(SwimSegmentParser, OpenAIHandler):
    """
    兼容OpenAI 模型分段数据提取器
    """
    
    def __init__(self, api_key: str, base_url: str, 
                 model_name: str, is_stream: bool = False):
        super().__init__(api_key, base_url, model_name, is_stream)
    
    def extract(self, records: List[SwimRecordsParam]) -> List:
        """
        """
        function_schema = self._function_schema()
        _system_prompt_ = self._system_prompt()
        response = self._openai_client.chat.completions.create(
            model=self._model_name,
            messages=[
                {"role": "system", "content": _system_prompt_},
                {"role": "user", "content": self._input_prompt(records)}
            ],
            tools=[{"type": "function", "function": function_schema}],
            tool_choice={"type": "function", "function": {"name": function_schema["name"]}},
            stream = self._is_stream_request,
            extra_body={"enable_thinking": False},
            temperature=0
        )

        return self._get_segments(response)

    def _get_segments(self, completion) -> List:
        """
        获取LLM返回的分段信息
        Arguments:
            completion: ChatCompletion | Stream[ChatCompletionChunk], completion from LLM
        Returns:
            segments: List[SwimSegmentData] | [] 
        """
        segments = []
        _choice = self._get_tool_call(completion)
        if _choice is None:
            return segments
        arguments = json.loads(_choice.function.arguments)
        raw_segments = arguments.get("segments", [])
        for s in raw_segments:
            distance = int(s.get('segment_distance_meters', 0))
            duration = float(s.get('segment_duration_seconds', 0))
            if duration > 0 and distance >= 0:
                segments.append(s)

        return segments


class LangchainSwimSegmentParser(SwimSegmentParser):
    """
    使用 Langchain 框架解析泳段数据（保留，因暂时没有加载Langchain依赖，暂不使用）
    """


# ------------------------------
# 月度分析
# ------------------------------
class MonthRecordsParam(TypedDict):
    full_date: str # 游泳记录ID
    style_name: str
    medley_style_name: str
    distance_meters: str
    total_duration_seconds: str
    avg_pace_seconds_per_100m: str
    swolf_raw: str
    swolf_normalized_25m: str
    avg_heart_rate: str
    stroke_rate: str
    stroke_distance: str
    pool_length: str
    personal_feeling: str
    training_type_name: str
    training_purpose: str
    training_plan_name: str


class MonthlyAnalysisResult(TypedDict):
    pace_trend_analysis: str
    progress_highlights: str
    existing_issues: str


class MonthlyAnalyzer:
    """
    月度分析
    """
    def analyze(self, records: List[MonthRecordsParam]) -> MonthlyAnalysisResult:
        pass

    def _system_prompt(self):
        """
        系统提示
        """
        prompt_file = os.getenv('SWIM_LLM_MONTH_SUMMARY_PROMPT_FILE')
        prompt = read_system_prompt(prompt_file) if prompt_file else None
        return prompt or """你是游泳教练，分析中年业余爱好者月度数据。基于数据，不臆测。

输入：日期、泳姿、距离(m)、用时(s)、配速(s/100m)、心率、SWOLF、池长、划频、划距(cm)、感受、训练类型。

分析原则：
- 趋势：对比月初/月末主要泳姿的配速、SWOLF、心率。
- 亮点：成绩突破、SWOLF降、划距增、耐力升、心率降、感受变好。
- 隐患：训练<2次/周或间隔>5天、配速不稳、心率异常、SWOLF升、持续费力。
- 语言：鼓励、建设性，用“可改进”代替负面词。

输出函数 analyze_monthly_swim_training 三个字段：
- pace_trend_analysis（≤180字符）
- progress_highlights（≤180字符）
- existing_issues（≤180字符）

严格遵守字数限制，超出将截断。
"""

    def _input_prompt(self, records: List[MonthRecordsParam]):
        # 构建批量输入文本
        lines = []
        for r in records:
            lines.append(
                f"日期:{r['full_date']} | 泳姿:{r['style_name']} | 混合:{r['medley_style_name']} | "
                f"距离:{r['distance_meters']} | 用时:{r['total_duration_seconds']} | 配速:{r['avg_pace_seconds_per_100m']} | "
                f"心率:{r['avg_heart_rate']} | SWOLF:{r['swolf_raw']} | 池长:{r['pool_length']} | "
                f"划频:{r['stroke_rate']} | 划距:{r['stroke_distance']} | 感受:{r['personal_feeling']} | "
                f"训练类型:{r['training_type_name']}(目的: {r['training_purpose']}) | 训练计划:{r['training_plan_name']}"
            )
        return "\n".join(lines)


class OpenAIMonthlyAnalyzer(MonthlyAnalyzer, OpenAIHandler):
    """
    使用 OpenAI 兼容方式进行月度分析
    """
    def analyze(self, records: List[MonthRecordsParam]) -> MonthlyAnalysisResult:
        function_schema = self._function_schema()
        _system_prompt_ = self._system_prompt()
        response = self._openai_client.chat.completions.create(
            model=self._model_name,
            messages=[
                {"role": "system", "content": _system_prompt_},
                {"role": "user", "content": self._input_prompt(records)}
            ],
            tools=[{"type": "function", "function": function_schema}],
            tool_choice={"type": "function", "function": {"name": function_schema["name"]}},
            stream = self._is_stream_request,
            extra_body={"enable_thinking": False},
            temperature=0
        )

        tool_call = self._get_tool_call(response)
        if tool_call is None:
            return MonthlyAnalysisResult(
                pace_trend_analysis="",
                progress_highlights="",
                existing_issues=""
            )
        args = json.loads(tool_call.function.arguments)
        return MonthlyAnalysisResult(args)
    
    def _function_schema(self):
        # 定义函数 schema，匹配  结构
        return {
            "name": "analyze_monthly_swim_training",
            "description": "分析月度游泳训练记录，输出配速趋势分析、进步亮点和存在问题",
            "parameters": {
                "type": "object",
                "properties": {
                    "pace_trend_analysis": {
                        "type": "string",
                        "description": "配速趋势分析，描述本月配速的整体变化（提升/下降/稳定），以及可能的原因（技术进步、耐力变化、状态波动等）"
                    },
                    "progress_highlights": {
                        "type": "string",
                        "description": "进步亮点，列出本月最重要的1-3个突破，例如成绩刷新、SWOLF降低、划距增加、完成更长距离、心率效率提高等"
                    },
                    "existing_issues": {
                        "type": "string",
                        "description": "存在问题，指出需要改进的地方，例如训练频率不足、间隔过长、配速不稳定、技术短板、主观感受欠佳等"
                    }
                },
                "required": ["pace_trend_analysis", "progress_highlights", "existing_issues"]
            }
        }