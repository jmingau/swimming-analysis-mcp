"""
utils/elt.py
ETL 模块
"""
from datetime import datetime
from dataclasses import dataclass
from typing import Any
from sqlalchemy.orm import Session
from sqlalchemy import select, insert
from ..db.models.base import ProcessedData
from ..db.enums import (
    PoolLengthEnum,
    RawDataSourceEnum,
    SegmentTypeEnum,
)
from ..db.models.processed_data import (
    DimDate,
    DimSwimStyles,
    DimSwimCombinations,
    DimTrainingPlans,
    DimTrainingTypes
)
from ..db.models.raw_data import RawDataSwimEvent, RawDataSwimSample
from .llm import SwimSegmentParser
import re, os
import numpy as np
import pandas as pd


# ----------
# schema
# ----------
@dataclass
class FactFieldMap:
    """
    数据字段映射关系
    """
    training_record_id: str

@dataclass
class FactSwimTrainingMap(FactFieldMap):
    """
    训练数据字段映射关系
    """
    date_id: str
    training_type_id: str
    training_plan_id: str
    style_id: str
    medley_style_id: str
    distance_meters: str
    total_duration_seconds: str
    avg_pace_seconds_per_100m: str
    swolf_raw: str
    swolf_normalized_25m: str
    avg_heart_rate: str
    max_heart_rate: str
    min_heart_rate: str
    stroke_count: str
    stroke_rate: str
    stroke_distance: str
    calories_burned: str
    water_temperature: str
    moving_time_seconds: str
    rest_time_seconds: str
    tss_seconds: str
    epoc: str
    pte: str
    pool_length: str
    personal_feeling: str
    anomaly_flags: str


@dataclass
class FactSwimSegmentMap(FactFieldMap):
    """
    分段数据字段映射关系
    """
    style_name: str
    medley_style_name: str
    distance_meters: str
    pool_length: str
    segment: str


@dataclass
class FactHeartRateZoneMap(FactFieldMap):
    """
    心率分布数据字段映射关系
    """
    total_duration: str
    heart_rate_zone: str



class Transformer:
    """
    转换器
    """
    def __init__(self, fields_map: FactFieldMap):
        """
        初始化转换器

        Args:
            fields_map: 字段映射关系，格式：{field_name: key in data row}
        """
        self._fields_map = fields_map

    def extract(self, row: dict) -> list:
        """
        提取数据
        
        Args:
            row: 输入行数据
        
        Returns:
            list of extracted data
        """
        pass
    

