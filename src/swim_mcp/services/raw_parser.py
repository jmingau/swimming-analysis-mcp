"""
src/swim_mcp/services/raw_parser.py

原始数据文件解析器：
- FIT 文件解析
- JSON 文件解析
"""
from pathlib import Path
from fitparse import FitFile
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from typing import Any, Dict, List, Optional, Callable, Tuple
from ..db.enums import (
    RawFileTypeEnum, PoolLengthEnum, HeartZoneEnum,
    RawParseTrainingFlags, RawParseAnomalyFlags, SegmentTypeEnum
)
from ..utils.metric_calculate import (
    get_avg_stroke_distance_cm,
    get_avg_stroke_rate
)
from ..utils.elt import generate_training_record_id
from dataclasses import dataclass, asdict
from collections import defaultdict
import json, hashlib
import pandas as pd
import numpy as np


# ----------
# schemas
# ----------
@dataclass
class MappingColumn:
    key: str
    required: bool = False
    default: Optional[Any] = None
    formatter: Tuple[Callable[[Any], Any], Any] | Callable[[Any], Any] = None


@dataclass
class RawFileSchema:
    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class DeviceInfo(RawFileSchema):
    device_name: str = None
    device_serial_number: str = None
    device_manufacturer: str = None
    device_product: str = None
    device_product_name: str = None


@dataclass
class RawFileInfo:
    original_file_name: str
    file_size: int
    file_type: str
    file_hash: str
    

@dataclass
class RawFileMetadata(DeviceInfo, RawFileInfo):  
    swim_record_date: datetime = None


@dataclass
class RawFileSwimData(RawFileSchema):
    file_id: int
    source_type: str
    swim_session: dict
    swim_length_segments: List[dict]
    swim_lap_segments: List[dict]
    swim_heart_rate_zones: List[dict]
    swim_samples: List[dict]
    device_info: DeviceInfo
    swim_events: List[dict] = None
    anomaly_flags: set = None
    training_flag: str = None


class RawFileNotSupportedError(ValueError):
    """文件格式不支持"""

class RawFileInvalidError(ValueError):
    """文件格式无效"""


class RawFileParser:
    """原始数据文件解析器"""
    ANORMAL_SWIM_STYLE = "unknown"
    SWIM_STYLE_MAP = {
        "freestyle": "自由泳",
        "backstroke": "仰泳",
        "butterfly": "蝶泳",
        "breaststroke": "蛙泳",
        "back": "仰泳",
        "free": "自由泳",
        "breast": "蛙泳",
    }

    def __init__(self, file_path: str, check_file: bool = True, file_id: int = 0):
        if check_file:
            self._check_file(file_path)
        self.file_path = file_path
        self.file_id = file_id
        self._init_zone_type_map()

    def _init_zone_type_map(self):
        self._zone_type_map = (
            HeartZoneEnum.ACTIVE_RECOVERY.value,
            HeartZoneEnum.AEROBIC_ENDURANCE.value,
            HeartZoneEnum.AEROBIC_POWER.value,
            HeartZoneEnum.ANAEROBIC_ENDURANCE.value,
            HeartZoneEnum.EXTREME_ANAEROBIC.value
        )

    def parse(self) -> RawFileSwimData:
        """解析原始数据文件"""
        pass

    def _check_file(self, file_path: str):
        """
        检查文件格式
        
        Args:
            file_path (str): 文件路径
        Raises:
            RawFileNotSupportedError: 文件格式不支持
        """
        if not check_raw_file(file_path):
            raise RawFileNotSupportedError(f"不支持的文件类型！'{file_path}'!")

    def get_file_metadata_from_content(self, content: bytes) -> RawFileMetadata:
        """
        根据内容获取元数据

        Args:
            content (bytes): 文件内容
        Returns:
            RawFileMetadata: 元数据
        """
        if not content:
            raise RawFileInvalidError("文件内容不能为空！")
        
        file_type = Path(self.file_path).suffix.strip(".").upper()
        return RawFileMetadata(**{
            "file_size": len(content),
            "file_type": file_type,
            "original_file_name": self.file_path,
            "file_hash": compute_file_hash(content)
        })
    
    def _extract(self, data_source: Dict[str, Any], fields_mapping: Dict[str,MappingColumn]) -> Dict[str, Any]:
        """
        使用字段映射表从数据源中提取数据

        Args:
            data_source: 数据源
            fields_mapping: 字段映射表

        Returns:
            Dict[str, Any]: 提取的数据
        """
        result = {}
        for field_name, mapping_column in fields_mapping.items():
            result[field_name] = self._get_field_value(data_source, mapping_column)

        return result
    
    def _get_field_value(self, data_source: dict, mapping_column: MappingColumn) -> Any:
        """
        获取字段值

        Args:
            data_source: 数据源
            mapping_column: 字段映射列
        Returns:
            Any: 字段值
        Raises:
            KeyError: 缺少字段 (if required and no candidate found)
        """
        source, found = self._get_extract_source(data_source, mapping_column)
        
        if not found:
            if mapping_column.required:
                # Raise error with the first candidate key or all candidates for clarity
                raise KeyError(f"提取数据错误！缺少必要字段 '{mapping_column.key}'。")
            return mapping_column.default
  
        return self._call_formatter(source, mapping_column.formatter)
    
    def _get_extract_source(self, data_source: dict, mapping_column: MappingColumn) -> Tuple[Any, bool]:
        """
        获取字段源数据

        Args:
            data_source: 数据源
            mapping_column: 字段映射列
        Returns:
            Tuple[Any, bool]: (字段源数据, 是否找到有效值)
        """
        # 解析源数据的键（格式key.sub_key[.sub_key]|key2.sub_key...)
        all_keys = mapping_column.key.split("|")
        
        for ks in all_keys:
            source = data_source.copy()
            keys = ks.split(".")
            valid_path = True
            
            for k in keys:
                if isinstance(source, dict):
                    if k not in source:
                        valid_path = False
                        break
                    source = source[k]
                elif isinstance(source, list):
                    try:
                        k_idx = int(k)
                        if 0 <= k_idx < len(source):
                            source = source[k_idx]
                        else:
                            valid_path = False
                            break
                    except (ValueError, IndexError):
                        valid_path = False
                        break
                else:
                    # If source is neither dict nor list, we can't traverse further
                    valid_path = False
                    break
            
            if valid_path:
                return source, True
        
        # If none of the candidates were found
        return mapping_column.default, False
    
    def _call_formatter(self, value: Any, 
                        formatter: Tuple[Callable[[Any], Any],Any] | Callable[[Any], Any]
        ) -> Any:
        """
        调用格式化函数

        Args:
            value: 值
            formatter: 格式化函数和参数, 或者格式函数
        Returns:
            Any: 格式化后的值
        """
        if formatter is None:
            return value
        if isinstance(formatter, tuple):
            _func, _args = formatter
        else:
            _func, _args = formatter, None
        if not callable(_func):
            raise ValueError(f"格式化函数必须是可调用对象！{_func}不可调用！")
        if isinstance(_args, dict):
            value = _func(value, **_args)
        elif isinstance(_args, list):
            value = _func(value, *_args)
        elif _args is not None:
            value = _func(value, _args)
        else:
            value = _func(value)
        return value


