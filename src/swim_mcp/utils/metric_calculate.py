"""
src/swim_mcp/utils/metric_calculate.py

用于计算游泳核心指标的工具函数。
包含基础计算、趋势分析，以及可直接接收 DataFrame 或记录列表的便捷聚合函数。
"""

from typing import List, Optional, Dict, Union, Tuple, Any
import pandas as pd


# ============================================================================
# 趋势分析
# ============================================================================
def get_trend_with_confidence(
    values: List[float],
    metric_name: str = "pace",
    abs_threshold: Optional[float] = None,
    rel_threshold_percent: float = 2.0
) -> Dict[str, Union[str, float, int, None]]:
    """
    分析指标的趋势（适用于配速、SWOLF、划距等）。

    Args:
        values: 按时间顺序排列的指标值列表（索引0为最早）。
        metric_name: 指标名称，支持 "pace", "swolf", "stroke_rate", "stroke_distance" 等。
                    对于 "pace" 和 "swolf"，数值越小越好；
                    对于 "stroke_rate" 和 "stroke_distance"，数值越大越好。
        abs_threshold: 样本数=2或3时使用的绝对差异阈值。若为None，则根据metric_name自动设定。
        rel_threshold_percent: 样本数>=4时，前后1/3均值比较的相对变化百分比阈值（默认2.0%）。

    Returns:
        字典:
        - "trend": 趋势标签，已含变化幅度，如 "improving (-3.2%)" / "stable" / "declining (+1.5%)" / "insufficient_data"
        - "magnitude": 主要变化量的绝对值（与趋势判断所用的变化对应），可能为None
        - "main_change_percent": 主要变化百分比（用于判断趋势的那个相对变化），可能为None
        - "data_points": 数据点个数
        - "recommendation": 关于数据可信度的建议文本
        - "first_value": 第一个值（便于调试）
        - "last_value": 最后一个值（便于调试）
        - "avg_first_segment" (仅>=4样本): 前1/3均值
        - "avg_last_segment" (仅>=4样本): 后1/3均值
    """
    n = len(values)
    if n == 0:
        return {
            "trend": "insufficient_data",
            "magnitude": None,
            "main_change_percent": None,
            "data_points": 0,
            "recommendation": "无数据，无法分析趋势。",
            "first_value": None,
            "last_value": None
        }

    # 确定方向：越小越好（pace, swolf）还是越大越好（stroke_rate, stroke_distance）
    smaller_is_better = metric_name in ("pace", "swolf")

    # 设置绝对阈值（用于n=2和n=3的首尾比较）
    if abs_threshold is None:
        if metric_name == "pace":
            abs_threshold = 3.0          # 配速 3 秒/100m
        elif metric_name == "swolf":
            abs_threshold = 1.0          # SWOLF 1 点
        elif metric_name == "stroke_distance":
            abs_threshold = 5.0          # 划距 5 cm
        else:  # stroke_rate 或其他
            abs_threshold = 2.0

    first_val = values[0]
    last_val = values[-1]
    first_last_change_pct = ((last_val - first_val) / first_val * 100) if first_val != 0 else 0.0

    # --- 辅助函数：生成带幅度的趋势标签 ---
    def _format_trend(is_improving: bool, is_stable: bool, change_pct: float, unit_hint: str = "%") -> str:
        """根据方向生成带数值的趋势字符串"""
        if is_stable:
            return "stable"
        direction = "improving" if is_improving else "declining"
        # 变化百分比显示一位小数
        sign = "+" if change_pct > 0 else ""
        return f"{direction} ({sign}{change_pct:.1f}{unit_hint})"

    # --- n=1 -------------------------------------------------
    if n == 1:
        return {
            "trend": "insufficient_data",
            "magnitude": None,
            "main_change_percent": None,
            "data_points": 1,
            "recommendation": "仅有一次记录，无法判断趋势。建议结合详细记录分析单次表现。",
            "first_value": first_val,
            "last_value": last_val
        }

    # --- n=2 -------------------------------------------------
    if n == 2:
        delta = last_val - first_val
        abs_delta = abs(delta)
        is_stable = abs_delta <= abs_threshold

        if is_stable:
            trend = "stable"
            is_improving = False
        else:
            is_improving = (delta < 0) if smaller_is_better else (delta > 0)
            trend = _format_trend(is_improving, False, first_last_change_pct, "%")

        recommendation = (
            f"基于仅 {n} 次数据，趋势仅供参考（绝对变化 {delta:.1f}）。"
            "建议查看详细记录列表以获得更可靠的结论。"
        )
        return {
            "trend": trend,
            "magnitude": abs_delta,
            "main_change_percent": first_last_change_pct,
            "data_points": n,
            "recommendation": recommendation,
            "first_value": first_val,
            "last_value": last_val
        }

    # --- n=3 -------------------------------------------------
    if n == 3:
        delta = last_val - first_val
        abs_delta = abs(delta)
        # 对于3个点，使用稍严格的绝对阈值（1.2倍）
        threshold = abs_threshold * 1.2
        is_stable = abs_delta < threshold

        if is_stable:
            trend = "stable"
            is_improving = False
        else:
            is_improving = (delta < 0) if smaller_is_better else (delta > 0)
            trend = _format_trend(is_improving, False, first_last_change_pct, "%")

        recommendation = (
            f"基于 {n} 次数据，趋势仅供参考（变化 {delta:.1f}）。"
            "若数据更多，趋势会更可靠。"
        )
        return {
            "trend": trend,
            "magnitude": abs_delta,
            "main_change_percent": first_last_change_pct,
            "data_points": n,
            "recommendation": recommendation,
            "first_value": first_val,
            "last_value": last_val
        }

    # --- n >= 4 : 前后1/3均值比较 ---------------------------------
    n_third = max(1, n // 3)
    first_third = values[:n_third]
    last_third = values[-n_third:]

    avg_first = sum(first_third) / len(first_third)
    avg_last = sum(last_third) / len(last_third)
    abs_change = avg_last - avg_first
    rel_change = (abs_change / avg_first * 100) if avg_first != 0 else 0.0

    is_stable = abs(rel_change) < rel_threshold_percent
    if is_stable:
        trend = "stable"
        is_improving = False
    else:
        is_improving = (rel_change < 0) if smaller_is_better else (rel_change > 0)
        trend = _format_trend(is_improving, False, rel_change, "%")

    recommendation = (
        f"基于 {n} 次数据，采用前后 {n_third} 次均值比较"
        f"（相对变化 {rel_change:.1f}%）。"
        if n >= 6 else
        f"基于 {n} 次数据，趋势判断较为可靠（相对变化 {rel_change:.1f}%）。"
    )

    return {
        "trend": trend,
        "magnitude": abs(abs_change),
        "main_change_percent": rel_change,           # 主要变化百分比
        "first_last_change_percent": first_last_change_pct,  # 保留首尾比较，便于调试
        "data_points": n,
        "recommendation": recommendation,
        "first_value": first_val,
        "last_value": last_val,
        "avg_first_segment": avg_first,
        "avg_last_segment": avg_last
    }


def get_hr_recovery_trend(
    recovery_rates: List[float],
    abs_threshold: float = 0.05
) -> Dict[str, Union[str, float, int, None]]:
    """
    分析心率恢复率的趋势。恢复率属于"越大越好"指标。

    Args:
        recovery_rates: 按时间顺序排列的恢复率列表（小数形式，如 0.065 表示 6.5%）
        abs_threshold: 统一用这一个阈值(默认：5个百分点)，n>=4也用它

    Returns:
        趋势分析结果字典，包含以下键：
        - trend: 英文趋势标签 (improving / stable / declining / insufficient_data)
        - trend_cn: 中文趋势标签
        - magnitude: 主要变化量的绝对值
        - main_change_percent: 主要变化百分点
        - data_points: 数据点个数
        - recommendation: 建议文本
        - first_value / last_value: 首尾值
        - avg_first_segment / avg_last_segment: 前后1/3均值（n>=4时）
    """
    n = len(recovery_rates)

    if n == 0:
        return {
            "trend": "insufficient_data",
            "trend_cn": "数据不足",
            "magnitude": None,
            "main_change_percent": None,
            "data_points": 0,
            "recommendation": "无恢复率数据，无法分析趋势。",
            "first_value": None,
            "last_value": None
        }

    first_val = recovery_rates[0]
    last_val = recovery_rates[-1]

    def _format_trend(is_improving: bool, is_stable: bool, change: float) -> str:
        if is_stable:
            return "stable"
        direction = "improving" if is_improving else "declining"
        pct_points = change * 100          # 换算成百分点再显示
        sign = "+" if pct_points > 0 else ""
        return f"{direction} ({sign}{pct_points:.1f}pp)"

    def _format_trend_cn(is_improving: bool, is_stable: bool, change: float) -> str:
        if is_stable:
            return "稳定"
        direction = "改善" if is_improving else "下降"
        pct_points = change * 100          # 换算成百分点再显示
        sign = "+" if pct_points > 0 else ""
        return f"{direction} ({sign}{pct_points:.1f}pp)"

    # n=1
    if n == 1:
        return {
            "trend": "insufficient_data",
            "trend_cn": "数据不足",
            "magnitude": None,
            "main_change_percent": None,
            "data_points": 1,
            "recommendation": "仅有一组恢复率数据，无法判断趋势。",
            "first_value": first_val,
            "last_value": last_val
        }

    first_last_change_pct = ((last_val - first_val) / first_val * 100) if first_val != 0 else 0.0

    # n=2
    if n == 2:
        delta = last_val - first_val
        abs_delta = abs(delta)
        is_stable = abs_delta <= abs_threshold
        is_improving = delta > 0

        recommendation = (
            f"基于仅 {n} 组数据，趋势仅供参考。"
            f"恢复率从 {first_val:.1%} 变为 {last_val:.1%}，"
            f"{'变化较小' if is_stable else '有一定变化'}。"
            "建议积累更多训练数据以获得可靠结论。"
        )

        return {
            "trend": _format_trend(is_improving, is_stable, delta),
            "trend_cn": _format_trend_cn(is_improving, is_stable, delta),
            "magnitude": abs_delta,
            "main_change_percent": delta * 100,
            "data_points": n,
            "recommendation": recommendation,
            "first_value": first_val,
            "last_value": last_val
        }

    # n=3
    if n == 3:
        delta = last_val - first_val
        abs_delta = abs(delta)
        threshold = abs_threshold * 1.2
        is_stable = abs_delta < threshold
        is_improving = delta > 0

        recommendation = (
            f"基于 {n} 组数据，趋势判断仅供参考。"
            f"恢复率从 {first_val:.1%} 到 {last_val:.1%}，"
            f"{'变化较小' if is_stable else '有一定变化'}。"
            "建议积累更多训练数据。"
        )

        return {
            "trend": _format_trend(is_improving, is_stable, delta),
            "trend_cn": _format_trend_cn(is_improving, is_stable, delta),
            "magnitude": abs_delta,
            "main_change_percent": delta * 100,
            "data_points": n,
            "recommendation": recommendation,
            "first_value": first_val,
            "last_value": last_val
        }

    # n >= 4: 前后1/3均值比较
    n_third = max(1, n // 3)
    first_third = recovery_rates[:n_third]
    last_third = recovery_rates[-n_third:]

    avg_first = sum(first_third) / len(first_third)
    avg_last = sum(last_third) / len(last_third)
    abs_change = avg_last - avg_first
    rel_change = abs_change * 100

    is_stable = abs(abs_change) < abs_threshold
    is_improving = abs_change > 0

    if is_stable:
        recommendation = (
            f"基于 {n} 组数据，恢复率趋势稳定。"
            f"前后均值分别为 {avg_first:.1%} 和 {avg_last:.1%}，"
            f"变化百分点 {rel_change:.1f}pp，在阈值范围内。"
            "说明组间恢复能力保持平稳。"
        )
    elif is_improving:
        recommendation = (
            f"基于 {n} 组数据，恢复能力呈改善趋势。"
            f"恢复率从前期均值 {avg_first:.1%} 提升至后期均值 {avg_last:.1%}，"
            f"变化百分点 +{rel_change:.1f}pp。"
            "说明心肺恢复能力在训练中保持良好或有所提升。"
        )
    else:
        recommendation = (
            f"基于 {n} 组数据，恢复能力呈下降趋势。"
            f"恢复率从前期均值 {avg_first:.1%} 降至后期均值 {avg_last:.1%}，"
            f"变化百分点 {rel_change:.1f}pp。"
            "提示疲劳可能在累积，建议关注训练负荷和休息安排。"
        )

    return {
        "trend": _format_trend(is_improving, is_stable, abs_change),
        "trend_cn": _format_trend_cn(is_improving, is_stable, abs_change),
        "magnitude": abs(abs_change),
        "main_change_percent": rel_change,
        "first_last_change_percent": first_last_change_pct,
        "data_points": n,
        "recommendation": recommendation,
        "first_value": first_val,
        "last_value": last_val,
        "avg_first_segment": avg_first,
        "avg_last_segment": avg_last
    }


# ============================================================================
# 基础计算函数 (单一值输入)
# ============================================================================
def get_avg_swolf(total_strokes: int, total_moving_sec: float, pool_length_nums: int) -> Optional[int]:
    """
    计算平均SWOLF
    使用汇总重算法：总划次 / 总泳道长度
    """
    if pool_length_nums <= 0:
        return None
    if total_strokes <= 0:
        return None
    return round((total_strokes + total_moving_sec)/pool_length_nums)


def get_avg_pace_per_100m(total_moving_sec: float, total_distance_m: int) -> Optional[float]:
    """
    计算平均每百米配速（秒/100米）
    使用汇总重算法：总移动时间 / (总距离 / 100)
    """
    if total_distance_m <= 0:
        return None
    return round(total_moving_sec / (total_distance_m / 100), 2)


def get_avg_stroke_rate(total_strokes: int, total_moving_sec: float) -> Optional[int]:
    """
    计算平均划频（次/分钟）
    由总划次和总移动时间重新计算，避免各段简单平均的误差
    """
    if total_moving_sec <= 0:
        return None
    return round((total_strokes / total_moving_sec) * 60)


def get_avg_stroke_distance_cm(total_distance_m: int, total_strokes: int) -> Optional[int]:
    """
    计算平均划距（厘米）
    总距离(米) / 总划次 * 100
    """
    if total_strokes <= 0:
        return None
    return round(total_distance_m / total_strokes * 100)


def get_weighted_avg_heart_rate(
    heart_rates: List[int],
    durations_sec: List[float]
) -> Optional[int]:
    """
    计算时间加权平均心率 (bpm)
    公式：Σ(心率_i × 时间_i) / Σ(时间_i)
    
    Args:
        heart_rates: 各段的平均心率列表
        durations_sec: 对应各段的移动时间（秒）
    """
    if not heart_rates or len(heart_rates) != len(durations_sec):
        return None
    total_time = sum(durations_sec)
    if total_time <= 0:
        return None
    weighted_sum = sum(hr * t for hr, t in zip(heart_rates, durations_sec))
    return round(weighted_sum / total_time)


# ============================================================================
# 便捷聚合函数 (接受 List[dict] 或 DataFrame)
# ============================================================================

def _extract_column(data: Union[pd.DataFrame, List[dict]], col: str) -> pd.Series:
    """辅助函数：从 DataFrame 或字典列表中提取一列"""
    if isinstance(data, pd.DataFrame):
        return data[col]
    return pd.Series([d[col] for d in data])


def compute_avg_heart_rate_from_records(
    data: Union[pd.DataFrame, List[dict]],
    hr_col: str = "avg_heart_rate",
    time_col: str = "moving_time_seconds"
) -> Optional[float]:
    """
    从记录集合中计算时间加权平均心率。
    自动过滤掉心率为0或为空的记录。
    """
    hr_series = _extract_column(data, hr_col)
    time_series = _extract_column(data, time_col)
    mask = hr_series.notna() & (hr_series > 0)
    return get_weighted_avg_heart_rate(
        hr_series[mask].tolist(),
        time_series[mask].tolist()
    )


def compute_avg_pace_from_records(
    data: Union[pd.DataFrame, List[dict]],
    distance_col: str = "distance_meters",
    time_col: str = "moving_time_seconds",
    stroke_count_col: str = "stroke_count"
) -> Optional[float]:
    """
    从记录集合中计算平均配速（秒/100m），使用总移动时间/总距离。
    注意：需要排除无划次的记录。
    
    Args:
        data: 数据源，可以是 DataFrame 或字典列表
        distance_col: 距离列名
        time_col: 移动时间列名
        stroke_count_col: 划次列名，用于过滤无划次的记录
    
    Returns:
        平均配速（秒/100m）
    """
    stroke_count_series = _extract_column(data, stroke_count_col)
    distance_series = _extract_column(data, distance_col)
    moving_series = _extract_column(data, time_col)
    mask = stroke_count_series.notna() & (stroke_count_series > 0)
    if mask.sum() == 0:
        return None
    total_distance = int(distance_series[mask].sum())
    total_moving = float(moving_series[mask].sum())
    return get_avg_pace_per_100m(total_moving, total_distance)


def compute_avg_stroke_rate_from_records(
    data: Union[pd.DataFrame, List[dict]],
    stroke_count_col: str = "stroke_count",
    time_col: str = "moving_time_seconds"
) -> Optional[int]:
    """
    从记录集合中计算平均划频（次/分钟），使用总划次和总移动时间。
    注意：
      - 此函数假设 stroke_count_col 直接为每段总划次，而不是划频。
      - 需要排除无划次的记录。

    Args:
        data: 数据源，可以是 DataFrame 或字典列表
        stroke_count_col: 划次列名
        time_col: 移动时间列名

    Returns:
        平均划频（次/分钟）
    """
    stroke_count_series = _extract_column(data, stroke_count_col)
    moving_series = _extract_column(data, time_col)
    mask = stroke_count_series.notna() & (stroke_count_series > 0)
    if mask.sum() == 0:
        return None
    total_strokes = int(stroke_count_series[mask].sum())
    total_moving = float(moving_series[mask].sum())
    return get_avg_stroke_rate(total_strokes, total_moving)


def compute_avg_stroke_distance_from_records(
    data: Union[pd.DataFrame, List[dict]],
    distance_col: str = "distance_meters",
    stroke_count_col: str = "stroke_count"
) -> Optional[int]:
    """
    从记录集合中计算平均划距（厘米），使用总距离和总划次。
    注意：
      - 此函数假设 stroke_count_col 直接为每段总划次，而不是划频。
      - 需要排除无划次的记录。

    Args:
        data: 数据源，可以是 DataFrame 或字典列表
        distance_col: 距离列名
        stroke_count_col: 划次列名

    Returns:
        平均划距（厘米）
    """
    stroke_count_series = _extract_column(data, stroke_count_col)
    distance_series = _extract_column(data, distance_col)
    mask = stroke_count_series.notna() & (stroke_count_series > 0)
    if mask.sum() == 0:
        return None
    total_distance = int(distance_series[mask].sum())
    total_strokes = int(stroke_count_series[mask].sum())
    return get_avg_stroke_distance_cm(total_distance, total_strokes)


def compute_avg_swolf_from_records(
    data: Union[pd.DataFrame, List[dict]],
    swolf_col: str = "swolf_raw",
    weighted_col: str = "distance_meters"
) -> Optional[int]:
    """
    从记录集合中计算平均 SWOLF（基于手表提供的单次 swolf 做距离/时间加权）。
    这是推荐的标准做法。
    注意：
      - 此函数假设 swolf_col 为 SWOLF 值，而不是 SWOLF_raw 值。
      - 需要排除SWOLF为`0`的记录。

    Args:
        data: 数据源，可以是 DataFrame 或字典列表
        swolf_col: SWOLF 列名
        weighted_col: 用于权重的列名
    """
    swolf_series = _extract_column(data, swolf_col)
    weighted_series = _extract_column(data, weighted_col)
    mask = swolf_series.notna() & (swolf_series > 0)
    if mask.sum() == 0:
        return None
    weighted_sum = int((swolf_series[mask] * weighted_series[mask]).sum())
    total_weighted = int(weighted_series[mask].sum())
    return round(weighted_sum / total_weighted) if total_weighted > 0 else None


def compute_best_swolf_from_records(
    data: Union[pd.DataFrame, List[dict]],
    swolf_col: str = "swolf_raw"
) -> Optional[int]:
    """从记录集合中直接提取最佳（最小）SWOLF值"""
    series = _extract_column(data, swolf_col)
    valid = series[series > 0]
    return int(valid.min()) if not valid.empty else None


def compute_best_pace_from_records(
    data: Union[pd.DataFrame, List[dict]],
    pace_col: str = "avg_pace_seconds_per_100m",
    stroke_count_col: str = "stroke_count"
) -> Optional[float]:
    """从记录集合中提取最佳配速（最小值），需要排除没有划次的记录"""
    stroke_count_series = _extract_column(data, stroke_count_col)
    mask = stroke_count_series.notna() & (stroke_count_series > 0)
    if mask.sum() == 0:
        return None
    series = _extract_column(data, pace_col)
    valid = series[mask]
    return float(valid.min()) if not valid.empty else None


def compute_best_stroke_distance_from_records(
    data: Union[pd.DataFrame, List[dict]],
    sd_col: str = "stroke_distance"
) -> Optional[int]:
    """从记录集合中提取最佳划距（最大值），需要排除没有划次的记录"""
    series = _extract_column(data, sd_col)
    valid = series[series>0]
    return int(valid.max()) if not valid.empty else None


def compute_distance_distribution_from_records(
    data: Union[pd.DataFrame, List[dict]],
    distance_col: str = "distance_meters"
) -> Tuple[int, List[Dict[str, int]]]:
    """
    统计总距离和不同单次距离的训练次数分布。

    Args:
        distance_series: 单次训练的距离（米）

    Returns:
        total_distance: 总距离（米）
        distance_distribution: 按距离分组的训练次数列表，按距离降序排列
        格式：[{"distance_meters": 1000, "sessions": 2}, ...]
    """
    distance_series = _extract_column(data, distance_col)
    valid = distance_series[distance_series > 0]

    if valid.empty:
        return 0, []

    total = int(valid.sum())

    counts = valid.value_counts().sort_index()
    distribution = [
        {"distance_meters": int(dist), "sessions": int(count)}
        for dist, count in counts.items()
    ]

    return total, distribution


def compute_best_swolf_with_info(
    data: Union[pd.DataFrame, List[dict]],
    swolf_col: str = "avg_swolf",
    id_col: str = "training_record_id",
    date_col: str = "swim_date"
) -> Optional[Dict[str, Any]]:
    """
    从记录集合中提取最佳（最小）SWOLF 值及其关联信息。
    同值取最早记录（按 record_id 升序）。

    Args:
        data: 记录集合
        swolf_col: SWOLF 列名
        id_col: 记录ID列名
        date_col: 日期列名

    Returns:
        若找到有效记录，返回：
        {
            "value": 50,
            "date": "2026-04-24",
            "session_id": "20260424174200"
        }
        若无有效记录，返回 None
    """
    if isinstance(data, pd.DataFrame):
        if data.empty:
            return None
        df = data
    else:
        if not data:
            return None
        df = pd.DataFrame(data)

    required_cols = [swolf_col, id_col, date_col]
    for col in required_cols:
        if col not in df.columns:
            return None

    valid = df[df[swolf_col].notna() & (df[swolf_col] > 0)]
    if valid.empty:
        return None

    # SWOLF 越小越好，按值升序，再按 ID 升序（同值取最早）
    best_row = valid.sort_values(
        by=[swolf_col, id_col],
        ascending=[True, True]
    ).iloc[0]

    return {
        "value": int(best_row[swolf_col]),
        "date": str(best_row[date_col]),
        "session_id": str(best_row[id_col])
    }


def compute_best_pace_with_info(
    data: Union[pd.DataFrame, List[dict]],
    pace_col: str = "avg_pace_seconds_per_100m",
    id_col: str = "training_record_id",
    date_col: str = "swim_date",
    stroke_count_col: str = "stroke_count"
) -> Optional[Dict[str, Any]]:
    """
    从记录集合中提取最佳（最小）配速及其关联信息。
    同值取最早记录（按 record_id 升序）。
    排除没有划次的记录。

    Args:
        data: 记录集合
        pace_col: 配速列名
        id_col: 记录ID列名
        date_col: 日期列名
        stroke_count_col: 划次数列名

    Returns:
        若找到有效记录，返回：
        {
            "value": 149.0,
            "date": "2026-04-24",
            "session_id": "20260424174200"
        }
        若无有效记录，返回 None
    """
    if isinstance(data, pd.DataFrame):
        if data.empty:
            return None
        df = data
    else:
        if not data:
            return None
        df = pd.DataFrame(data)

    required_cols = [pace_col, id_col, date_col, stroke_count_col]
    for col in required_cols:
        if col not in df.columns:
            return None

    valid = df[df[stroke_count_col].notna() & (df[stroke_count_col] > 0)]
    if valid.empty:
        return None

    # 配速越小越好，按值升序，再按 ID 升序（同值取最早）
    best_row = valid.sort_values(
        by=[pace_col, id_col],
        ascending=[True, True]
    ).iloc[0]

    return {
        "value": float(best_row[pace_col]),
        "date": str(best_row[date_col]),
        "session_id": str(best_row[id_col])
    }


def compute_best_stroke_distance_with_info(
    data: Union[pd.DataFrame, List[dict]],
    sd_col: str = "stroke_distance",
    id_col: str = "training_record_id",
    date_col: str = "swim_date",
) -> Optional[Dict[str, Any]]:
    """
    从记录集合中提取最佳（最大）划距及其关联信息。
    同值取最早记录（按 record_id 升序）。

    Args:
        data: 记录集合
        sd_col: 划距列名
        id_col: 记录ID列名
        date_col: 日期列名

    Returns:
        若找到有效记录，返回：
        {
            "value": 215,
            "date": "2026-04-24",
            "session_id": "20260424174200"
        }
        若无有效记录，返回 None
    """
    if isinstance(data, pd.DataFrame):
        if data.empty:
            return None
        df = data
    else:
        if not data:
            return None
        df = pd.DataFrame(data)

    required_cols = [sd_col, id_col, date_col]
    for col in required_cols:
        if col not in df.columns:
            return None

    valid = df[df[sd_col].notna() & (df[sd_col] > 0)]
    if valid.empty:
        return None

    # 划距越大越好，按值降序，再按 ID 升序（同值取最早）
    best_row = valid.sort_values(
        by=[sd_col, id_col],
        ascending=[False, True]
    ).iloc[0]

    return {
        "value": int(best_row[sd_col]),
        "date": str(best_row[date_col]),
        "session_id": str(best_row[id_col])
    }


def compute_heart_rate_zone_pct(
    zone_seconds: Dict[str, float]
) -> Optional[Dict[str, float]]:
    """
    将心率区间秒数转换为百分比分布。

    Args:
        zone_seconds: 心率各区间的累计秒数，如 {"主动恢复区": 3463.56, ...}

    Returns:
        各区百分比字典，值保留一位小数，如 {"主动恢复区": 39.7, ...}
        若总秒数为0或输入为空，返回 None
    """
    if not zone_seconds:
        return None

    total_sec = sum(zone_seconds.values())
    if total_sec <= 0:
        return None

    return {
        zone: round((sec / total_sec) * 100, 1)
        for zone, sec in zone_seconds.items()
    }