class FactSwimTrainingTransformer(Transformer):
    """
    训练数据事实表转换器
    """
    def __init__(self, fields_map: FactSwimTrainingMap, write_session: Session):
        """
        初始化转换器

        Args:
            fields_map: 字段映射关系，格式：{field_name: key in data row}
        """
        self._fields_map = fields_map
        self._write_session = write_session
        self._dim_id_cache = {}
        self._data_parsers = {
                        "training_record_id": (self._get_record_id, []),
                        "date_id": (self._get_dim_id, [DimDate, 'full_date', 'date_id', True]),
                        "training_type_id": (self._get_dim_id, [DimTrainingTypes,
                                                               'training_type_name', 'training_type_id']),
                        "training_plan_id": (self._get_dim_id,[DimTrainingPlans,
                                                              'training_plan_name', 'training_plan_id']),
                        "style_id": (self._get_dim_id,[DimSwimStyles, 
                                                      'style_name', 'style_id']),
                        "medley_style_id": (self._get_dim_id,[DimSwimCombinations,
                                                             'combination_name', 'combination_id']),
                        "distance_meters": (self._get_value, []),
                        "total_duration_seconds": (self._get_duration, []),
                        "avg_pace_seconds_per_100m": (self._get_duration, []),
                        "swolf_raw": (self._get_value, []),
                        "swolf_normalized_25m": (self._normalize_swolf, 
                                                 [float(os.getenv('SWOLF_NORMALIZED_25M_RATE',0.5)), 
                                                  'pool_length']),
                        "avg_heart_rate": (self._get_value, []),
                        "max_heart_rate": (self._get_value, []),
                        "min_heart_rate": (self._get_value, []),
                        "stroke_count": (self._get_value, []),
                        "stroke_rate": (self._get_value, []),
                        "stroke_distance": (self._get_value, []),
                        "calories_burned": (self._get_value, []),
                        "water_temperature": (self._get_value, []),
                        "moving_time_seconds": (self._get_duration, ['duration']),
                        "rest_time_seconds": (self._get_duration, []),
                        "tss_seconds": (self._get_value, []),
                        "epoc": (self._get_value, []),
                        "pte": (self._get_value, []),
                        "pool_length": (self._get_pool_length, []),
                        "personal_feeling": (self._get_value, []),
                        "anomaly_flags": (self._get_value, [])
                    }
    
    def extract(self, row: dict) -> list:
        """
        提取训练数据
        """
        result = {}
        for field_name, parser in self._data_parsers.items():
            key = getattr(self._fields_map, field_name)
            params = [row, key] + parser[1]
            result[field_name] = parser[0](*params)

        return [result]

    def _get_value(self, row: dict, key: str) -> Any:
        """
        获取字段值
        """
        return row.get(key)
    
    def _get_pool_length(self, row: dict, key: str) -> str:
        """
        获取泳池长度
        """
        return map_pool_length(row.get(key))
    
    def _get_duration(self, row: dict, key: str, backup_key: str = None) -> float:
        """
        获取时长
        """
        duration_str = row.get(key)
        if not duration_str and backup_key:
            duration_str = row.get(backup_key)
        return parse_duration_to_seconds(duration_str)
    
    def _get_record_id(self, row: dict, key: str) -> str:
        """
        获取训练记录ID
        """
        return generate_training_record_id(row.get(key))
    
    def _normalize_swolf(self, row: dict, key: str,
                         convert_rate: float, pool_length_key: str) -> int:
        """
        Normalize SWOLF to 25m equivalent.
        In a 50m pool: each lap is 50m, so stroke_count per lap is roughly double.
        Simple normalization: swolf_50m * convert_rate ≈ swolf_25m equivalent.
        Adjust formula based on your own calibration data.

        Args:
            convert_rate: 50m to 25m conversion rate
            pool_length_key: 泳池长度字段名
            row: 输入行数据
            key: 字段名
        """
        pool_length = map_pool_length(row.get(pool_length_key))
        swolf_raw = int(row.get(key) or 0)

        return normalize_swolf(convert_rate, swolf_raw, pool_length) 

    def _get_dim_id(self, row: dict, key: str, db_model: ProcessedData, 
                    foreign_key: str, id_key: str,
                    is_date_key: bool = False) -> Any:
        """
        获取维度ID
        """
        fk_str = row.get(key)
        if not fk_str:
            return 0
        
        table = db_model.__tablename__
        if is_date_key:
            fk_date = to_datetime(fk_str)
            fk_str = fk_date.strftime("%Y-%m-%d")
        if table not in self._dim_id_cache or fk_str not in self._dim_id_cache:
            try:
                column = getattr(db_model, foreign_key)
                id_column = getattr(db_model, id_key)
                id_value = self._write_session.scalar(select(id_column).where(column == fk_str))
            except Exception as e:
                raise ValueError(f"Failed to get relationship ID for {fk_str}")
            if table not in self._dim_id_cache:
                self._dim_id_cache[table] = {}
            if not id_value:
                try:
                    new_value = {foreign_key: fk_str}
                    if is_date_key:
                        new_value = db_model.create_raw_data(fk_date.date())
                    id_value = self._write_session.execute(insert(db_model).values(
                        **new_value
                    )).inserted_primary_key[0]
                except Exception as e:
                    raise ValueError(f"Failed to create new relationship ID for {fk_str}")
            self._dim_id_cache[table][fk_str] = id_value

        return self._dim_id_cache[table][fk_str]