class FitRawFileParser(RawFileParser):
    """原始 FIT 文件解析器"""
    REQUIRED_FILE_FIELDS = {'activity', 'developer_data_id', 'event', 
                   'field_description', 'file_id', 'record', 'session'}

    def _check_file(self, file_path: str):
        """检查文件格式"""
        ext = Path(file_path).suffix.lower()
        if ext != RawFileTypeEnum.FIT.value.lower():
            raise RawFileNotSupportedError("文件必须是 FIT 格式！文件格式：{ext}！")
    
    def parse(self) -> RawFileSwimData:
        fitfile = FitFile(self.file_path)
        if not self._is_swim_fitfile(fitfile):
            raise RawFileInvalidError("FIT 文件数据格式无效！非游泳数据文件！")

        swim_session = self._get_swim_session_data(fitfile)
        swim_segments, swim_samples = self._get_swim_segment_sample(fitfile)

        return RawFileSwimData(
            file_id=self.file_id,
            source_type=RawFileTypeEnum.FIT.value,
            swim_session=swim_session,
            swim_heart_rate_zones=self._get_swim_heart_rate_zone_data(fitfile),
            swim_length_segments=swim_segments['PoolLength'],
            swim_lap_segments=swim_segments['Lap'],
            swim_samples=swim_samples,
            device_info=self._get_divice_info(fitfile),
            anomaly_flags=swim_session.get("anomaly_flags"),
            training_flag=swim_session.get("training_flag")
        )

    def get_file_metadata_from_content(self, content) -> RawFileMetadata:
        """
        根据内容获取元数据

        Args:
            content (bytes): 文件内容
        Returns:
            RawFileMetadata: 元数据
        Raises:
            RawFileInvalidError: FIT 文件格式无效
            FitParseError
        """
        metadata = super().get_file_metadata_from_content(content)
        
        fitfile = FitFile(content)
        if not self._is_swim_fitfile(fitfile):
            raise RawFileInvalidError("FIT 文件数据格式无效！非游泳数据文件！")
        # 游泳会话数据
        session = self._get_fitfile_msg_dict(fitfile, "session")
        start_time = session.get("start_time")

        metadata.swim_record_date = _extract_record_date(_utc_to_local_time(start_time))
        device_info = self._get_divice_info(fitfile)
        metadata.device_manufacturer = device_info.device_manufacturer
        metadata.device_product_name = device_info.device_product_name
        metadata.device_product = device_info.device_product
        metadata.device_name = device_info.device_name
        metadata.device_serial_number = device_info.device_serial_number

        return metadata
    
    def _is_swim_fitfile(self, fitfile: FitFile) -> bool:
        """
        是否合格的游泳FIT文件
        
        Args:
            fitfile (FitFile): FIT 文件
            
        Returns:
            bool: 是否合格的游泳FIT文件
        """
        fields = {m.name for m in fitfile.get_messages()}
        same_fields = self.REQUIRED_FILE_FIELDS & fields
        is_swim_sport = has_start_time = False
        if same_fields == self.REQUIRED_FILE_FIELDS:
            for m in fitfile.get_messages("session"):
                for f in m.fields:
                    if f.name == "start_time":
                        has_start_time = True
                    if f.name == "sport":
                        is_swim_sport = (f.value.lower() == "swimming")
        return (is_swim_sport and has_start_time)
    
    def _get_fitfile_msg_dict(self, fitfile: FitFile, field_name: str) -> Dict[str, Any]:
        """
        获取文件记录的指定字段信息

        Args:
            fitfile (FitFile): FIT 文件
            field_name (str): 指定字段名称
        Returns:
            Dict[str, Any]: 文件记录的指定字段信息
        """
        return {f.name: f.value for m in fitfile.get_messages(field_name) for f in m.fields}
    
    def _get_fitfile_msg_list(self, fitfile: FitFile, field_name: str) -> List[Dict[str, Any]]:
        """
        获取文件记录的指定字段信息

        Args:
            fitfile (FitFile): FIT 文件
            field_name (str): 获取字段名称
        Returns:
            List[Dict[str, Any]]: 文件记录的指定字段信息
        """
        return [{f.name: f.value for f in m.fields} for m in fitfile.get_messages(field_name)]

    def _get_swim_session_data(self, fitfile: FitFile) -> Dict[str, Any]:
        """
        获取游泳记录基本数据

        Args:
            fitfile (FitFile): fit 文件对象

        Returns:
            Dict[str, Any]: 游泳记录基本数据
        """
        extract_map = {
            # 基本信息
            "record_date":  MappingColumn("start_time", True, 
                                          formatter=lambda x: _extract_record_date(_utc_to_local_time(x))),
            "distance_meters":  MappingColumn("total_distance", False, 0, round),
            "duration_seconds":  MappingColumn("total_timer_time", True, formatter=_format_seconds),
            "pool_length":  MappingColumn("pool_length", 
                                          default=PoolLengthEnum.POOL_50M.value,
                                          formatter=_format_pool_length),
            "moving_time":  MappingColumn("total_elapsed_time", False, 0, _format_seconds),
            # 配速与划水
            "avg_pace_seconds_per_100m":  MappingColumn("avg_speed", False, 0, _convert_avg_pace),
            "avg_swolf":  MappingColumn("avg_swolf", False, 0, _convert_swolf),
            # 心率
            "avg_heart_rate":  MappingColumn("avg_heart_rate"),
            "max_heart_rate":  MappingColumn("max_heart_rate"),
            "min_heart_rate":  MappingColumn("min_heart_rate"),
            # 体能指标
            "calories_burned":  MappingColumn("total_calories"),
            "tss":  MappingColumn("training_stress_score", formatter=round),
            "epoc":  MappingColumn("peak_epoc", formatter=round),
            "pte":  MappingColumn("total_training_effect"),
            "recovery_time":  MappingColumn("recovery_time", formatter=_format_seconds),
            # 其他
            "water_temperature_c":  MappingColumn("avg_temperature"),
            "personal_feeling":  MappingColumn("feeling", formatter=_extract_personal_feeling),
            "remark":  MappingColumn("description")
        }
        session = self._get_fitfile_msg_dict(fitfile, "session")
        session_data = self._extract(session, extract_map)
        session_data["session_id"] = generate_training_record_id(session_data["record_date"])
        session_data["file_id"] = self.file_id
        session_data["source_type"] = RawFileTypeEnum.FIT.value
        session_data["pause_time"] = 0
        session_data["trainging_load_peak"] = None
        training_flag = self._validate_training_flag(session)
        session_data["training_flag"] = training_flag
        raw_length = self._get_fitfile_msg_list(fitfile, "length")
        stroke_count = 0
        moving_time = 0.0
        for l in raw_length:
            _length_type = l.get("length_type", "")
            if _length_type.lower() == "active":
                stroke_count += int(l.get("total_strokes", 0))
                moving_time += float(l.get("total_timer_time", 0))
        moving_time = round(moving_time,2)
        anomaly_flags = self._validate_anomaly_flags(session, raw_length)
        swim_style = self._get_swim_style(session, raw_length)
        if swim_style == self.ANORMAL_SWIM_STYLE:
            anomaly_flags = (anomaly_flags or set()) | {RawParseAnomalyFlags.STROKE_MISMATCH.value}
        
        session_data["swim_style"] = swim_style
        session_data["moving_time"] = moving_time
        session_data["rest_time"] = round(session_data["duration_seconds"] - moving_time, 2)
        continuous_flags = (RawParseTrainingFlags.CONTINUOUS.value,
                            RawParseTrainingFlags.COOL_DOWN.value,
                            RawParseTrainingFlags.WARM_UP.value)
        if training_flag in continuous_flags and session_data["rest_time"] >= 10:
            anomaly_flags = (anomaly_flags or set()) | {RawParseAnomalyFlags.REST_TIME_ERROR.value}

        session_data["anomaly_flags"] = anomaly_flags
        session_data["stroke_count"] = stroke_count
        session_data["stroke_distance_cm"] = get_avg_stroke_distance_cm(session_data["distance_meters"], 
                                                                       stroke_count)
        session_data["stroke_rate"] = get_avg_stroke_rate(stroke_count, moving_time)
        
        # 处理无划臂或者是单臂分解非完整划水的技术指标(划距，划数，划频，SWOLF)
        if training_flag in (RawParseTrainingFlags.NO_STROKE.value,
                             RawParseTrainingFlags.SINGLE_STROKE.value):
            for k in ("avg_swolf", "stroke_count", "stroke_distance_cm", "stroke_rate"):
                session_data[k] = 0

        return session_data
    
    def _get_swim_style(self, 
                        raw_session: Dict[str, Any], 
                        raw_length: List[Dict[str, Any]]) -> str:
        """
        获取游泳记录泳姿
        
        Args:
            raw_session (Dict[str, Any]): 游泳记录基本数据
            raw_length (List[Dict[str, Any]]): 游泳记录长度数据
        
        Returns:
            str: 泳姿信息
        """
        description = raw_session.get("description", "")
        style_map = {"混合泳", "反蛙泳"} | set(self.SWIM_STYLE_MAP.values())
        for style in style_map:
            if style in description:
                return style
        if '混合' in description or '组合' in description:
            return "混合泳"
    
        length_swim_styles = {l.get('swim_stroke') for l in raw_length if l.get('swim_stroke')}
        _len_ = len(length_swim_styles)
        if _len_ > 1:
            return "混合泳"
        elif _len_ == 1:
            return _convert_swim_style(length_swim_styles.pop())
        else:
            return self.ANORMAL_SWIM_STYLE

    def _get_swim_segment_sample(self, fitfile: FitFile) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        """
        获取游泳记录分段数据
        
        Args:
            fitfile (FitFile): fit 文件对象
        
        Returns:
            Tuple[Dict[str, Any], List[Dict[str, Any]]]: 游泳记录分段数据, 时序采样数据
        """
        extract_map = {
            # 基本信息
            "start_time": MappingColumn("start_time", True,
                                          formatter=lambda x: _remove_microseconds(_utc_to_local_time(x))),
            "end_time": MappingColumn("timestamp", True,
                                       formatter=lambda x: _remove_microseconds(_utc_to_local_time(x))),
            "swim_style": MappingColumn("swim_stroke", formatter=_convert_swim_style),
            "distance_meters":  MappingColumn("total_distance", formatter=round),
            "duration_seconds":  MappingColumn("total_timer_time", True, formatter=_format_seconds),
            "segment_type": MappingColumn("length_type|lap_trigger", formatter=_convert_segment_type),
            # 配速与划水
            "avg_pace_seconds_per_100m":  MappingColumn("avg_speed", formatter=_convert_avg_pace),
            "avg_swolf":  MappingColumn("avg_swolf", formatter=_convert_swolf),
            "stroke_rate":  MappingColumn("avg_swimming_cadence"),
            "stroke_count":  MappingColumn("total_strokes"),
            # 心率
            "avg_heart_rate":  MappingColumn("avg_heart_rate"),
            "max_heart_rate":  MappingColumn("max_heart_rate"),
            "min_heart_rate":  MappingColumn("min_heart_rate"),
            # 体能指标
            "calories_burned":  MappingColumn("total_calories"),
            # 其他
            "water_temperature_c":  MappingColumn("avg_temperature")
        }
        session = self._get_fitfile_msg_dict(fitfile, "session")
        record_date = _extract_record_date(_utc_to_local_time(session.get("start_time")))
        session_id = generate_training_record_id(record_date)
        pool_length = session.get('pool_length')
        raw_segments = {
            "PoolLength": self._get_fitfile_msg_list(fitfile, "length"),
            "Lap": self._get_fitfile_msg_list(fitfile, "lap")
        }
        segments = []
        samples = self._get_swim_sample_data(fitfile)
        samples_df = None
        if samples:
            samples_df = pd.DataFrame(samples)
            # Ensure sample_timestamp is datetime object if it isn't already
            if 'sample_timestamp' in samples_df.columns:
                samples_df['sample_timestamp'] = pd.to_datetime(samples_df['sample_timestamp'])
        segment_data = {"PoolLength": [], "Lap": []}
        for key, segments in raw_segments.items():
            for number, data_source in enumerate(segments, start=1):
                event = data_source.get("event").lower()
                if event == 'workout_step':
                    continue

                data = self._extract(data_source, extract_map)
                data["session_id"] = session_id
                data["file_id"] = self.file_id
                data["source_type"] = RawFileTypeEnum.FIT.value
                data["segment_number"] = number
                data["record_date"] = record_date

                # Supplement HR data from samples using pandas
                start_time = data.get("start_time")
                end_time = data.get("end_time")
                
                if event == 'length':
                    if data['segment_type'] == SegmentTypeEnum.BASIC.value:
                        data['distance_meters'] = int(pool_length)
                    if samples_df is not None:
                        hr_stats = self._calculate_length_hr_stats(samples_df, start_time, end_time)
                        # Only update if we found valid HR data in samples
                        if hr_stats["avg_heart_rate"] is not None:
                            data["avg_heart_rate"] = hr_stats["avg_heart_rate"]
                            data["max_heart_rate"] = hr_stats["max_heart_rate"]
                            data["min_heart_rate"] = hr_stats["min_heart_rate"]
                            data["water_temperature_c"] = hr_stats["water_temperature_c"]
                segment_data[key].append(data)

        return segment_data, samples
    
    def _calculate_length_hr_stats(self, 
                                samples_df: pd.DataFrame, 
                                start_time: datetime, 
                                end_time: datetime) -> Dict[str, Optional[int]]:
        """
        Calculate min, max, avg heart rate from samples DataFrame within a time range.
        
        Args:
            samples_df: DataFrame with 'sample_timestamp' and 'heart_rate_bpm'.
            start_time: Segment start time.
            end_time: Segment end time.
            
        Returns:
            Dict with 'min_heart_rate', 'max_heart_rate', 'avg_heart_rate'.
        """
        if samples_df is None or samples_df.empty or not start_time or not end_time:
            return {
                "min_heart_rate": None,
                "max_heart_rate": None,
                "avg_heart_rate": None,
                "water_temperature_c": None
            }
        
        # Filter samples within the range [start_time, end_time]
        # Ensure sample_timestamp is datetime for comparison
        mask = (samples_df['sample_timestamp'] >= start_time) & (samples_df['sample_timestamp'] <= end_time)
        filtered_df = samples_df.loc[mask, ['heart_rate_bpm','water_temperature_c']]
        
        if filtered_df.empty:
            return {
                "min_heart_rate": None,
                "max_heart_rate": None,
                "avg_heart_rate": None,
                "water_temperature_c": None
            }
        agg_result = filtered_df.agg({
            'heart_rate_bpm': ['min', 'max', 'mean'],
            'water_temperature_c': ['mean']
        })
        agg_result = agg_result.replace(np.nan, None)
            
        return {
            "min_heart_rate": round(agg_result['heart_rate_bpm']['min']) if agg_result['heart_rate_bpm']['min'] is not None else None,
            "max_heart_rate": round(agg_result['heart_rate_bpm']['max']) if agg_result['heart_rate_bpm']['max'] is not None else None,
            "avg_heart_rate": round(agg_result['heart_rate_bpm']['mean']) if agg_result['heart_rate_bpm']['mean'] is not None else None,
            "water_temperature_c": round(agg_result['water_temperature_c']['mean']) if agg_result['water_temperature_c']['mean'] is not None else None
        }

    def _get_swim_heart_rate_zone_data(self, fitfile: FitFile) -> List[Dict[str, Any]]:
        """
        获取心率区间数据
        
        Args:
            fitfile (FitFile): fit 文件对象
        
        Returns:
            List[Dict[str, Any]]: 心率区间数据
        """
        extract_map = {
            # 基本信息
            "record_date": MappingColumn("start_time", True, 
                                          formatter=lambda x: _extract_record_date(_utc_to_local_time(x))),
            "total_duration":  MappingColumn("total_timer_time", True, formatter=_format_seconds),
            "hr_zone": MappingColumn("time_in_hr_zone", True)
        }
        zone_data = self._extract(self._get_fitfile_msg_dict(fitfile, "session"), extract_map)
        session_id = generate_training_record_id(zone_data["record_date"])
        total_duration = zone_data["total_duration"]
        zones = []
        hr_zones = list(zone_data["hr_zone"])
        for number, zone in enumerate(self._zone_type_map):
            seconds = _format_seconds(hr_zones[number])
            percentage = round(seconds / total_duration * 100) if total_duration > 0 else 0

            zones.append({
                "session_id": session_id,
                "file_id": self.file_id,
                "source_type": RawFileTypeEnum.FIT.value,
                "record_date": zone_data["record_date"],
                "zone_number": number+1,
                "zone_name": zone,
                "zone_percentage": percentage,
                "zone_seconds": seconds
            })

        return zones

    def _get_swim_sample_data(self, fitfile: FitFile) -> List[Dict[str, Any]]:
        """
        获取采样数据
        Args:
            fitfile (FitFile): fit 文件对象
            
        Returns:
            List[Dict[str, Any]]: 采样数据列表
        """
        metric_field_map = {
            "timestamp": MappingColumn("sample_timestamp", formatter=lambda x: _remove_microseconds(_utc_to_local_time(x))),
            "heart_rate":  MappingColumn("heart_rate_bpm"),
            "speed":  MappingColumn("avg_pace_seconds_per_100m", formatter=_convert_avg_pace),
            "distance": MappingColumn("distance_meters", formatter=round),
            "temperature":  MappingColumn("water_temperature_c")
        }
        extract_map = {
            # 基本信息
            "record_date": MappingColumn("start_time", True, 
                                          formatter=lambda x: _extract_record_date(_utc_to_local_time(x)))
        }
        session = self._extract(self._get_fitfile_msg_dict(fitfile, "session"), extract_map)
        session_id = generate_training_record_id(session["record_date"])
        samples = []
        for record in fitfile.get_messages("record"):
            sample = {
                "session_id": session_id,
                "file_id": self.file_id,
                "source_type": RawFileTypeEnum.FIT.value,
                "record_date": session["record_date"],
                "sample_timestamp": None,
                "heart_rate_bpm": None,
                "avg_pace_seconds_per_100m": None,
                "distance_meters": None,
                "water_temperature_c": None
            }
            for record_data in record:
                field_name = record_data.name
                if field_name in metric_field_map:
                    map_column = metric_field_map[field_name]
                    sample[map_column.key] = self._call_formatter(record_data.value, map_column.formatter)
            samples.append(sample)

        return samples

    def _get_divice_info(self, fitfile: FitFile) -> DeviceInfo:
        """
        获取设备信息
        Args:
            fitfile (FitFile): fit 文件对象
        Returns:
            DeviceInfo: 设备信息
        """
        device = self._get_fitfile_msg_dict(fitfile, "file_id")
        return DeviceInfo(
            device_name=device.get("Name",""),
            device_serial_number=device.get("SerialNumber",""),
            device_manufacturer=device.get("manufacturer",""),
            device_product=str(device.get("product", "")),
            device_product_name=device.get("product_name","")
        )
    
    def _validate_anomaly_flags(self, raw_session: Dict[str, Any],
                               raw_length: List[Dict[str, Any]]) -> Optional[set[str]]:
        """
        获取异常标志，排除无划臂练习，练习标签已说明了
        处理异常包括：
        1. 误拆圈导致距离错误
        2. 距离错误但圈数对
        3. 池长单圏丢失而不完整
        4. 无划臂
        
        Args:
            raw_session (Dict[str, Any]): 原始会话数据
            raw_length (List[str, Any]): 原始长度数据

        Returns:
            Optional[set[str]]: 异常标志，有可能是多个   
        """
        anomaly_flags = set()
        pool_length = raw_session.get("pool_length")
        description = raw_session.get("description")
        if pool_length is None:
            return None
        if description and ("打腿" in description or "单臂分解" in description):
            return None
       
        pool_length = round(pool_length)
        distance = round(raw_session.get("total_distance"))
        num_active_lengths = round(raw_session.get("num_active_lengths"))
        active_length_distance = round(num_active_lengths * pool_length)
        raw_active_lengths = sum([1 for l in raw_length if l.get('length_type','').lower() == 'active'])

        if active_length_distance > distance:
            anomaly_flags.add(RawParseAnomalyFlags.SPLIT_MERGE.value)
        elif active_length_distance < distance:
            if pool_length == 25 and num_active_lengths == round(distance / 50):
                anomaly_flags.add(RawParseAnomalyFlags.POOL_LENGTH_WRONG.value)
            else:
                anomaly_flags.add(RawParseAnomalyFlags.ERROR_DISTANCE.value)

        if raw_active_lengths != num_active_lengths:
            anomaly_flags.add(RawParseAnomalyFlags.MISS_ACTIVE_LENGTH.value)

        return anomaly_flags or None
    
    def _validate_training_flag(self, raw_session: Dict[str, Any]) -> Optional[str]:
        """
        获取训练标志，处理步骤：
        1. 检测是否有划臂练习
        2. 有划臂练习，再简单区分是持续练习，还是间歇练习
        3. 再通过文件的描述内容，再尝试去细分持续和间歇练习
        
        Args:
            raw_session (Dict[str, Any]): 原始会话数据

        Returns:
            Optional[str]: 训练标志    
        """
        # 首先检测是否有划臂练习
        pool_length = raw_session.get("pool_length")
        if pool_length is None:
            return RawParseTrainingFlags.NO_STROKE.value
        
        # 有划臂练习，再去检测是否持续练习
        num_laps = raw_session.get("num_laps")
        description = raw_session.get("description", "")
        if num_laps is not None:
            if "打腿" in description:
                return RawParseTrainingFlags.NO_STROKE.value
            if "单臂分解" in description:
                return RawParseTrainingFlags.SINGLE_STROKE.value
            if "热身" in description:
                return RawParseTrainingFlags.WARM_UP.value
            if "放松" in description:
                return RawParseTrainingFlags.COOL_DOWN.value
            if num_laps <= 1:
                # 持续练习
                return RawParseTrainingFlags.CONTINUOUS.value
            else:
                return RawParseTrainingFlags.REPETITION.value
        
        return None


