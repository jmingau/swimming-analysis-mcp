"""
src/swim_mcp/services/raw_parser.py

原始数据文件解析器：
- FIT 文件解析
- JSON 文件解析
"""
from pathlib import Path
from fitparse import FitFile
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Any, Dict, List, Optional, Callable, Tuple, Generator
from ..db.enums import RawFileTypeEnum, PoolLengthEnum, HeartZoneEnum
from ..utils.elt import to_datetime
from ..utils.metric_calculate import (
    get_avg_stroke_distance_cm,
    get_avg_stroke_rate
)
from dataclasses import dataclass, asdict
import json, hashlib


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
class RawFileSwimSession(RawFileSchema):
    record_date: datetime   # 运动开始时间（精确到分钟）
    swim_style: str     # 泳姿（手表识别）
    duration_seconds: float
    distance_meters: int
    avg_pace_seconds_per_100m: float
    stroke_rate: int
    stroke_distance_cm: int
    stroke_count: int
    calories_burned: int
    avg_heart_rate: int
    max_heart_rate: int
    min_heart_rate: int     #最小心率,单位BPM
    pool_length: str    #泳池长度,可选：25m,50m
    avg_swolf: int  #SWOLF值
    moving_time: float    #运动时间,秒
    rest_time: float # 休息时间,秒
    pause_time: float  # 暂停时间秒
    tss: int #TSS,训练压力分数
    epoc: int #EPOC,运动后过量氧耗
    pte: float #PTE,泳池训练效果/表现"
    recovery_time: float # 恢复时间秒
    water_temperature_c: int #水温,单位摄氏度
    personal_feeling: str #= Column(String(200), comment="个人感觉")
    remark: str #= Column(String(2000), comment="其他信息")


@dataclass
class RawFileSwimSegment(RawFileSchema):
    pass


@dataclass
class RawFileSwimHeartRateZone(RawFileSchema):
    pass


@dataclass
class RawFileSwimSample(RawFileSchema):
    pass


@dataclass
class RawFileSwimData(RawFileSchema):
    source_type: str
    swim_session: dict
    swim_segments: List[dict]
    swim_heart_rate_zones: List[dict]
    swim_samples: List[dict]
    device_info: DeviceInfo


class RawFileNotSupportedError(ValueError):
    """文件格式不支持"""

class RawFileInvalidError(ValueError):
    """文件格式无效"""