class FactSwimSegmentTransformer(Transformer):
    """
    分段数据事实表转换器（旧数据流，LLM 提取）
    """
    def __init__(self, fields_map: FactSwimSegmentMap, 
                 data_parser: SwimSegmentParser,
                 batch_size: int = 10):
        self._fields_map = fields_map
        self._data_parser = data_parser
        self._batch_size = batch_size
        self._buffer = []

    def extract(self, row: dict) -> list:
        """提取分段数据"""
        segment = row.get(self._fields_map.segment, None)
        if segment:
            params = {
                "training_record_id": generate_training_record_id(row.get(self._fields_map.training_record_id)),
                "style_name": row.get(self._fields_map.style_name),
                "medley_style_name": row.get(self._fields_map.medley_style_name),
                "distance_meters": row.get(self._fields_map.distance_meters),
                "pool_length": row.get(self._fields_map.pool_length),
                "segment": segment,
            }
            self._buffer.append(params)

        return self.flush() if len(self._buffer) >= self._batch_size else []
    
    def flush(self) -> list:
        """刷新缓冲区，LLM 提取后计算 stroke相关数据"""
        result = []
        if self._buffer:
            raw_segments = self._data_parser.extract(self._buffer)
            result = self._compute_stroke_metric(raw_segments)
            self._buffer = []
        return result

    def _compute_stroke_metric(self, segments: list) -> list:
        """按规则计算 stroke相关的数据：
        - stroke_count: 划臂数
        - stroke_distance_cm: 划距
        - avg_pace_seconds_per_100m: 平均pace

        """
        if not segments:
            return segments

        df = pd.DataFrame(segments)
        if "training_record_id" not in df.columns or "group_id" not in df.columns:
            return segments

        # ── 计算划次与划距（原在 OpenAISwimSegmentParser 中，现移至此处）──
        if "segment_swolf" in df.columns and "segment_duration_seconds" in df.columns:
            is_agg_mask = df['segment_type'] == SegmentTypeEnum.AGGREGATE.value
            is_basic_mask = df['segment_type'] == SegmentTypeEnum.BASIC.value
            stroke_mask = (df["segment_swolf"] > 0) & is_basic_mask

            # 初始化 stroke_count
            df["segment_stroke_count"] = 0

            # 计算基本段的 stroke_count（仅当 swolf > 0）
            df.loc[stroke_mask, "segment_stroke_count"] = (
                df.loc[stroke_mask, 'segment_swolf'] - df.loc[stroke_mask, 'segment_duration_seconds']
            ).round().astype(int)

            # 聚合段的 stroke_count = 同组所有基本段的 stroke_count 之和
            if is_agg_mask.any():
                # 计算每个 (training_record_id, group_id) 下基本段的 stroke_count 总和
                group_sums = df[is_basic_mask].groupby(['training_record_id', 'group_id'])['segment_stroke_count'].sum()
                
                # 将聚合段的多重索引与 group_sums 对齐并赋值
                agg_idx = df[is_agg_mask].set_index(['training_record_id', 'group_id']).index
                df.loc[is_agg_mask, 'segment_stroke_count'] = group_sums.reindex(agg_idx).values
                
            df["segment_stroke_distance_cm"] = np.where(
                df["segment_stroke_count"] != 0,
                (df["segment_distance_meters"]
                 / df["segment_stroke_count"] * 100).round(),
                0,
            ).astype(int)
            df["segment_pace_seconds_per_100m"] = np.where(
                df["segment_distance_meters"] != 0,
                (df["segment_duration_seconds"]
                    / df["segment_distance_meters"] * 100).round(2),
                0,
            ).astype(float)

        return df.replace({np.nan: None, pd.NaT: None}).to_dict("records")
    

class FactHeartRateZoneTransformer(Transformer):
    """
    心率分布事实表转换器
    """
    def __init__(self, fields_map: FactHeartRateZoneMap):
        """
        初始化转换器

        Args:
            fields_map: 字段映射关系，格式：{field_name: key in data row}
        """
        from ..db.enums import HeartZoneEnum

        self._fields_map = fields_map
        self._zone_type_map = {
            "<132": HeartZoneEnum.ACTIVE_RECOVERY.value,
            "132 - 141": HeartZoneEnum.AEROBIC_ENDURANCE.value,
            "141 - 150": HeartZoneEnum.AEROBIC_POWER.value,
            "150 - 159": HeartZoneEnum.ANAEROBIC_ENDURANCE.value,
            ">159": HeartZoneEnum.EXTREME_ANAEROBIC.value
        }

    def extract(self, row: dict) -> list:
        """
        提取心率分布数据
        """
        params = {
            "zone_str": row.get(self._fields_map.heart_rate_zone),
            "total_duration": row.get(self._fields_map.total_duration),
            "record_id": generate_training_record_id(row.get(self._fields_map.training_record_id))
        }
        return self._parse_heart_rate_zones(**params)
    
    def _parse_heart_rate_zones(self, zone_str: str, 
                                total_duration: str, record_id: str) -> list[dict]:
        """
        Parse heart rate zones string to list of dicts.
        Expected format (flexible):
            ">159 : 0%, 00.0\n150 - 159 : 0%\n141 - 150 : 0%\n132 - 141 : 10%, 41.6\n<132 : 90%, 05'51"
        
        Args:
            zone_str: heart rate zones string
            total_duration: total duration of the session
            record_id: 训练记录ID
        Returns:
            list of dicts
        """

        results = []
        if not zone_str:
            return results
        # 更灵活的正则表达式，匹配多种格式的时间
        # 主要改进：
        # 1. 匹配 "区间名称: 百分比%, 时间" 格式
        # 2. 时间部分可以是多种格式：小数点格式(00.0)、分秒格式(05'51)、纯数字等
        pattern = re.compile(r"([^:]+):\s*(\d+)%\s*(?:,\s*([\d\.'‘’]+))?")
        total_duration_seconds = parse_duration_to_seconds(total_duration)
        
        for match in pattern.finditer(zone_str):
            zone_name = match.group(1).strip()
            percentage = int(match.group(2))
            
            # 处理时间部分
            if match.group(3):
                seconds = parse_duration_to_seconds(match.group(3).strip())
            else:
                seconds = round(total_duration_seconds * percentage / 100, 2)
            
            results.append({
                "training_record_id": record_id,
                "heart_rate_zone_type": self._zone_type_map.get(zone_name) \
                    if zone_name in self._zone_type_map else zone_name,
                "zone_time_percentage": percentage,
                "zone_cumulative_time_seconds": seconds,
            })
        
        return results