class JsonRawFileParser(RawFileParser):
    """原始 JSON 文件解析器"""
    REQUIRED_FILE_FIELDS = {'Header', 'Samples', 'Windows', 'Device'}

    def _init_zone_type_map(self):
        """初始化心率区间类型映射表"""
        self._zone_type_map = {
            "Zone1Duration": HeartZoneEnum.ACTIVE_RECOVERY.value,
            "Zone2Duration": HeartZoneEnum.AEROBIC_ENDURANCE.value,
            "Zone3Duration": HeartZoneEnum.AEROBIC_POWER.value,
            "Zone4Duration": HeartZoneEnum.ANAEROBIC_ENDURANCE.value,
            "Zone5Duration": HeartZoneEnum.EXTREME_ANAEROBIC.value
        }

    def _check_file(self, file_path: str):
        """检查文件格式"""
        ext = Path(file_path).suffix.lower()
        if ext != RawFileTypeEnum.JSON.value.lower():
            raise RawFileNotSupportedError("文件必须是 JSON 格式！文件格式：{ext}！")
    
    def parse(self) -> RawFileSwimData:
        with open(self.file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            if not self._is_swim_jsonfile(data):
                raise RawFileInvalidError("JSON 文件内容格式无效！非游泳文件！")
            device_log = data.get("DeviceLog")
            # 分段统计窗口数据
            windows_data = self._get_swim_segment_data(device_log)
            # 采样点数据
            samples = self._get_swim_sample_data(device_log)
            # 游泳概要数据（缺少技术指标数据，需要在Activity类型的统计窗口数据中获取技术指标数据）
            header = device_log.get("Header")
            swim_session = self._get_swim_session_data(header, windows_data, samples["events"])

            return RawFileSwimData(
                file_id=self.file_id,
                source_type=RawFileTypeEnum.JSON.value,
                swim_session=swim_session,
                swim_length_segments=windows_data['PoolLength'],
                swim_lap_segments=windows_data['Lap'],
                swim_heart_rate_zones=self._get_swim_heart_rate_zone_data(header),
                swim_samples=samples['metrics'],
                swim_events=samples['events'],
                device_info=self._get_divice_info(device_log.get("Device")),
                anomaly_flags=swim_session.get("anomaly_flags"),
                training_flag=swim_session.get("training_flag")
            )

    def get_file_metadata_from_content(self, content) -> RawFileMetadata:
        """
        根据内容获取元数据

        Args:
            content (bytes): 文件内容
        Returns:
            RawFileMetadata: 元数据
        Raises:
            RawFileInvalidError: FIT 文件格式无效
            FitParseError
        """
        metadata = super().get_file_metadata_from_content(content)
        
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            raise RawFileInvalidError("JSON 文件内容格式无效！")
        if not self._is_swim_jsonfile(data):
            raise RawFileInvalidError("JSON 文件内容格式无效！非游泳文件！")
        device_log = data.get("DeviceLog")
        header = device_log.get("Header")
        dt_str = header.get("DateTime")
        device = header.get("Device")
        
        metadata.swim_record_date = _extract_record_date(dt_str)
        device_info = self._get_divice_info(device)
        metadata.device_manufacturer = device_info.device_manufacturer
        metadata.device_product_name = device_info.device_product_name
        metadata.device_product = device_info.device_product
        metadata.device_name = device_info.device_name
        metadata.device_serial_number = device_info.device_serial_number

        return metadata
    
    def _is_swim_jsonfile(self, json_data: Dict[str, Any]) -> bool:
        """
        判断文件是否为游泳 JSON 文件

        Args:
            json_data (Dict[str, Any]): JSON 数据
        
        Returns:
            bool: 是否为游泳 JSON 文件
        """
        device_log = json_data.get("DeviceLog")
        if not device_log:
            return False
        fields = set(device_log.keys())
        same_fields = self.REQUIRED_FILE_FIELDS & fields
        is_swim_sport = has_start_time = False
        if same_fields == self.REQUIRED_FILE_FIELDS:
            session = device_log.get("Header", {})
            activity_type = session.get("ActivityType")
            is_swim_sport = (activity_type == 6)
            start_time = session.get("DateTime", "")
            has_start_time = (start_time != "")
                    
        return (is_swim_sport and has_start_time)

    def _get_swim_session_data(self, log_header: Dict[str, Any],
                               window_data: Dict[str, Any],
                               event_samples: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        获取游泳记录数据

        Args:
            log_header: 游泳宏观数据
            window_data: 各统计窗口数据（包含各技术指标数据），来自_get_swim_segment_data

        Returns:
            dict: 游泳记录基本详细数据
        """
        extract_map = {
            "record_date":  MappingColumn("DateTime", True, formatter=_extract_record_date),
            "duration_seconds":  MappingColumn("Duration", True, formatter=_format_seconds),
            "distance_meters":  MappingColumn("Distance", True),
            "pool_length":  MappingColumn("PoolLength", True, formatter=_format_pool_length),
            "pause_time":  MappingColumn("PauseDuration", formatter=_format_seconds),
            "calories_burned":  MappingColumn("Energy", formatter=_compute_calories_kcal),
            "recovery_time":  MappingColumn("RecoveryTime", formatter=_format_seconds),
            "trainging_load_peak":  MappingColumn("TraingingLoadPeak"),
            "tss":  MappingColumn("TSS"),
            "epoc":  MappingColumn("EPOC", formatter=round),
            "pte":  MappingColumn("PeakTrainingEffect"),
            "personal_feeling":  MappingColumn("Feeling", formatter=_extract_personal_feeling),
            "remark":  MappingColumn("Notes")
        }
        session = {"file_id": self.file_id, "source_type": RawFileTypeEnum.JSON.value}
        session.update(self._extract(log_header, extract_map))
        # 后使用活动统计窗口数据更新会话数据，确保技术指标数据的正确提取，虽然活动统计的用时有可能会小一位小数点，但影响不大。
        session.update(window_data['Activity'][0])
        session["session_id"] = generate_training_record_id(session["record_date"])
        session["swim_style"] = self._get_swim_style(log_header, window_data['PoolLength'])
        training_flag = self._validate_training_flag(log_header, window_data['Lap'])
        anomaly_flags = self._validate_anomaly_flags(log_header, window_data['Activity'][0])
        total_strokes = 0
        for e in event_samples:
            event_type = e.get('event_type')
            if event_type and event_type.lower() == 'stroke':
                total_strokes += 1
        
        continuous_flags = (RawParseTrainingFlags.CONTINUOUS.value,
                                RawParseTrainingFlags.COOL_DOWN.value,
                                RawParseTrainingFlags.WARM_UP.value)
        if training_flag in continuous_flags:
            session["stroke_count"] = total_strokes
            session["stroke_distance_cm"] = get_avg_stroke_distance_cm(session["distance_meters"], total_strokes)
            session["rest_time"] = _format_seconds(session["duration_seconds"] - session.get("moving_time"))
            if session["rest_time"] >= 10:
                anomaly_flags = (anomaly_flags or set()) | {RawParseAnomalyFlags.REST_TIME_ERROR.value}
        elif training_flag in (RawParseTrainingFlags.NO_STROKE.value, RawParseTrainingFlags.SINGLE_STROKE.value):
            session["stroke_count"] = 0
            session["stroke_distance_cm"] = 0
            session["rest_time"] = 0
        else:
            session["stroke_count"] = total_strokes
            session["stroke_distance_cm"] = get_avg_stroke_distance_cm(session["distance_meters"], total_strokes)
            session["rest_time"] = _format_seconds(session["duration_seconds"] - session.get("moving_time"))

        session["training_flag"] = training_flag
        session["anomaly_flags"] = anomaly_flags

        return session
    
    def _validate_training_flag(self, log_header: Dict[str, Any], lap_window: List[Dict[str, Any]]) -> Optional[str]:
        """
        获取训练标志. JSON 文件数据暂时可正确判断训练类型：无划臂练习、间歇练习和持续练习
        
        Args:
            log_header: 游泳宏观数据
            lap_window: Lap 统计窗口数据
        
        Returns:
            str: 训练标志
        """
        pool_lengths = log_header.get("PoolLengths", 0)
        if not pool_lengths:
            return RawParseTrainingFlags.NO_STROKE.value
        
        # 有划臂练习，再去检测是否持续练习
        description = log_header.get("Notes", "")
        if description:
            if "打腿" in description:
                return RawParseTrainingFlags.NO_STROKE.value
            if "单臂分解" in description:
                return RawParseTrainingFlags.SINGLE_STROKE.value
            if "热身" in description:
                return RawParseTrainingFlags.WARM_UP.value
            if "放松" in description:
                return RawParseTrainingFlags.COOL_DOWN.value
        if lap_window:
            # 间歇练习
            return RawParseTrainingFlags.REPETITION.value    
        
        return RawParseTrainingFlags.CONTINUOUS.value
        
    def _validate_anomaly_flags(self, log_header: Dict[str, Any], window_activity: Dict[str, Any]) -> Optional[set[str]]:
        """
        获取异常标志，排除无划臂练习，练习标签已说明了
        处理异常包括：
        1. 距离错误但圈数对
        2. 泳姿识别有误

        Args:
            log_header: 游泳宏观数据
            window_activity: 池长统计窗口数据

        Returns:
            Optional[set[str]]: 异常标志，有可能是多个 
        """
        pool_lengths = log_header.get("PoolLengths", 0)
        anomaly_flags = set()
        if not pool_lengths:
            return None
        
        pool_length = round(log_header.get("PoolLength"))
        distance = round(log_header.get("Distance"))
        active_length_distance = round(pool_lengths * pool_length)
        if active_length_distance > distance:
            anomaly_flags.add(RawParseAnomalyFlags.ERROR_DISTANCE.value)
        if window_activity and window_activity.get('swim_style') == self.ANORMAL_SWIM_STYLE:
            # 泳姿识别有误
            anomaly_flags.add(RawParseAnomalyFlags.STROKE_MISMATCH.value)

        return anomaly_flags or None
    
    def _get_swim_style(self, 
                        log_header: Dict[str, Any], 
                        window_length: List[Dict[str, Any]]) -> str:
        """
        获取游泳记录泳姿
        
        Args:
            log_header (Dict[str, Any]): 游泳记录基本数据
            window_length (List[Dict[str, Any]]): 池长统计窗口数据
        
        Returns:
            str: 泳姿信息
        """
        description = log_header.get("Notes")       
        style_map = {"混合泳", "反蛙泳"} | set(self.SWIM_STYLE_MAP.values())
        for style in style_map:
            if style in description:
                return style
        if '混合' in description or '组合' in description:
            return "混合泳"
    
        length_swim_styles = {l.get('swim_style') for l in window_length if l.get('swim_style') != self.ANORMAL_SWIM_STYLE}
        _len_ = len(length_swim_styles)
        if _len_ > 1:
            return "混合泳"
        elif _len_ == 1:
            return length_swim_styles.pop()
        else:
            return self.ANORMAL_SWIM_STYLE

    def _get_swim_segment_data(self, device_log: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
        """
        获取分段数据
        
        Args:
            device_log: 设置日志数据
        Returns:
            dict: 各统计窗口的分段数据
        """
        record_date = _extract_record_date(device_log.get("Header").get("DateTime"))
        session_id = generate_training_record_id(record_date)
        log_windows = device_log.get("Windows")
        # 需要提取的统计窗口类型
        window_types = {"PoolLength", "Lap", "Activity"}
        # 提取字段映射表
        segment_map = {
            "swim_style":  MappingColumn("SwimStyle", True, formatter=_convert_swim_style),
            "distance_meters":  MappingColumn("Distance", True),
            "duration_seconds":  MappingColumn("Duration", True, formatter=_format_seconds),
            "avg_pace_seconds_per_100m":  MappingColumn("Speed.0.Avg", False, 0, _convert_avg_pace),
            "avg_swolf":  MappingColumn("Swolf.0.Avg", False, 0, _convert_swolf),
            "avg_heart_rate":  MappingColumn("HR.0.Avg", formatter=_convert_hr),
            "max_heart_rate":  MappingColumn("HR.0.Max", formatter=_convert_hr),
            "min_heart_rate":  MappingColumn("HR.0.Min", formatter=_convert_hr),
            "stroke_rate":  MappingColumn("StrokeRate.0.Avg", False, 0, _convert_stroke_rate),
            "stroke_count":  MappingColumn("Strokes.0.Avg", False, 0, _convert_stroke_count),
            "water_temperature_c":  MappingColumn("Temperature.0.Avg", formatter=_convert_temperature),
            "calories_burned":  MappingColumn("Energy", formatter=_compute_calories_kcal),
        }

        windows = {}
        segment_numbers = {}
        for t in window_types:
            windows[t] = []
            segment_numbers[t] = 1
        total_moving_time = 0
        total_stroke_count = 0
        for log in log_windows:
            window = log.get("Window", None)
            if not window:
                continue
            window_type = window.get("Type", "unknown")
            # 只提取指定类型的数据
            if window_type not in window_types:
                continue

            segment = self._extract(window, segment_map)
            segment["session_id"] = session_id
            segment["file_id"] = self.file_id
            segment["source_type"] = RawFileTypeEnum.JSON.value
            segment["record_date"] = record_date
            if window_type != "Activity":
                end_time = _convert_time_iso8601(log.get("TimeISO8601"))
                segment["start_time"] = _remove_microseconds(end_time - timedelta(seconds=segment["duration_seconds"]))
                segment["end_time"] = _remove_microseconds(end_time)
                segment["segment_number"] = segment_numbers[window_type]
                segment["segment_type"] = _convert_segment_type(window_type)
                segment_numbers[window_type] += 1
            if window_type == "PoolLength":
                total_moving_time += segment["duration_seconds"]
                total_stroke_count += segment["stroke_count"]
            windows[window_type].append(segment)
        total_moving_time = _format_seconds(total_moving_time)
        stroke_distance_cm = get_avg_stroke_distance_cm(windows["Activity"][0]["distance_meters"],
                                                         total_stroke_count)
        windows["Activity"][0]["moving_time"] = total_moving_time
        windows["Activity"][0]["stroke_count"] = total_stroke_count
        windows["Activity"][0]["stroke_distance_cm"] = stroke_distance_cm or 0

        return windows

    def _get_swim_heart_rate_zone_data(self, log_header: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        获取心率区间数据

        Args:
            log_header: 游泳宏观数据

        Returns:
            list: 心率区间数据
        """
        extract_map = {
            "record_date":  MappingColumn("DateTime", True, formatter=_extract_record_date),
            "duration_seconds":  MappingColumn("Duration", True, _format_seconds),
            "hr_zones":  MappingColumn("HrZones", True)
        }
        zone_data = self._extract(log_header, extract_map)
        session_id = generate_training_record_id(zone_data["record_date"])
        hr_zones = zone_data['hr_zones']
        total_duration = zone_data['duration_seconds']
        zones = []
        number = 1
        for key, zone in self._zone_type_map.items():
            seconds = hr_zones.get(key, 0)
            percentage = (seconds / total_duration * 100) if total_duration > 0 else 0

            zones.append({
                "session_id": session_id,
                "file_id": self.file_id,
                "source_type": RawFileTypeEnum.JSON.value,
                "record_date": zone_data['record_date'],
                "zone_name": zone,
                "zone_seconds": _format_seconds(seconds),
                "zone_percentage": round(percentage),
                "zone_number": number,
            })
            number += 1

        return zones

    def _get_swim_sample_data(self, device_log: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
        """
        获取采样数据：
        - 指标数据
        - 事件数据

        Args:
            log_samples: 采样数据
        
        Returns:
            dict: 采样数据
        """
        record_date = _extract_record_date(device_log.get("Header").get("DateTime"))
        session_id = generate_training_record_id(record_date)
        log_samples = device_log.get("Samples")
        time_series = {"metrics": [], "events": []}
        metrics = defaultdict(dict)
        metric_field_map = {
            "heart_rate_bpm":  MappingColumn("HR", formatter=_convert_hr),
            "distance_meters":  MappingColumn("Distance", formatter=lambda x: round(x) if x else None),
            "avg_pace_seconds_per_100m":  MappingColumn("Speed", formatter=_convert_avg_pace),
            "water_temperature_c":  MappingColumn("Temperature", formatter=_convert_temperature)
        }
        allow_events = {"Swimming", "Lap", "Pause"} 
        events = []

        for sample in log_samples:
            # 只提取包含有效数据的采样点
            time_str = sample.get("TimeISO8601", "")
            if not time_str:
                continue

            # 提取指标数据
            ts = _remove_microseconds(_convert_time_iso8601(time_str))
            point = {}
            has_data = False
            for field, map_column in metric_field_map.items():
                if map_column.key in sample:
                    point[field] = self._call_formatter(sample[map_column.key], map_column.formatter)
                    has_data = True
                else:
                    point[field] = map_column.default
            if has_data:
                metrics[ts]["session_id"] = session_id
                metrics[ts]["file_id"] = self.file_id
                metrics[ts]["source_type"] = RawFileTypeEnum.JSON.value
                metrics[ts]["record_date"] = record_date
                metrics[ts]["sample_timestamp"] = ts
                for key, value in point.items():
                    if value is not None:
                        metrics[ts][key] = value
                    elif key not in metrics[ts]:
                        metrics[ts][key] = value
            
            # 提取事件数据
            if "Events" in sample:
                for event in allow_events:
                    if event in sample["Events"][0]:
                        event_field_map = {
                            "event_timestamp":  MappingColumn("TimeISO8601", formatter=_convert_time_iso8601),
                            "event_type":  MappingColumn(f"Events.0.{event}.Type"),
                            "prev_pool_length_duration_seconds":  MappingColumn("Events.0.Swimming.PrevPoolLengthDuration", formatter=_format_seconds),
                            "prev_pool_length_style": MappingColumn("Events.0.Swimming.PrevPoolLengthStyle"),
                            "total_lengths": MappingColumn("Events.0.Swimming.TotalLengths"),
                            "distance_meters":  MappingColumn("Distance", formatter=lambda x: round(x) if x else None),
                        }
                        event_data = self._extract(sample, event_field_map)
                        event_data["session_id"] = session_id
                        event_data["file_id"] = self.file_id
                        event_data["source_type"] = RawFileTypeEnum.JSON.value
                        event_data["record_date"] = record_date
                        event_data["event_name"] = event
                        events.append(event_data)
        time_series["metrics"] = list(metrics.values())
        time_series["events"] = sorted(events, key=lambda x: x["event_timestamp"])

        return time_series

    def _get_divice_info(self, log_device: Dict[str, Any]) -> DeviceInfo:
        """
        获取设备信息

        Args:
            log_device: 设备信息
        Returns:
            DeviceInfo: 设备信息
        """
        return DeviceInfo(
            device_name=log_device.get("Name",""),
            device_serial_number=log_device.get("SerialNumber",""),
            device_manufacturer=log_device.get("Manufacturer",""),
            device_product=log_device.get("Product",""),
            device_product_name=log_device.get("ProductName","")
        )


# -----
# Utils Helper
# -----
def get_raw_file_parser(file_path: str, file_id: int=0) -> RawFileParser:
    """获取解析器"""
    _parser_map = {
        f".{str(RawFileTypeEnum.FIT).lower()}": FitRawFileParser,
        f".{str(RawFileTypeEnum.JSON).lower()}": JsonRawFileParser,
    }
    ext = Path(file_path).suffix.lower()
    paser = _parser_map.get(ext)
    if not paser:
        ALLOWED_EXTENSIONS = set(_parser_map.keys())
        raise RawFileNotSupportedError(f"不支持的文件格式：{ext}！仅支持 {', '.join(ALLOWED_EXTENSIONS)}。")
    return paser(file_path, False, file_id=file_id)


def check_raw_file(file_path: str) -> bool:
    """检查文件格式是否受支持"""
    ext = Path(file_path).suffix.lower()
    allowed_exts = {f".{e.value.lower()}" for e in RawFileTypeEnum}    
    return ext in allowed_exts


def compute_file_hash(content: bytes) -> str:
    """计算文件 SHA256 哈希"""
    return hashlib.sha256(content).hexdigest()


def _convert_time_iso8601(iso8601_time: str) -> datetime:
    """
    将 ISO8601 时间转换为 datetime

    Args:
        iso8601_time (str): ISO8601 时间
    Returns:
        datetime: datetime 对象(去除时区信息)
    """
    time = datetime.fromisoformat(iso8601_time)
    return time.replace(tzinfo=None)


def _utc_to_local_time(utc_time: str | datetime) -> datetime:
    """
    将 UTC 时间转换为本地时间
    """
    if isinstance(utc_time, str):
        # 转换为 datetime
        utc_time = pd.to_datetime(utc_time)
    # 先赋予 UTC 时区信息
    utc_aware = utc_time.replace(tzinfo=timezone.utc)

    # 转换为本地时间（中国时区 Asia/Shanghai）
    return utc_aware.astimezone(ZoneInfo("Asia/Shanghai")).replace(tzinfo=None)


def _remove_microseconds(time: datetime) -> datetime:
    """
    去除 datetime 的毫秒数
    """
    return time.replace(microsecond=0)


def _extract_record_date(record_date: str | datetime) -> datetime:
    """
    获取游泳记录日期（精确到分钟）

    Args:
        record_date (str | datetime): 游泳记录日期
    Returns:
        datetime: 游泳记录日期（精确到分钟）
    """
    if isinstance(record_date, str):
        # 转换为 datetime
        record_date = pd.to_datetime(record_date)
 
    return record_date.replace(tzinfo=None, second=0, microsecond=0)


def _compute_calories_kcal(energy: float) -> int:
    """
    计算卡路里

    Args:
        energy (float): 能量
    Returns:
        int: 卡路里
    """
    # 转换为千卡（1千卡 ≈ 4184焦耳）
    return round(energy / 4184)


def _format_seconds(seconds: float) -> float:
    """
    格式化秒数（小数保留2位小数）

    Args:
        seconds : 原始秒数
    Returns:
        float: 秒数（小数保留2位小数）
    """
    if seconds is None:
        return None
    return round(seconds, 2)


def _format_pool_length(pool_length: Optional[int]) -> str:
    """
    格式化泳池长度

    Args:
        pool_length: 原始泳池长度
    Returns:
        str: 泳池长度
    """
    length_map = {  
        25: PoolLengthEnum.POOL_25M.value,
        50: PoolLengthEnum.POOL_50M.value,
    }
    length = round(pool_length)
    if length not in length_map:
        raise ValueError(f"Invalid pool length: {pool_length}")
    return length_map[length]


def _extract_personal_feeling(feeling: Optional[int]) -> str:
    """
    获取个人感觉
    
    Args:
        feeling: 原始 feeling的编号
    Returns:
        str: 个人感觉
    """
    feeling_map = {
        1: "差",
        2: "一般",
        3: "良好",
        4: "非常好",
        5: "极好",
    }
    return feeling_map.get(feeling, None)


def _convert_hr(hr: int) -> int:
    """
    转换心率为BPM
    """
    if hr is None:
        return None
    return round(hr * 60)  # Hz → bpm


def _convert_avg_pace(avg_speed: float) -> float:
    """
    转换平均速度为配速
    """
    if avg_speed is None:
        return None
    if avg_speed <= 0:
        return 0
    return round((1 / avg_speed) * 100,2)


def _convert_swolf(swolf: float) -> int:
    """
    转换SWOLF
    """
    if swolf is None:
        return 0
    return round(swolf)
    

def _convert_stroke_rate(stroke_rate: float) -> int:
    """
    转换泳姿频率
    """
    if stroke_rate is None:
        return 0
    return round(stroke_rate * 60)


def _convert_stroke_count(stroke_count: int) -> int:
    """
    转换泳姿数量
    """
    if stroke_count is None:
        return 0
    return round(stroke_count)


def _convert_temperature(temp: float) -> int:
    """
    转换水温(开尔文 → 摄氏度)
    """
    if temp is None:
        return None
    return round(temp - 273.15)

def _convert_swim_style(swim_style: str) -> str:
    """
    转换泳姿，英文描述 → 中文描述
    """
    if swim_style is None:
        return RawFileParser.ANORMAL_SWIM_STYLE
    style_map = RawFileParser.SWIM_STYLE_MAP
    swim_style = swim_style.lower()
    return style_map.get(swim_style, RawFileParser.ANORMAL_SWIM_STYLE)


def _convert_segment_type(segment_type: str) -> str:
    """
    转换泳段类型，英文描述 → 中文描述
    """
    segment_map = {
        "idle": SegmentTypeEnum.IDLE.value,
        "active": SegmentTypeEnum.BASIC.value,
        "manual": SegmentTypeEnum.MANUAL.value,
        "poollength": SegmentTypeEnum.BASIC.value,
        "lap": SegmentTypeEnum.MANUAL.value,
    }
    return segment_map.get(segment_type.lower(), None)