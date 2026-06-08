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
from ..db.enums import PoolLengthEnum
from ..db.models.processed_data import (
    DimDate,
    DimSwimStyles,
    DimSwimCombinations,
    DimTrainingPlans,
    DimTrainingTypes
)
from .llm import SwimSegmentParser
import re, os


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
                        "personal_feeling": (self._get_value, [])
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
    分段数据事实表转换器
    """
    def __init__(self, fields_map: FactSwimSegmentMap, 
                 data_parser: SwimSegmentParser,
                 batch_size: int = 10):
        """
        初始化转换器

        Args:
            fields_map: 字段映射关系，格式：{field_name: key in data row}
            data_parser: 数据解析器
            batch_size: 批量大小
        """
        self._fields_map = fields_map
        self._data_parser = data_parser
        self._batch_size = batch_size
        self._buffer = []

    def extract(self, row: dict) -> list:
        """
        提取分段数据
        """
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
        """
        刷新数据
        """
        result = []
        if self._buffer:
            result = self._data_parser.extract(self._buffer)
            self._buffer = []
        return result
    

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