# ---------------------------------------------------------------------------
# 新数据流（自动解析）转换器
#   数据源：raw_data_swim_session / raw_data_swim_segment / raw_data_heart_rate_zone
#   目标表：fact_swim_training / fact_swim_segment / fact_heart_rate_zone
#   维度处理（日期/泳姿/混合类型/练习类型/练习计划）与旧数据流一致。
# ---------------------------------------------------------------------------

class FactSwimTrainingAutoTransformer(FactSwimTrainingTransformer):
    """
    训练事实表转换器（自动解析数据流）
    raw_data_swim_session → fact_swim_training

    维度解析逻辑与旧数据流 FactSwimTrainingTransformer 完全一致，
    仅数据源字段名不同，且固定 source_from = RawDataSourceEnum.AUTO。
    """
    def __init__(self, write_session: Session):
        # 不调用父类 __init__（其依赖旧数据字段映射），仅初始化维度解析所需属性
        self._write_session = write_session
        self._dim_id_cache: dict = {}

    def extract(self, session_row: dict) -> list:
        """
        提取训练事实数据

        Args:
            session_row: RawDataSwimSession.to_dict() 的结果（datetime 保留为 datetime）
        """
        row = session_row
        result = {
            "training_record_id": row.get("session_id"),
            "date_id": self._get_dim_id(row, "record_date", DimDate, "full_date", "date_id", True),
            "style_id": self._get_dim_id(row, "swim_style", DimSwimStyles, "style_name", "style_id"),
            "medley_style_id": self._get_dim_id(row, "medley_style", DimSwimCombinations,
                                                "combination_name", "combination_id"),
            "training_type_id": self._get_dim_id(row, "training_type", DimTrainingTypes,
                                                  "training_type_name", "training_type_id"),
            "training_plan_id": self._get_dim_id(row, "training_plan", DimTrainingPlans,
                                                  "training_plan_name", "training_plan_id"),
            "distance_meters": row.get("distance_meters"),
            "total_duration_seconds": row.get("duration_seconds"),
            "avg_pace_seconds_per_100m": row.get("avg_pace_seconds_per_100m"),
            "swolf_raw": row.get("avg_swolf"),
            "swolf_normalized_25m": self._normalize_swolf(
                row, "avg_swolf", float(os.getenv("SWOLF_NORMALIZED_25M_RATE", 0.5)), "pool_length"),
            "avg_heart_rate": row.get("avg_heart_rate"),
            "max_heart_rate": row.get("max_heart_rate"),
            "min_heart_rate": row.get("min_heart_rate"),
            "stroke_count": row.get("stroke_count"),
            "stroke_rate": row.get("stroke_rate"),
            "stroke_distance": row.get("stroke_distance_cm"),
            "calories_burned": row.get("calories_burned"),
            "water_temperature": row.get("water_temperature_c"),
            "moving_time_seconds": row.get("moving_time"),
            "rest_time_seconds": row.get("rest_time"),
            "tss_seconds": row.get("tss"),
            "epoc": row.get("epoc"),
            "pte": row.get("pte"),
            "pool_length": map_pool_length(row["pool_length"]) if row.get("pool_length") else None,
            "personal_feeling": row.get("personal_feeling"),
            "anomaly_flags": row.get("anomaly_flags"),
            "source_from": RawDataSourceEnum.AUTO.value,
        }
        return [result]