class RawFileParser:
    """原始数据文件解析器"""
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
            KeyError: 缺少字段
            IndexError: 索引错误
        """
        source = data_source.copy()
        # 解析源数据的键（格式key.sub_key[.sub_key])
        keys = mapping_column.key.split(".")
        for k in keys:
            if isinstance(source, dict):
                if k not in source:
                    if mapping_column.required:
                        raise KeyError(f"提取数据错误！缺少字段 '{k}'。")
                    return mapping_column.default
            elif isinstance(source, list):
                k = int(k)
            else:
                continue
            source = source[k]
  
        return self._call_formatter(source, mapping_column.formatter)
    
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
    def _check_file(self, file_path: str):
        """检查文件格式"""
        ext = Path(file_path).suffix.lower()
        if ext != RawFileTypeEnum.FIT.value.lower():
            raise RawFileNotSupportedError("文件必须是 FIT 格式！文件格式：{ext}！")
    
    def parse(self) -> RawFileSwimData:
        fitfile = FitFile(self.file_path)
        # 设备信息
        device = {f.name: f.value for m in fitfile.get_messages("file_id") for f in m.fields}
        if not device:
            raise RawFileInvalidError("FIT 文件格式无效！")
        # 游泳宏观数据
        session = {f.name: f.value for m in fitfile.get_messages("session") for f in m.fields}
        if not session:
            raise RawFileInvalidError("FIT 文件格式无效！")
        # 采样点数据
        records = fitfile.get_messages("record")
        # 分段数据
        lengths = [{f.name: f.value for f in m.fields} for m in fitfile.get_messages("length")]
        # 计圈数据
        laps = [{f.name: f.value for f in m.fields} for m in fitfile.get_messages("lap")]

        return RawFileSwimData(
            source_type=RawFileTypeEnum.FIT.value,
            swim_session=self._get_swim_session_data(session, lengths),
            swim_heart_rate_zones=self._get_swim_heart_rate_zone_data(session),
            swim_segments=self._get_swim_segment_data(lengths, laps),
            swim_samples=self._get_swim_sample_data(records),
            device_info=self._get_divice_info(device),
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
        device = {f.name: f.value for m in fitfile.get_messages("file_id") for f in m.fields}
        if not device:
            raise RawFileInvalidError("FIT 文件格式无效！")
        session = {f.name: f.value for m in fitfile.get_messages("session") for f in m.fields}
        if not session:
            raise RawFileInvalidError("FIT 文件格式无效！")
        start_time = session.get("start_time", None)
        if not start_time:
            raise RawFileInvalidError("FIT 文件格式无效！")

        metadata.swim_record_date = _extract_record_date(_utc_to_local_time(start_time))
        metadata.device_manufacturer = device.get("manufacturer", "")
        metadata.device_product_name = device.get("product_name", "")
        metadata.device_product = str(device.get("product", ""))

        return metadata

    def _get_swim_session_data(self, session: Dict[str, Any], lengths: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        获取游泳记录基本数据

        Args:
            session (Dict[str, Any]): 文件记录的一次游泳会话记录信息
            lengths (List[Dict[str, Any]]): 文件记录的各单圈信息（包含泳姿，划水数）

        Returns:
            Dict[str, Any]: 游泳记录基本数据
        """
        extract_map = {
            # 基本信息
            "record_date":  MappingColumn("start_time", True, 
                                          formatter=lambda x: _extract_record_date(_utc_to_local_time(x))),
            "distance_meters":  MappingColumn("total_distance", True, 0, round),
            "duration_seconds":  MappingColumn("total_timer_time", True, 0, _format_seconds),
            "pool_length":  MappingColumn("pool_length", True, formatter=_format_pool_length),
            "moving_time":  MappingColumn("total_elapsed_time", False, 0, _format_seconds),
            # 配速与划水
            "avg_pace_seconds_per_100m":  MappingColumn("avg_speed", False, 0, _convert_avg_pace),
            "max_pace_seconds_per_100m":  MappingColumn("max_speed", False, 0, _convert_avg_pace),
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
        session_data = self._extract(session, extract_map)
        session_data["file_id"] = self.file_id
        session_data["source_type"] = RawFileTypeEnum.FIT.value
        session_data["rest_time"] = session_data["duration_seconds"] - session_data["moving_time"]
        total_stroke_count = 0
        swim_style = set()
        for lap in lengths:
            swim_stroke = lap.get("swim_stroke", None)
            if swim_stroke is None:
                continue
            total_stroke_count += lap.get("stroke_count", 0)
            swim_style.add(swim_stroke)
        session_data["stroke_count"] = total_stroke_count
        session_data["stroke_rate"] = get_avg_stroke_rate(total_stroke_count, session_data["moving_time"])
        session_data["stroke_distance_cm"] = get_avg_stroke_distance_cm(session_data["distance_meters"], total_stroke_count)
        if len(swim_style) > 1:
            session_data["swim_style"] = "medley"
        else:
            session_data["swim_style"] = list(swim_style)[0]

        return session_data

    def _get_swim_segment_data(self, lengths: List[Dict[str, Any]], 
                               laps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        extract_map = {
            # 基本信息
            "start_time": MappingColumn("start_time",
                                          formatter=lambda x: _extract_record_date(_utc_to_local_time(x))),
            "end_time": MappingColumn("timestamp", 
                                       formatter=lambda x: _extract_record_date(_utc_to_local_time(x))),
            "event": MappingColumn("event"),
            "event_type": MappingColumn("event_type"),
            "length_type": MappingColumn("length_type"),
            "lap_trigger": MappingColumn("lap_trigger"),
            "swim_style": MappingColumn("swim_stroke"),
            "distance_meters":  MappingColumn("total_distance", formatter=round),
            "duration_seconds":  MappingColumn("total_timer_time", True, 0, _format_seconds),
            "total_elapsed_time":  MappingColumn("total_elapsed_time", True, 0, _format_seconds),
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
        segment_data = []
        for segment in (lengths, laps):
            for number, data_source in enumerate(segment, start=1):
                data = self._extract(data_source, extract_map)
                data["file_id"] = self.file_id
                data["segment_number"] = number
                segment_data.append(data)

        return segment_data

    def _get_swim_heart_rate_zone_data(self, session: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        获取心率区间数据
        
        Args:
            session (Dict[str, Any]): 文件记录的一次游泳会话记录信息
        
        Returns:
            List[Dict[str, Any]]: 心率区间数据
        """
        hr_zones = session.get("time_in_hr_zone", None)
        if hr_zones is None:
            raise RawFileInvalidError("JSON 文件缺失心率区间数据！")
        total_duration = session.get("total_timer_time", 0)
        zones = []
        hr_zones = list(hr_zones)
        for number, zone in enumerate(self._zone_type_map):
            seconds = hr_zones[number]
            percentage = (seconds / total_duration * 100) if total_duration > 0 else 0

            zones.append({
                "file_id": self.file_id,
                "zone_number": number+1,
                "zone_name": zone,
                "zone_percentage": round(percentage),
                "zone_seconds": _format_seconds(seconds)
            })

        return zones

    def _get_swim_sample_data(self, records: Generator) -> List[Dict[str, Any]]:
        """
        获取采样数据
        Args:
            records (Generator): 采样点数据生成器
            
        Returns:
            List[Dict[str, Any]]: 采样数据列表
        """
        metric_field_map = {
            "timestamp": MappingColumn("sample_timestamp", formatter=lambda x: _extract_record_date(_utc_to_local_time(x))),
            "heart_rate":  MappingColumn("heart_rate_bpm"),
            "speed":  MappingColumn("avg_pace_seconds_per_100m", formatter=_convert_avg_pace),
            "temperature":  MappingColumn("weather_temperature_c")
        }
        samples = []
        sample_number = 1
        for record in records:
            sample = {
                "file_id": self.file_id,
                "sample_timestamp": None,
                "heart_rate_bpm": None,
                "avg_pace_seconds_per_100m": None,
                "weather_temperature_c": None
            }
            for record_data in record:
                field_name = record_data.name
                if field_name in metric_field_map:
                    map_column = metric_field_map[field_name]
                    sample[map_column.key] = self._call_formatter(record_data.value, map_column.formatter)
            if sample["sample_timestamp"] is not None and sample["heart_rate_bpm"] is not None:
                sample["sample_number"] = sample_number
                sample_number += 1
                samples.append(sample)

        return samples

    def _get_divice_info(self, device: Dict[str, Any]) -> DeviceInfo:
        """
        获取设备信息
        Args:
            device (Dict[str, Any]): 设备信息
        Returns:
            DeviceInfo: 设备信息
        """
        return DeviceInfo(
            device_name=device.get("Name",""),
            device_serial_number=device.get("SerialNumber",""),
            device_manufacturer=device.get("manufacturer",""),
            device_product=str(device.get("product", "")),
            device_product_name=device.get("product_name","")
        )


class JsonRawFileParser(RawFileParser):
    """原始 JSON 文件解析器"""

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
            device_log = data.get("DeviceLog", None)
            if not device_log:
                raise RawFileInvalidError("JSON 文件格式无效！")
            # 游泳概要数据（缺少技术指标数据，需要在Activity类型的统计窗口数据中获取技术指标数据）
            header = device_log.get("Header", None)
            if not header:
                raise RawFileInvalidError("JSON 文件格式无效！")
            # 分段统计窗口数据
            windows = device_log.get("Windows", [])
            windows_data = self._get_swim_segment_data(windows)
            # 采样点数据
            samples = device_log.get("Samples", [])
            # 设备信息
            device = device_log.get("Device", {})

            return RawFileSwimData(
                source_type=RawFileTypeEnum.JSON.value,
                swim_session=self._get_swim_session_data(header, windows_data["Activity"][0]),
                swim_segments=windows_data,
                swim_heart_rate_zones=self._get_swim_heart_rate_zone_data(header),
                swim_samples=self._get_swim_sample_data(samples),
                device_info=self._get_divice_info(device)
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
            raise RawFileInvalidError("JSON 文件格式无效！")
        device_log = data.get("DeviceLog", None)
        if not device_log:
            raise RawFileInvalidError("JSON 文件格式无效！")
        header = device_log.get("Header", {})
        if not header:
            raise RawFileInvalidError("JSON 文件格式无效！")
        dt_str = header.get("DateTime", "")
        if not dt_str:
            raise RawFileInvalidError("JSON 文件格式无效！")
        device = header.get("Device", {})
        if not device:
            raise RawFileInvalidError("JSON 文件格式无效！")
        
        metadata.swim_record_date = _extract_record_date(dt_str)
        metadata.device_name = device.get("Name", "")
        metadata.device_serial_number = device.get("SerialNumber", "")

        return metadata

    def _get_swim_session_data(self, log_header: Dict[str, Any], activity_window: Dict[str, Any]) -> Dict[str, Any]:
        """
        获取游泳记录数据

        Args:
            log_header: 游泳宏观数据
            activity_window: Acitvity 统计窗口数据（包含各技术指标数据）

        Returns:
            dict: 游泳记录基本详细数据
        """
        extract_map = {
            "record_date":  MappingColumn("DateTime", True, formatter=_extract_record_date),
            "duration_seconds":  MappingColumn("Duration", True, 0, formatter=_format_seconds),
            "distance_meters":  MappingColumn("Distance", True, 0),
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
        session.update(activity_window)
        session["rest_time"] = _format_seconds(session["duration_seconds"] - session.get("moving_time", 0))

        return session

    def _get_swim_segment_data(self, log_windows: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        """
        获取分段数据
        
        Args:
            log_windows: 统计窗口数据
        Returns:
            dict: 各统计窗口的分段数据
        """
        # 需要提取的统计窗口类型
        window_types = {"PoolLength", "Lap", "AutoLap", "Interval", "Activity"}
        # 提取字段映射表
        segment_map = {
            "swim_style":  MappingColumn("SwimStyle", True, "unknown"),
            "distance_meters":  MappingColumn("Distance", True, 0),
            "duration_seconds":  MappingColumn("Duration", True, 0, _format_seconds),
            "avg_pace_seconds_per_100m":  MappingColumn("Speed.0.Avg", False, 0, _convert_avg_pace),
            "max_pace_seconds_per_100m":  MappingColumn("Speed.0.Max", False, 0, _convert_avg_pace),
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
        styles = set()
        for log in log_windows:
            window = log.get("Window", None)
            if not window:
                continue
            window_type = window.get("Type", "unknown")
            # 只提取指定类型的数据
            if window_type not in window_types:
                continue

            segment = self._extract(window, segment_map)
            segment["file_id"] = self.file_id
            if window_type != "Activity":
                segment["segment_number"] = segment_numbers[window_type]
                segment["segment_type"] = window_type
                segment_numbers[window_type] += 1
            if window_type == "PoolLength":
                segment["stroke_distance_cm"] = get_avg_stroke_distance_cm(segment['distance_meters'], segment['stroke_count'])
                total_moving_time += segment["duration_seconds"]
                total_stroke_count += segment["stroke_count"]
                styles.add(segment["swim_style"])
            windows[window_type].append(segment)
        total_moving_time = _format_seconds(total_moving_time)
        windows["Activity"][0]["moving_time"] = total_moving_time
        windows["Activity"][0]["stroke_count"] = total_stroke_count
        windows["Activity"][0]["stroke_distance_cm"] = get_avg_stroke_distance_cm(
            windows["Activity"][0]["distance_meters"], total_stroke_count
        )
        if len(styles) > 1:
            windows["Activity"][0]["swim_style"] = "medley"

        return windows

    def _get_swim_heart_rate_zone_data(self, log_header: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        获取心率区间数据

        Args:
            log_header: 游泳宏观数据

        Returns:
            list: 心率区间数据
        """
        hr_zones = log_header.get("HrZones", {})
        if not hr_zones:
            raise RawFileInvalidError("JSON 文件缺失心率区间数据！")
        total_duration = log_header.get("Duration", 0)
        zones = []
        number = 1
        for key, zone in self._zone_type_map.items():
            seconds = hr_zones.get(key, 0)
            percentage = (seconds / total_duration * 100) if total_duration > 0 else 0

            zones.append({
                "file_id": self.file_id,
                "zone_name": zone,
                "zone_seconds": _format_seconds(seconds),
                "zone_percentage": round(percentage),
                "zone_number": number,
            })
            number += 1

        return zones

    def _get_swim_sample_data(self, log_samples: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        """
        获取采样数据：
        - 指标数据
        - 事件数据

        Args:
            log_samples: 采样数据
        """
        time_series = {"metrics": [], "events": []}
        metric_field_map = {
            "heart_rate_bpm":  MappingColumn("HR", formatter=_convert_hr),
            "avg_pace_seconds_per_100m":  MappingColumn("Speed", formatter=_convert_avg_pace),
            "weather_temperature_c":  MappingColumn("Temperature", formatter=_convert_temperature)
        }
        sample_number = {"metrics": 1, "events": 1}
        for sample in log_samples:
            # 只提取包含有效数据的采样点
            time_str = sample.get("TimeISO8601", "")
            if not time_str:
                continue

            # 提取指标数据
            point = {"file_id": self.file_id, "sample_timestamp": _convert_time_iso8601(time_str)}
            has_data = False
            for field, map_column in metric_field_map.items():
                if map_column.key in sample:
                    point[field] = self._call_formatter(sample[map_column.key], map_column.formatter)
                    has_data = True
                else:
                    point[field] = map_column.default
            if has_data:
                point["sample_number"] = sample_number["metrics"]
                time_series["metrics"].append(point)
                sample_number["metrics"] += 1
            
            # 提取事件数据
            if "Events" in sample:
                time_series["events"].append({
                    "file_id": self.file_id,
                    "sample_number": sample_number["events"],
                    "sample_content": sample
                })
                sample_number["events"] += 1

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
        utc_time = to_datetime(utc_time)
    # 先赋予 UTC 时区信息
    utc_aware = utc_time.replace(tzinfo=timezone.utc)

    # 转换为本地时间（中国时区 Asia/Shanghai）
    return utc_aware.astimezone(ZoneInfo("Asia/Shanghai"))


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
        record_date = to_datetime(record_date)
 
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
    return feeling_map.get(feeling, "unknown")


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