class FactSwimSegmentAutoTransformer:
    """
    分段事实表转换器（自动解析数据流）
    raw_data_swim_segment → fact_swim_segment

    规则：
      1. 保留「基本 / 手动 / 空闲」分段
      2. 按开始时间排序后，重置连续的 segment_number
      3. 计算划距 segment_stroke_distance_cm（矢量化 np.where）
      4. 空闲分段参与分组边界判定；
         空闲分段 group_id = 左侧相邻游进分段的 group_id（首空闲 → 0）
    """
    _OUTPUT_TYPES = [SegmentTypeEnum.BASIC.value,
                     SegmentTypeEnum.MANUAL.value,
                     SegmentTypeEnum.IDLE.value]
    _IDLE_TYPE = SegmentTypeEnum.IDLE.value

    def extract(self, session_id: str, segment_rows: list) -> list:
        """
        提取分段事实数据

        Args:
            session_id: 训练记录ID（= raw_data_swim_session.session_id）
            segment_rows: 该会话下（已按 window_type 过滤）的 RawDataSwimSegment.to_dict() 列表，
                          datetime 字段保留为 datetime
        """
        if not segment_rows:
            return []

        need_map = {
            "session_id": "training_record_id",
            "start_time": "segment_start_time",
            "end_time": "segment_end_time",
            "segment_type": "segment_type",
            "swim_style": "segment_stroke",
            "distance_meters": "segment_distance_meters",
            "duration_seconds": "segment_duration_seconds",
            "avg_pace_seconds_per_100m": "segment_pace_seconds_per_100m",
            "avg_swolf": "segment_swolf",
            "stroke_count": "segment_stroke_count",
            "stroke_rate": "segment_stroke_rate",
            "avg_heart_rate": "segment_avg_heart_rate",
            "max_heart_rate": "segment_max_heart_rate",
            "min_heart_rate": "segment_min_heart_rate",
            "calories_burned": "segment_calories_burned",
            "water_temperature_c": "segment_water_temperature"
        }
        df = pd.DataFrame(segment_rows, columns=need_map.keys())
        df['start_time'] = pd.to_datetime(df['start_time'])
        df['end_time'] = pd.to_datetime(df['end_time'])

        # 按开始时间排序（空闲分段也需参与分组边界判定）
        df = df.sort_values("start_time", kind="stable").reset_index(drop=True)

        # 使用累积和分组方式：
        #  空闲分段 = 分割点；is_idle.cumsum() 自然形成分组窗口
        #  “空闲”分段的group_id=相邻游进分段（向左）的 group_id
        #  首空闲分段 group_id = 0，而尾空闲分段 group_id = -1
        is_idle = df["segment_type"] == self._IDLE_TYPE
        raw_group = is_idle.shift(1, fill_value=False)
        if is_idle[0]:
            df["group_id"] = raw_group.cumsum()
        else:
            df["group_id"] = raw_group.cumsum() + 1

        last_idle_index = is_idle.index[-1]
        if is_idle[last_idle_index]:
            df.loc[last_idle_index, "group_id"] = -1

        # 重新编号（所有类型连续）
        df["segment_number"] = range(1, len(df) + 1)

        # 计算划距
        df["segment_stroke_distance_cm"] = np.where(
            df['stroke_count'] != 0,
            (df['distance_meters'] / df['stroke_count'] * 100).round(),
            0,
        )

        df.rename(columns=need_map, inplace=True)
        facts = df.replace({np.nan: None, pd.NaT: None}).to_dict(orient="records")

        return facts


class FactHeartRateZoneAutoTransformer:
    """
    心率区间事实表转换器（自动解析数据流）
    raw_data_heart_rate_zone → fact_heart_rate_zone（直接提取转换）
    """
    def extract(self, zone_rows: list, session_id: str) -> list:
        """
        提取心率区间事实数据

        Args:
            zone_rows: 该会话下的 RawDataHeartRateZone.to_dict() 列表
            session_id: 训练记录ID（= raw_data_heart_rate_zone.session_id）
        """
        facts = []
        for z in zone_rows:
            facts.append({
                "training_record_id": session_id,
                "heart_rate_zone_type": z.get("zone_name"),
                "zone_time_percentage": z.get("zone_percentage"),
                "zone_cumulative_time_seconds": z.get("zone_seconds"),
            })
        return facts


class FactSwimSampleAutoTransformer:
    """
    采样点事实表转换器（自动解析数据流）
    raw_data_swim_sample → fact_swim_sample（直接提取转换）
    """

    def extract(self, sample_rows: list) -> list:
        facts = []
        for s in sample_rows:
            if isinstance(s, RawDataSwimSample):
                s = s.to_dict(time_format=None)
            facts.append({
                "training_record_id": s.get("session_id"),
                "sample_timestamp": s.get("sample_timestamp"),
                "heart_rate_bpm": s.get("heart_rate_bpm"),
                "avg_pace_seconds_per_100m": s.get("avg_pace_seconds_per_100m"),
                "water_temperature_c": s.get("water_temperature_c"),
                "distance_meters": s.get("distance_meters"),
            })
        return facts


class FactSwimEventAutoTransformer:
    """
    事件事实表转换器（自动解析数据流）
    raw_data_swim_event → fact_swim_event（直接提取转换）
    """

    def extract(self, event_rows: list) -> list:
        facts = []
        for e in event_rows:
            if isinstance(e, RawDataSwimEvent):
                e = e.to_dict(time_format=None)
            facts.append({
                "training_record_id": e.get("session_id"),
                "event_timestamp": e.get("event_timestamp"),
                "event_name": e.get("event_name"),
                "event_type": e.get("event_type"),
                "prev_pool_length_duration_seconds": e.get("prev_pool_length_duration_seconds"),
                "prev_pool_length_style": e.get("prev_pool_length_style"),
                "total_lengths": e.get("total_lengths"),
                "distance_meters": e.get("distance_meters"),
            })
        return facts


# -----------
# Utils
# -----------
def parse_duration_to_seconds(duration_str: str) -> float:
    """
    Convert duration string to total seconds.
    Supports formats:
        "02'20"   → 140.0   (minutes'seconds)
        "1:02:20" → 3740.0  (hours:minutes:seconds)
        "02:20"  → 140.0
        "19.20" → 19.2  (just seconds)
    
    returns:
        total seconds
    """
    str = duration_str.strip() if duration_str else ""
    if not str:
        return 0
    
    re_exps = [
        (r"(\d+)[:'‘’](\d{2,}(?:\.\d+)?)", 2),  # mm'ss.s  or  m'ss
        (r"(\d+(?:\.\d+)?)", 1),  # ss.s or ss
        (r"(\d+):(\d+):(\d{2,}(?:\.\d+)?)", 3),  # hh:mm:ss or mm:ss
    ]

    for re_exp, group_count in re_exps:
        m = re.fullmatch(re_exp, str)
        if m:
            return round(sum(float(m.group(i)) * pow(60, group_count-i) for i in range(1, group_count + 1)),2)
        
    raise ValueError(f"Invalid duration string: {duration_str}")


def to_datetime(datetime_str: str) -> datetime:
    """
    Convert datetime string to datetime.
    
    Raises:
        ValueError: If the string cannot be parsed
    """
    import pandas as pd

    try:
        return pd.to_datetime(datetime_str)
    except Exception as e:
        raise ValueError(f"Cannot parse datetime: {datetime_str}") from e



def map_pool_length(pool_length_str: str) -> str:
    """Normalize pool length to enum value: '25m' or '50m'"""
    s = pool_length_str.strip().lower()
    
    # 精确匹配 25m 或 50m
    if re.fullmatch(r"25m?|25米", s):
        return PoolLengthEnum.POOL_25M.value
    if re.fullmatch(r"50m?|50米", s):
        return PoolLengthEnum.POOL_50M.value
    
    raise ValueError(f"Invalid pool length: '{pool_length_str}'. Expected '25m' or '50m'")


def normalize_swolf(convert_rate: float, swolf_raw: int, pool_length: str) -> int:
    """
    Normalize SWOLF to 25m or 50m pool length.
    
    Args:
        convert_rate: conversion rate from raw SWOLF to 25m equivalent
        swolf_raw: raw SWOLF value
        pool_length: pool length
    Returns:
        normalized SWOLF value
    """ 
    if pool_length == PoolLengthEnum.POOL_50M.value:
        return round(swolf_raw * convert_rate)
    return swolf_raw


def generate_training_record_id(record_date: str|datetime) -> str:
    """Generate a stable 14-char training_record_id..."""
    try:
        if isinstance(record_date, str):
            dt = to_datetime(record_date)
        else:
            dt = record_date
    except ValueError as e:
        raise ValueError(f"Invalid date for record_id: {record_date}") from e
    return dt.strftime("%Y%m%d%H%M%S")

