"""
src/swim_mcp/services/file_parse_service.py

文件解析服务（File Parse Service）

1. 读取 raw_file_layer 中的 JSON和FIT 文件，或者单 FIT/JOSN 文件
2. 解析 → 提取汇总指标，分段数据，心率区间数据，采样点数据
3. 合并处理，再写入 raw_data解析表待确认
   - 如同时存在FIT和JSON解析数据，汇总信息和心率数据优先采用FIT，而分段数据则优先采用JSON，采样数据优化FIT
   - 如只是单个JSON数据则不用考虑优化级别，但是如果是单个文件先后出现呢，那就要识别那个数据有缺失，用另外的去补充
   - 在FIT的分段数据中包含一些非游进移动时间（则是休息时间），这个信息都是有价值，建议考虑保存留用
   - 在JSON的采样时序数据中，包含一些事件数据，它可以还原到整个手表从开始到结束的记录过程，建议考虑保存留用
4. 纠正/补充 → 确认并更新解析表，再交由ELT去做数据同步到事实/维度表
"""
from sqlalchemy import select, update, delete
from typing import Any, Dict, Callable, Tuple, List, Optional
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass, field
from collections.abc import Iterable
import pandas as pd
import numpy as np
import re
from sqlalchemy.orm import Session

from ..db.models import (RawDataFileMetadata, DimTrainingPlans, RawDataSwimSession,
                         RawDataHeartRateZone, RawDataSwimSegment, RawDataSwimEvent,
                         RawDataSwimSample)
from ..db.engine import DatabaseManager
from ..db.enums import (ParseStatusEnum, RawFileTypeEnum, RawParseTrainingFlags,
                        SegmentTypeEnum, ConfirmStatusEnum, RawSegmentWindowTypeEnum,
                        RawParseAnomalyFlags, PoolLengthEnum)
from ..db.utils import get_upsert_stmt
from .raw_parser import get_raw_file_parser, RawFileSwimData, RawFileParser
from ..utils.logger import setup_logger, generate_error_id
from ..utils.metric_calculate import (get_avg_pace_per_100m, get_avg_stroke_distance_cm, 
                                      get_avg_stroke_rate, get_avg_swolf,
                                      get_weighted_avg_heart_rate)
from .config import EnvRestTimeConfig

logger = setup_logger(__name__)


@dataclass
class FileParseServiceConfig:
    raw_file_layer_dir: str
    db_manager: DatabaseManager
    need_parse_agent: bool = False
    parse_agent: Any = None


@dataclass
class MergedParseResult:
    session_ids: set[str] = field(default_factory=set)    # 会话ID集合（通常只有一个，但也可能存在多个文件解析出同一会话的情况），用于之后查询数据库再合并处理
    file_ids: Dict[str, set[str]] = field(default_factory=dict)   # 成功解析来源文件ID集合（可能来自多个文件），，格式：{session_id: set(file_ids),...}
    swim_sessions: Dict[str, Dict[str, Any]] = field(default_factory=dict) # 会话数据，格式：{session_id: session,...}
    swim_segments: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)  # 分段数据，格式：{session_id: segments,...}
    swim_heart_rate_zones:Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)   # 心率区间数据，格式：{session_id: hr_zones,...}
    swim_samples: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict) # 采样点数据，格式：{session_id: samples,...}
    swim_events: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict) # 事件数据，格式：{session_id: events,...}，通常只有JSON文件才有


class FileParseService:
    """文件解析服务核心类，提供从原始文件到数据库的完整解析流程。"""
    _IN_QUERY_MAX_ = 500  # SQL IN 查询的单次最大参数数量，超过时需要分批处理

    def __init__(self, config: FileParseServiceConfig):
        self._config = config
        self._plan_cache: Dict[str, str] = {}  # 训练计划缓存，避免重复查询数据库，格式：{record_date: plan_name,...}

    def process(self, start_date: str=None, end_date: str=None) -> dict:
        """执行文件解析服务。

        流程：
        1. 获取待处理文件列表
        2. 逐个解析文件（失败文件标记为 ERROR 并跳过）
        3. 按日期合并 FIT + JSON 解析结果
        4. 如配置启用了 AI 智能体，则纠正/补充
        5. 写入 raw_data 暂存表，更新文件状态为 PARSED

        Returns:
            {
                "total_files": int,
                "total_failed": int,
                "total_merged": int
            }
        """
        total_files = 0
        total_failed = 0
        total_merged = 0

        try:
            # ── 1. 获取待处理文件 ─────────────────────────────────────────
            pending_files = self.get_pending_files(start_date, end_date)
            if not pending_files:
                logger.warning("No pending files found (%s ~ %s)", start_date, end_date)
                return {"total_files": 0, "total_failed": 0, "total_merged": 0,
                        "last_swim_record_date": None}
            total_files = len(pending_files)
            logger.info(
                "Starting file parse: %d pending file(s), start=%s, end=%s",
                total_files, start_date, end_date,
            )

            # ── 2. 解析文件（逐个，失败不阻断） ─────────────────────────────
            parse_result, failed_files = self.parse_pending_files(pending_files)
            total_failed = len(failed_files)
            if failed_files:
                self._mark_file_error(failed_files)

            if not parse_result:
                logger.warning("No parseable data after file parsing, stopping.")
                return {"total_files": total_files, "total_failed": total_failed,
                        "total_merged": 0}

            # ── 3. 合并同日期的 FIT + JSON ─────────────────────────────────
            merged_results = self.merge_parse_result(parse_result)
            total_merged = len(merged_results.session_ids)
            logger.info("Merged into %d session record(s)", total_merged)

            # ── 4. AI 智能体纠正（可选）────────────────────────────────────
            if self._config.need_parse_agent:
                logger.info("Running AI agent correction...")
                merged_results = self._apply_agent_correction(merged_results)
                logger.info("AI agent correction completed")

            # ── 5. 保存 + 更新状态 ────────────────────────────────────────
            self._save_merged_data(merged_results)
            logger.info(
                "Process completed: %d files, %d sessions, %d failed",
                total_files, total_merged, total_failed,
            )

            return {
                "total_files": total_files,
                "total_failed": total_failed,
                "total_merged": total_merged
            }

        except Exception:
            logger.exception(
                "[%s] File Parse Service process failed",
                generate_error_id(),
            )
            raise

    def get_pending_files(self, start_date: str=None, end_date: str=None) -> list[Dict[str, Any]]:
        """获取待处理的文件列表（按游泳日期升序排列）。

        Returns:
            parse_status=pending 的文件元数据列表，可能为空。
        """
        conditions = [RawDataFileMetadata.parse_status == ParseStatusEnum.PENDING]
        if start_date:
            conditions.append(RawDataFileMetadata.swim_record_date >= start_date)
        if end_date:
            conditions.append(RawDataFileMetadata.swim_record_date <= f"{end_date} 23:59:59")

        _db_manager = self._config.db_manager
        file_metas = []
        with _db_manager.read_session() as session:
            stmt = (
                select(RawDataFileMetadata)
                .where(*conditions)
                .order_by(RawDataFileMetadata.swim_record_date.asc())
            )
            _query_result = session.execute(stmt).scalars()
            for r in _query_result:
                file_metas.append(r.to_dict(time_format=None))

        logger.debug("Found %d pending file(s)", len(file_metas))
        return file_metas
    
    def parse_pending_files(
        self, pending_files: list[Dict[str, Any]],
    ) -> tuple[Dict[str, Dict[str, RawFileSwimData]], list[dict]]:
        """逐个解析待处理文件。

        每个文件独立 try/except，失败时自动标记为 ERROR 状态并跳过，
        不阻断其他文件的解析。

        Returns:
            (按日期分组的解析结果, 解析失败的 file_id 集合)
        """
        result: Dict[str, Dict[str, RawFileSwimData]] = defaultdict(dict)
        failed_files: list[dict] = []
        raw_file_layer_dir = Path(self._config.raw_file_layer_dir)

        for idx, file_meta in enumerate(pending_files, start=1):
            file_path = raw_file_layer_dir / file_meta.get("file_path")
            logger.debug(
                "[%d/%d] Parsing file_id=%d: %s",
                idx, len(pending_files), file_meta.get("file_id"), file_meta.get("file_name"),
            )
            try:
                file_parser = get_raw_file_parser(file_path, file_meta.get("file_id"))
                parse_data = file_parser.parse()
            except Exception:
                eid = generate_error_id()
                logger.exception(
                    "[%s] Failed to parse file_id=%d (%s)",
                    eid, file_meta.get("file_id"), file_meta.get("file_name"),
                )
                # 标记为错误状态
                failed_files.append({
                    "file_id": file_meta.get("file_id"),
                    "parse_status": ParseStatusEnum.ERROR.value,
                    "parse_error_message": f"[{eid}] Parse error",
                    "updated_at": pd.Timestamp.now(),
                })
                continue

            record_date = file_meta.get("swim_record_date")
            if not isinstance(record_date, str):
                record_date = record_date.strftime("%Y-%m-%d %H:%M:00")
            result[record_date][parse_data.source_type] = parse_data

        if failed_files:
            logger.warning("Parsing completed: %d success, %d failed", len(pending_files) - len(failed_files), len(failed_files))
        return dict(result), failed_files

    def _mark_file_error(self, failed_files: list[dict]) -> None:
        """将单个文件标记为 ERROR 状态（通常发生于解析异常时）。"""
        try:
            _db_manager = self._config.db_manager
            with _db_manager.write_session() as session:
                for chunk in range(0, len(failed_files), self._IN_QUERY_MAX_):
                    stmt = get_upsert_stmt(session, failed_files[chunk:chunk + self._IN_QUERY_MAX_], RawDataFileMetadata,
                                        ["file_id"], "do_update",
                                        ["parse_status", "parse_error_message", "updated_at"])
                    session.execute(stmt)
        except Exception:
            logger.exception(
                "[%s] Failed to mark %d failed files as ERROR",
                generate_error_id(), len(failed_files),
            )
    
    def merge_parse_result(self, parse_result: Dict[str, Dict[str, RawFileSwimData]]) -> MergedParseResult:
        """
        合并解析结果
        1. 如果同时存在FIT和JSON解析数据，汇总信息和心率数据优先采用FIT，而分段数据则优先采用JSON，采样数据优化FIT，事件数据优化JSON
        2. 只有单个JSON/FIT 数据时，不用考虑优化级别，再训练标签再去处理
        """
        merged_results = MergedParseResult()

        for record_date, sources in parse_result.items():
            fit_data = sources.get(RawFileTypeEnum.FIT.value)
            json_data = sources.get(RawFileTypeEnum.JSON.value)

            if fit_data and json_data:
                swim_session = self._merge_swim_session({
                    RawFileTypeEnum.FIT.value: fit_data.swim_session,
                    RawFileTypeEnum.JSON.value: json_data.swim_session
                })
                swim_segments = self._merge_swim_segments({
                    RawFileTypeEnum.FIT.value: fit_data.swim_length_segments + fit_data.swim_lap_segments,
                    RawFileTypeEnum.JSON.value: json_data.swim_length_segments + json_data.swim_lap_segments
                }, json_data.swim_events)
                swim_heart_rate_zones = fit_data.swim_heart_rate_zones or json_data.swim_heart_rate_zones
                swim_samples = fit_data.swim_samples or json_data.swim_samples
                swim_events = json_data.swim_events

                # 做错误编程修复，只有在双源情况下才做错误修复
                swim_session, swim_segments = self._fix_anomaly_datas(swim_session, swim_segments, swim_events)
            elif fit_data:
                swim_session = self._merge_swim_session({RawFileTypeEnum.FIT.value: fit_data.swim_session}, False)
                swim_segments = self._merge_swim_segments({
                    RawFileTypeEnum.FIT.value: fit_data.swim_length_segments + fit_data.swim_lap_segments
                })
                swim_heart_rate_zones = fit_data.swim_heart_rate_zones
                swim_samples = fit_data.swim_samples
                swim_events = []
            elif json_data:
                swim_session = self._merge_swim_session({RawFileTypeEnum.JSON.value: json_data.swim_session}, False)
                swim_segments = self._merge_swim_segments({
                    RawFileTypeEnum.JSON.value: json_data.swim_length_segments + json_data.swim_lap_segments
                }, json_data.swim_events)
                swim_heart_rate_zones = json_data.swim_heart_rate_zones
                swim_samples = json_data.swim_samples
                swim_events = json_data.swim_events
            else:
                continue

            merged_results.session_ids.add(swim_session['session_id'])
            merged_results.file_ids[swim_session['session_id']] = set(swim_session['file_id'])
            merged_results.swim_sessions[swim_session['session_id']] = swim_session
            merged_results.swim_segments[swim_session['session_id']] = swim_segments
            merged_results.swim_heart_rate_zones[swim_session['session_id']] = swim_heart_rate_zones
            merged_results.swim_samples[swim_session['session_id']] = swim_samples
            merged_results.swim_events[swim_session['session_id']] = swim_events or []

        return merged_results
    
    def _merge_swim_session(self, data_source: Dict[str, Dict[str, Any]], all: bool = True) -> Dict[str, Any]:
        """
        合并游泳会话数据
        如果同时存在FIT和JSON数据，按如下规则进行合并：
        1. 优先JSON的数据包括：时间相关数据，池长数据、划水相关数据
        2. 优先FIT的数据包括：距离、心率、泳姿、环境和个人反馈数据优化使用FIT数据
        3. 同时的数据：file_id, source_type, anomaly_flags
        4. 练习标签数据：持续游和间歇游采用JSON数据，其他数据采用FIT数据

        Args:
            data_source (dict): 数据源，格式：{FIT: fit_session, JSON: json_session}
            all (bool, optional): 数据源是否同时包括FIT和JSON。 Defaults to True.

        Returns:
            Dict[str, Any]: 合并后的会话数据
        """
        session_map = {
            'session_id': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'file_id': _merge,
            'source_type': _merge,
            'record_date': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'duration_seconds': (_extract, {'key': RawFileTypeEnum.JSON.value}),
            'distance_meters': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'pool_length': (_extract, {'key': RawFileTypeEnum.JSON.value}),
            'num_active_lengths': (_extract, {'key': RawFileTypeEnum.JSON.value}),
            'pause_time': (_extract, {'key': RawFileTypeEnum.JSON.value}),
            'calories_burned': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'recovery_time': (_extract, {'key': RawFileTypeEnum.JSON.value}),
            'trainging_load_peak': (_extract, {'key': RawFileTypeEnum.JSON.value}),
            'tss': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'epoc': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'pte': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'personal_feeling': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'remark': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'swim_style': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'avg_pace_seconds_per_100m': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'avg_swolf': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'avg_heart_rate': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'max_heart_rate': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'min_heart_rate': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'stroke_rate': (_extract, {'key': RawFileTypeEnum.JSON.value}),
            'stroke_count': (_extract, {'key': RawFileTypeEnum.JSON.value}),
            'water_temperature_c': (_extract, {'key': RawFileTypeEnum.FIT.value}),
            'moving_time': (_extract, {'key': RawFileTypeEnum.JSON.value}),
            'stroke_distance_cm': (_extract, {'key': RawFileTypeEnum.JSON.value}),
            'rest_time': (_extract, {'key': RawFileTypeEnum.JSON.value}),
            'training_flag': _merge_training_flag,
            'anomaly_flags': (_merge, {}),
            'anomaly_fixed_status': _merge_anomaly_fixed_status,
        }
        swim_session = {
            'medley_style': None,
            'training_type': None
        }
        for field, extractor in session_map.items():
            swim_session[field] = _call_extractor(data_source, field, extractor)
        # 查询训练计划表，获取训练计划信息
        swim_session['training_plan'] = self._get_swim_plan(swim_session["record_date"])

        # 合并后再根据remark字段信息进行一轮泳姿和个人感觉信息提取，以及错误信息提取
        training_flag, swim_style, personal_feeling = _extract_swim_training_style_feeling(swim_session.get('remark'))
        remark_anomaly_flags = _extract_anomaly_flags(swim_session.get('remark'))
        new_anomaly_flags = set()
        new_anomaly_fixed_status = defaultdict(dict)
        if remark_anomaly_flags:
            new_anomaly_flags |= remark_anomaly_flags
            for f in remark_anomaly_flags:
                new_anomaly_fixed_status[f] = {fd: False for fd in RawFileParser.ANOMALY_FLAG_FIXING_SECTION.get(f)}
    
        if training_flag:
            if training_flag != swim_session['training_flag']:
                if training_flag == RawParseTrainingFlags.NO_STROKE.value:
                    new_anomaly_flags.add(RawParseAnomalyFlags.NO_STROKE.value)
                    new_anomaly_fixed_status[RawParseAnomalyFlags.NO_STROKE.value] = {
                            'session': False,
                            'segment': False,
                        }

                swim_session['training_flag'] = training_flag

        if personal_feeling:
            swim_session['personal_feeling'] = personal_feeling

        if swim_style:
            # 备注的泳姿，还要如从文件识别的做校验文件识别是否失误
            if swim_session['swim_style'] != swim_style:
                swim_session['swim_style'] = swim_style
                new_anomaly_flags.add(RawParseAnomalyFlags.STROKE_MISMATCH.value)
                new_anomaly_fixed_status[RawParseAnomalyFlags.STROKE_MISMATCH.value] = {
                    'session': True,
                    'segment': False,
                }
        
        # 当数据源同时包括FIT和JSON数据时，去针对对比两者的距离来判断相关距离异常问题：多分拆单圏，或者池长设置错误给之后的修正做准备
        if all and swim_session['training_flag'] not in [RawParseTrainingFlags.NO_STROKE.value, RawParseTrainingFlags.SINGLE_STROKE.value]:
            # 排除无划臂活动
            fit_distance = data_source.get(RawFileTypeEnum.FIT.value, {}).get('distance_meters')
            json_distance = data_source.get(RawFileTypeEnum.JSON.value, {}).get('distance_meters')
            if fit_distance and json_distance and fit_distance != json_distance:
                # 两者不相等，即是FIT做了距离修正，表示距离数据异常，而JSON已明确识别出"距离错误-数值不对"的异常
                # 所以在此只需要做"多分拆单圏"，或者"池长设置错误"的识别
                pool_length = int(swim_session.get('pool_length').rstrip('m'))
                num_active_lengths = swim_session.get('num_active_lengths')
                new_pool_length = round(fit_distance / num_active_lengths)
                _temp_anomaly_flags = set()
                if new_pool_length in [25, 50]:
                    # 纯池长错误的可能
                    # 也有可能是误拆单圈的错误，当pool_length=50，以及正确单圈数与错误单圈数是2倍关系
                    has_distance_anomaly = any(f in new_anomaly_flags for f in [RawParseAnomalyFlags.POOL_LENGTH_WRONG.value,
                RawParseAnomalyFlags.DISTANCE_VALUE_WRONG.value, RawParseAnomalyFlags.DISTANCE_SPLIT_MERGE.value])
                    if not has_distance_anomaly:
                        if pool_length != new_pool_length:
                            # 但这里只对可确定情况认为是池长错误，而无法区别的情况标记“未知”类型，交由人工去处理
                            if (pool_length == 25) or (pool_length == 50 and num_active_lengths % 2 == 1):
                                _temp_anomaly_flags.add(RawParseAnomalyFlags.POOL_LENGTH_WRONG.value)
                            else:
                                _temp_anomaly_flags.add(RawParseAnomalyFlags.DISTANCE_UNKNOWN.value)
                        else:
                            if fit_distance < json_distance:
                                # 误拆单圈错误
                                _temp_anomaly_flags.add(RawParseAnomalyFlags.DISTANCE_SPLIT_MERGE.value)
                            else:
                                # 这情况属于"距离错误-数值不对"的异常，虽JSON解析时已经标记了，这里也做多一次标记
                                _temp_anomaly_flags.add(RawParseAnomalyFlags.DISTANCE_VALUE_WRONG.value)
                else:
                    # 误拆单圈错误 
                    _temp_anomaly_flags.add(RawParseAnomalyFlags.DISTANCE_SPLIT_MERGE.value)
                    if pool_length == 25 and fit_distance > json_distance:
                        # 存在错误池长（实是50米，但记录是25米），而另一池长错误（实25米，记录是50米）难以识别，所以这里忽略交由人工处理
                        _temp_anomaly_flags.add(RawParseAnomalyFlags.POOL_LENGTH_WRONG.value)
                new_anomaly_flags |= _temp_anomaly_flags
                for f in _temp_anomaly_flags:
                    new_anomaly_fixed_status[f] = {fd: False for fd in RawFileParser.ANOMALY_FLAG_FIXING_SECTION.get(f)}
        
        # 处理异常标签和处理状态
        swim_session['anomaly_flags'] = _merge({
            RawFileTypeEnum.FIT.value: {'anomaly_flags': swim_session['anomaly_flags']},
            RawFileTypeEnum.JSON.value: {'anomaly_flags': new_anomaly_flags},
        }, 'anomaly_flags')
        swim_session['anomaly_fixed_status'] = _merge_anomaly_fixed_status({
                RawFileTypeEnum.FIT.value: {'anomaly_fixed_status': swim_session['anomaly_fixed_status']},
                RawFileTypeEnum.JSON.value: {'anomaly_fixed_status': dict(new_anomaly_fixed_status)},
            }, 'anomaly_fixed_status')

        return swim_session
        
    def _merge_swim_segments(self, data_source: Dict[str, List[Dict[str, Any]]], event_data: list=[]) -> List[Dict[str, Any]]:
        """
        合并游泳段数据
        如果同时存在FIT和JSON数据，按如下规则进行合并：
        1. 池长单圏数据：JSON数据优先，FIT补充空闲的分段数据
        2. 手动单圈数据：JSON数据优先
        
        如果仅FIT 或者 JSON数据，规则为：
        1. 手动单圈数据：FIT时，为空

        如何选择池长单圏，还是手动单圏数据，根据training_flag字段进行判断：
        - 持续（热身，放松）和间歇游：池长单圏
        - 无划臂/单臂：手动单圈数据，做过滤技术指标数据，设置为0

        Args:
            data_source: 数据源，包含FIT和JSON的分段数据
            event_data: 游泳事件数据

        Returns:
            List[Dict[str, Any]]: 合并后的游泳段数据
        """
        fit_segments = data_source.get(RawFileTypeEnum.FIT.value)
        json_segments = data_source.get(RawFileTypeEnum.JSON.value)
        _convert_to_list = lambda x: x if isinstance(x, Iterable) and not isinstance(x, (str, bytes)) else [x]
        if fit_segments and json_segments:
            fit_df = pd.DataFrame(fit_segments)
            fit_df['start_time'] = pd.to_datetime(fit_df['start_time'])
            fit_df['end_time'] = pd.to_datetime(fit_df['end_time'])
            fit_df = fit_df.replace({np.nan: None, pd.NaT: None})

            json_df = pd.DataFrame(json_segments)
            json_df['start_time'] = pd.to_datetime(json_df['start_time'])
            json_df['end_time'] = pd.to_datetime(json_df['end_time'])            
            json_df = json_df.replace({np.nan: None, pd.NaT: None})

            fit_df_pool_length = fit_df[fit_df['window_type']==RawSegmentWindowTypeEnum.POOL_LENGTH.value]
            json_df_pool_length = json_df[json_df['window_type']==RawSegmentWindowTypeEnum.POOL_LENGTH.value]
            json_df_lap = json_df[
                    json_df['window_type']==RawSegmentWindowTypeEnum.LAP.value
                ].sort_values(by="start_time").reset_index(drop=True)
            json_df_lap[['file_id', 'source_type']] = json_df_lap[
                    ['file_id', 'source_type']
                ].apply({'file_id': _convert_to_list, 'source_type': _convert_to_list})
            # 提取基本数据，并对基本数据源按开始日期做排序
            fit_df_pool_length_base = fit_df_pool_length[
                    fit_df_pool_length["segment_type"]==SegmentTypeEnum.BASIC.value
                ].sort_values(by="start_time").reset_index(drop=True)
            # Json 数据源按结束日期排序，因为源文件就只有结束时间，以及也是按结束时间排序的
            json_df_pool_length_base = json_df_pool_length[
                    json_df_pool_length["segment_type"]==SegmentTypeEnum.BASIC.value
                ].sort_values(by="end_time").reset_index(drop=True)
            json_fields = [
                'distance_meters', 'duration_seconds', 'avg_pace_seconds_per_100m', 
                'avg_swolf', 'avg_heart_rate', 'max_heart_rate', 'min_heart_rate', 
                'stroke_rate', 'stroke_count', 'water_temperature_c', 'calories_burned'
            ]
            # 使用事件数据更新基本池长单圈的划数
            event_basic_segment_strokes = _count_event_basic_strokes(event_data)
            if not event_basic_segment_strokes.empty:
                json_df_pool_length_base['start_time'] = event_basic_segment_strokes['start_time']
                json_df_pool_length_base['end_time'] = event_basic_segment_strokes['end_time']
                json_df_pool_length_base['stroke_count'] = event_basic_segment_strokes['stroke_count']
                json_df_pool_length_base['avg_swolf'] = (json_df_pool_length_base['stroke_count'] + 
                                                         json_df_pool_length_base['duration_seconds']).round().astype(int)
                json_df_pool_length_base['stroke_rate'] = np.where(
                    json_df_pool_length_base['duration_seconds'] > 0,
                    (json_df_pool_length_base['stroke_count'] / 
                    json_df_pool_length_base['duration_seconds'] * 60).round().astype(int),
                    None
                )
            fit_df_pool_length_base[json_fields] = None
            pool_length_combine_df = fit_df_pool_length_base.combine_first(json_df_pool_length_base)
            
            fit_df_pool_length_idle = fit_df_pool_length[
                    fit_df_pool_length["segment_type"]==SegmentTypeEnum.IDLE.value
                ]
            fit_df_pool_length_idle[['file_id', 'source_type']] = fit_df_pool_length_idle[
                    ['file_id', 'source_type']
                ].apply({'file_id': _convert_to_list, 'source_type': _convert_to_list})
            # 合并基本池长单圏数据
            def get_first_file_id(idx):
                val = json_df_pool_length_base['file_id'].iloc[idx]
                if isinstance(val, list):
                    return int(val[0]) if val else None
                return int(val) if val is not None else None

            pool_length_combine_df['file_id'] = [
                _apply_combine_to_list(f, get_first_file_id(i)) 
                for i, f in enumerate(pool_length_combine_df['file_id'])
            ]
            
            pool_length_combine_df['source_type'] = [
                _apply_combine_to_list(f, json_df_pool_length_base['source_type'].iloc[i]) 
                for i, f in enumerate(pool_length_combine_df['source_type'])
            ]
            length_segment_df = pd.concat([fit_df_pool_length_idle, pool_length_combine_df]).sort_values(by='end_time').reset_index(drop=True)
            # 重置排序号
            length_segment_df['segment_number'] = list(range(1, len(length_segment_df)+1))
            json_df_lap = json_df_lap.sort_values(by="end_time").reset_index(drop=True)
            json_df_lap['segment_number'] = list(range(1, len(json_df_lap)+1))
            
            return length_segment_df.to_dict(orient='records') + json_df_lap.to_dict(orient='records')
        else:
            segments = json_segments or fit_segments
            # 处理需要转换列表值
            if segments:
                segment_df = pd.DataFrame(segments)
                segment_df = segment_df.replace({np.nan: None, pd.NaT: None})
                segment_df[['file_id', 'source_type']] = segment_df[
                    ['file_id', 'source_type']
                ].apply({'file_id': _convert_to_list, 'source_type': _convert_to_list})

                # 排序重置序号，使用结束时间排序安全高，因为json 数据源就只有结束时间，以及也是按结束时间排序的
                segment_df_pool_length = segment_df[
                    segment_df['window_type']==RawSegmentWindowTypeEnum.POOL_LENGTH.value
                ].sort_values(by='end_time').reset_index(drop=True)
                segment_df_lap = segment_df[
                    segment_df['window_type']==RawSegmentWindowTypeEnum.LAP.value
                ].sort_values(by='end_time').reset_index(drop=True)
                segment_df_pool_length['segment_number'] = list(range(1, len(segment_df_pool_length)+1))
                segment_df_lap['segment_number'] = list(range(1, len(segment_df_lap)+1))
                
                segments = segment_df_pool_length.to_dict(orient='records') + segment_df_lap.to_dict(orient='records')
            
            return segments
        
    def _fix_anomaly_datas(self, swim_session: Dict[str, Any], 
                           swim_segments: List[Dict[str, Any]],
                           swim_events: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        """
        编程修复异常数据。只接受多数据源才做简单识别处理，只针对会话和分段数据。
        按优先级顺序处理（高优先级先处理），保证依赖关系正确。
        """
        source_type = swim_session.get('source_type')
        if source_type and len(source_type) < 2:
            logger.warning(
                "[%s] Fix anomaly data skipped: session_id=%s don't have multiple source types: %s",
                generate_error_id(), swim_session.get('session_id'), source_type,
            )
            return swim_session, swim_segments
        
        # 优先级 1→7 升序
        _anomaly_priority = (
            RawParseAnomalyFlags.MISS_ACTIVE_LENGTH.value,
            RawParseAnomalyFlags.POOL_LENGTH_WRONG.value,
            RawParseAnomalyFlags.DISTANCE_UNKNOWN.value,
            RawParseAnomalyFlags.ERROR_DISTANCE.value,
            RawParseAnomalyFlags.REST_TIME_ERROR.value,
            RawParseAnomalyFlags.SPLIT_MERGE.value,
            RawParseAnomalyFlags.STROKE_MISMATCH.value,
            RawParseAnomalyFlags.NO_STROKE.value,
        )
        fix_anomaly_map = {
            RawParseAnomalyFlags.MISS_ACTIVE_LENGTH.value: _fix_anomaly_miss_active_length,
            RawParseAnomalyFlags.POOL_LENGTH_WRONG.value: _fix_anomaly_pool_length_wrong,
            RawParseAnomalyFlags.ERROR_DISTANCE.value: _fix_anomaly_error_distance,
            RawParseAnomalyFlags.SPLIT_MERGE.value: _fix_anomaly_split_merge,
            RawParseAnomalyFlags.STROKE_MISMATCH.value: _fix_anomaly_stroke_mismatch,
            RawParseAnomalyFlags.REST_TIME_ERROR.value: _fix_anomaly_rest_time_wrong,
            RawParseAnomalyFlags.NO_STROKE.value: _fix_anomaly_no_stroke,
            RawParseAnomalyFlags.DISTANCE_UNKNOWN.value: _fix_anomaly_distance_unknown,
        }
        
        # 在修复之前验证是否有休息时间错误
        session_data, segment_data = _validate_anomaly_rest_time(swim_session, swim_segments, swim_events)
        anomaly_flags = session_data.get('anomaly_flags')
        if anomaly_flags:
            anomaly_set = set(anomaly_flags)
            for flag in _anomaly_priority:
                if flag not in anomaly_set:
                    continue
                fix_func = fix_anomaly_map.get(flag)
                if fix_func is None:
                    continue
                session_data, segment_data = fix_func(
                    session_data, segment_data, swim_events, flag,
                )

        return session_data, segment_data

        
    def _get_swim_plan(self, record_date: str) -> Optional[str]:
        """获取训练日期对应的训练计划。

        Returns:
            匹配的训练计划名称，或 None（无计划 / 查询异常）。
        """
        try:
            _dt = pd.to_datetime(record_date).date()
            plan_cache_key = _dt.strftime("%Y-%m-%d")
            if plan_cache_key in self._plan_cache:
                return self._plan_cache[plan_cache_key]
            plan = None
            with self._config.db_manager.read_session() as session:
                plan = session.query(DimTrainingPlans).filter(
                    DimTrainingPlans.start_date <= _dt,
                    DimTrainingPlans.end_date >= _dt,
                ).order_by(
                    DimTrainingPlans.start_date.desc()
                ).first()
                if plan:
                    self._plan_cache[plan_cache_key] = plan.training_plan_name
                    return plan.training_plan_name
                else:
                    # 查询没有结果代表这个日期是没有计划的
                    self._plan_cache[plan_cache_key] = None
                    return None
        except Exception:
            logger.warning(
                "[%s] Failed to query training plan for date=%s",
                generate_error_id(), record_date,
            )
            return None

    def _apply_agent_correction(self, merged_data: MergedParseResult) -> MergedParseResult:
        """
        Use AI agent to correct or supplement data if configured.
        """
        # Placeholder for agent logic
        # Example:
        # for date, data in merged_data.items():
        #     corrected_data = self._config.parse_agent.correct(data)
        #     merged_data[date] = corrected_data
        return merged_data

    def _save_merged_data(
        self,
        merged_data: MergedParseResult
    ) -> None:
        """将合并后的解析数据写入 raw_data 暂存表，并更新文件元数据状态。

        处理逻辑：
        1. 若 session 已存在且 confirm_status!=PENDING → 跳过数据写入，仅标记文件为 PARSED
        2. 若 session 已存在且 confirm_status==PENDING → 按解析合并规则合并后再更新
        3. 若 session 不存在 → 直接写入
        4. HR zone：保持首次上传
        5. Event：仅当新数据含 JSON 时才写入（FIT 无 event）
        6. Sample：保持首次上传
        7. Segment：读取 DB 已有数据，用 _merge_swim_segments 逻辑合并后 upsert
        """
        if not merged_data:
            logger.info("No merged data to save")
            return

        session_ids = merged_data.session_ids
        file_ids = merged_data.file_ids
        db_manager = self._config.db_manager

        ctx = self._load_session_context(session_ids)
        if not ctx:
            logger.warning("Failed to load session context for session_ids: %s", session_ids)
            return

        # ── 1. 已确认/跳过 session → 仅标记文件 ────────────────────────────
        if ctx.skipped_sessions:
            skipped_file_ids = set()
            for sid in ctx.skipped_sessions:
                skipped_file_ids.update(file_ids.get(sid))
            try:
                logger.info(
                    "Skipping sessions, marked %d file(s) as PARSED",
                    len(skipped_file_ids),
                )
                with db_manager.write_session() as db_session:
                    self._update_file_parse_status(db_session, skipped_file_ids, ParseStatusEnum.PARSED.value)
            except Exception:
                logger.exception(
                    "[%s] Failed to update parse status for skipped file_ids: %s",
                    generate_error_id(), list(skipped_file_ids),
                )

        # ── 2. 直接写入 session ───────────────────────────────────────
        if ctx.not_exist_sessions:
            logger.info(
                "Saving sessions: %d new session(s) to insert",
                len(ctx.not_exist_sessions)
            )
            data_to_insert = {
                'swim_sessions': [],
                'swim_hr_zones': [],
                'swim_segments': [],
                'swim_samples': [],
                'swim_events': []
            }
            insert_file_ids = set()
            for sid in ctx.not_exist_sessions:
                data_to_insert['swim_sessions'].append(merged_data.swim_sessions.get(sid))
                data_to_insert["swim_hr_zones"] += merged_data.swim_heart_rate_zones.get(sid)
                data_to_insert['swim_segments'] += merged_data.swim_segments.get(sid)
                data_to_insert['swim_samples'] += merged_data.swim_samples.get(sid)
                data_to_insert['swim_events'] += merged_data.swim_events.get(sid)
                insert_file_ids.update(file_ids.get(sid))

            try:
                with db_manager.write_session() as db_session:
                    self._insert_swim_data(db_session, data_to_insert)
                    self._update_file_parse_status(db_session, insert_file_ids, ParseStatusEnum.PARSED.value)
            except Exception:
                logger.exception(
                    "[%s] Failed to insert new sessions or update file status for session_ids: %s",
                    generate_error_id(), list(ctx.not_exist_sessions),
                )

        # ── 3. 更新写入 session ────────────────────────────────────────────────
        if ctx.existing_sessions:
            logger.info(
                "Updating sessions: %d existing session(s) to update",
                len(ctx.existing_sessions)
            )
            data_to_update = {
                'swim_sessions': [],
                'swim_segments': [],
            }
            data_to_insert = {
                'swim_segments': [],
                'swim_events': []
            }
            del_segment_ids = []
            existing_file_ids = set()
            try:
                with db_manager.write_session() as db_session:
                    for sid, existing in ctx.existing_sessions.items():
                        new_session = merged_data.swim_sessions.get(sid)
                        new_source_type = new_session.get('source_type')
                        merged_swim_session = self._merge_existing_session(new_session, existing)
                        existing_source_type = existing.get('source_type')
                        if merged_swim_session:
                            new_segments = merged_data.swim_segments.get(sid)
                            new_events = merged_data.swim_events.get(sid)
                            if RawFileTypeEnum.JSON.value not in existing_source_type:
                                # FIT 无 event，所以做events写入
                                data_to_insert['swim_events'] += new_events
                            else:
                                new_events = self._load_existing_event(db_session, sid)
                            existing_segments = self._load_existing_segment(db_session, sid)
                            if len(new_source_type) == 1:
                                # 先去做分段合并
                                merged_existing = [{k: v for k,v in es.items() if k not in ('segment_id', 'created_at')}
                                                    for es in existing_segments]
                                new_segments = self._merge_swim_segments({existing_source_type[0]: merged_existing,
                                                            new_source_type[0]: new_segments}, new_events)
                            merged_swim_session, merged_segments = self._fix_anomaly_datas(merged_swim_session,
                                                                                           new_segments,
                                                                                           new_events)
                            insert_segs, update_segs, del_ids = self._split_segments_with_existing(existing_segments,
                                                                                        merged_segments)
                            data_to_update['swim_sessions'].append(merged_swim_session)
                            data_to_update['swim_segments'] += update_segs
                            data_to_insert['swim_segments'] += insert_segs
                            del_segment_ids += del_ids
                        existing_file_ids.update(file_ids.get(sid))

                    self._update_swim_data(db_session, data_to_update)
                    self._del_swim_segment_data(db_session, del_segment_ids)
                    self._insert_swim_data(db_session, data_to_insert)
                    self._update_file_parse_status(db_session, existing_file_ids, ParseStatusEnum.PARSED.value)
            except Exception:
                logger.exception(
                    "[%s] Failed to update sessions for session_ids: %s",
                    generate_error_id(), list(ctx.existing_sessions.keys()),
                )

    # ── 批量加载上下文 ────────────────────────────────────────────────────────
    @dataclass
    class _SessionContext:
        """批量查询返回的上下文数据，供后续合并处理使用。"""
        existing_sessions: Dict[str, dict]   # 存在但未确认的 session 数据，格式：{id:session,...}
        skipped_sessions: set[str]  # 不用处理/或者已确认的 session 数据，格式：set(session_ids)
        not_exist_sessions: set[str]  # 不存在的 session 数据，格式：set(session_ids)

    def _load_session_context(self, session_ids: set[str]) -> _SessionContext | None:
        """一次批量查询加载所有 session 已有数据，供 _save_merged_data 使用。"""
        sids = list(session_ids)
        if not sids:
            return None

        db_manager = self._config.db_manager
        existing_sessions = {}
        skipped_sessions = set()
        not_exist_sessions = set()
        with db_manager.read_session() as db_session:
            for i in range(0, len(sids), self._IN_QUERY_MAX_):
                batch_sids = sids[i : i + self._IN_QUERY_MAX_]
                # ── sessions ──
                _query_result = db_session.execute(
                    select(RawDataSwimSession).where(RawDataSwimSession.session_id.in_(batch_sids))
                ).scalars()
                for r in _query_result:
                    if r.confirm_status == ConfirmStatusEnum.PENDING:
                        if len(r.file_id) > 1:
                            skipped_sessions.add(r.session_id)
                        else:
                            existing_sessions[r.session_id] = r.to_dict(time_format=None)
                    else:
                        skipped_sessions.add(r.session_id)
        not_exist_sessions = set(session_ids) -  skipped_sessions - set(existing_sessions.keys())

        return self._SessionContext(
            existing_sessions=existing_sessions,
            skipped_sessions=skipped_sessions,
            not_exist_sessions=not_exist_sessions
        )
    
    def _update_file_parse_status(self, db_session: Session, file_ids: set[int], new_status: str) -> None:
        """批量更新文件的解析状态（如标记为 PARSED）。"""
        try:
            file_ids = list(set(file_ids))  # 确保是 set 类型，方便后续操作
            for chunk in range(0, len(file_ids), self._IN_QUERY_MAX_):
                stmt = (
                    update(RawDataFileMetadata)
                    .where(RawDataFileMetadata.file_id.in_(file_ids[chunk:chunk + self._IN_QUERY_MAX_]))
                    .values(parse_status=new_status)
                )
                db_session.execute(stmt)
            logger.info("Updated parse_status to %s for %d file(s)", new_status, len(file_ids))
        except Exception:
            logger.exception(
                "[%s] Failed to update parse status for file_ids: %s",
                generate_error_id(), list(file_ids),
            )

    def _load_existing_segment(self, db_session: Session, session_id: str) -> list[dict]:
        """加载已有的分段数据，供合并使用。"""
        segments = []
        _query_result = db_session.execute(
                select(RawDataSwimSegment).where(RawDataSwimSegment.session_id == session_id)
            ).scalars()
        for r in _query_result:
            segments.append(r.to_dict(time_format=None))
        return segments
    
    def _load_existing_event(self, db_session: Session, session_id: str) -> list[dict]:
        """加载已有的事件数据，供数据修正使用。"""
        events = []
        _query_result = db_session.execute(
                select(RawDataSwimEvent).where(RawDataSwimEvent.session_id == session_id)
            ).scalars()
        for r in _query_result:
            events.append(r.to_dict(time_format=None))
        return events
    
    # ── 数据表写入工具 ────────────────────────────────────────────────────────
    def _insert_swim_data(self, db_session: Session,
                          data_to_insert: Dict[str, List[dict]]) -> None:
        """批量写入 游泳数据（session、hr_zone、segment、sample、event）。"""
        table_model_map = {
            'swim_sessions': RawDataSwimSession,
            'swim_hr_zones': RawDataHeartRateZone,
            'swim_segments': RawDataSwimSegment,
            'swim_samples': RawDataSwimSample,
            'swim_events': RawDataSwimEvent
        }
        chunk_size = 1000  # 可根据实际情况调整批量大小
        for data_type, rows in data_to_insert.items():
            model_cls = table_model_map.get(data_type)
            if not model_cls:
                logger.warning("Unknown data type for insert: %s", data_type)
                continue
            for i in range(0, len(rows), chunk_size):
                chunk = rows[i : i + chunk_size]
                stmt = get_upsert_stmt(db_session, chunk, model_cls)
                db_session.execute(stmt)

    def _update_swim_data(self,
        db_session: Session, data_to_update: Dict[str, List[dict]],
    ) -> None:
        """批量更新 游泳数据（session、hr_zone、segment、sample、event）。"""
        table_model_map = {
            'swim_sessions': {'table': RawDataSwimSession, 'conflict_columns': ['session_id']},
            'swim_hr_zones': {'table': RawDataHeartRateZone, 'conflict_columns': ['zone_id']},
            'swim_segments': {'table': RawDataSwimSegment, 'conflict_columns': ['segment_id']},
            'swim_samples': {'table': RawDataSwimSample, 'conflict_columns': ['sample_id']},
            'swim_events': {'table': RawDataSwimEvent, 'conflict_columns': ['event_id']}
        }
        chunk_size = 1000  # 可根据实际情况调整批量大小
        for data_type, rows in data_to_update.items():
            model_cls = table_model_map.get(data_type)
            if not model_cls:
                logger.warning("Unknown data type for upsert: %s", data_type)
                continue
            table = model_cls.get('table')
            conflict_columns = model_cls.get('conflict_columns')
            for i in range(0, len(rows), chunk_size):
                chunk = rows[i : i + chunk_size]
                stmt = get_upsert_stmt(
                    db_session, chunk, table,
                    conflict_columns, "do_update",
                )
                db_session.execute(stmt)

    def _del_swim_segment_data(self, db_session: Session, segment_ids: List[int]) -> None:
        """删除游泳分段数据"""
        for i in range(0, len(segment_ids), self._IN_QUERY_MAX_):
            stmt = delete(RawDataSwimSegment).where(
                    RawDataSwimSegment.segment_id.in_(segment_ids[i : i + self._IN_QUERY_MAX_])
                )
            db_session.execute(stmt)

    # ── 拆分不同操作的segments ──────────────────────────
    def _split_segments_with_existing(
        self,
        existing_segments: list[dict],
        new_segments: list[dict]
    ) -> Tuple[list[dict], list[dict], list[int]]:
        """
        将已有 DB segments 与新合并后的 segments 做拆分工作，用于不同的数据操作

        返回：
        - 写入的 segments
        - 更新的 segments
        - 删除的 segment ids列表
        """
        if not existing_segments:
            return new_segments, [], []
            
        len_new = len(new_segments)
        len_existing = len(existing_segments)
        len_diff = len_new - len_existing
        updated_segments = []
        insert_segments = []
        del_segment_ids = []
        if len_diff > 0:
            # 新数据源长度比已有数据源长，则需要拆分写入和更新数据
            insert_segments = new_segments[-len_diff:]
            updated_segments = new_segments[:-len_diff]
            for i, row in enumerate(existing_segments):
                updated_segments[i]['segment_id'] = row['segment_id']
        elif len_diff < 0:
            # 新数据源长度比已有数据源短，则需要删除旧数据
            updated_segments = new_segments
            for i, row in enumerate(existing_segments[:len_diff]):
                updated_segments[i]['segment_id'] = row['segment_id']
            del_segment_ids = [row['segment_id'] for row in existing_segments[len_diff:]]
        else:
            updated_segments = new_segments
            for i, row in enumerate(existing_segments):
                updated_segments[i]['segment_id'] = row['segment_id']

        return insert_segments, updated_segments, del_segment_ids

    # ── 与已有 DB 数据的合并 ──────────────────────────────────────────────────
    def _merge_existing_session(self, new_session: dict, existing: dict) -> dict | None:
        """将新的解析结果合并到已有的 DB session 中，遵循解析数据合并规则。

        规则：
        - file_id / source_type / anomaly_flags → 取并集
        - FIT 优先级字段（距离/心率/泳姿等）→ 若新数据源中有 FIT 且已有数据未含 FIT，则用新值
        - JSON 优先级字段（时间/池长/划水等）→ 若新数据源中有 JSON 且已有数据未含 JSON，则用新值
        """
        new_sources = new_session.get("source_type")
        existing_sources = existing.get("source_type")
        if len(existing_sources) > 1:
            logger.warning(f"已存在游泳会话数据已是由多个数据源组成：{existing_sources}，不需要更新！")
            return None
        
        if len(new_sources) >1 :
            new_session["updated_at"] = pd.Timestamp.now()
            logger.warning(f"新游泳会话数据已是由多个数据源组成：{new_sources}，直接使用新数会话数据替代，无需再合并！")
            return new_session

        existing_source_type = existing_sources[0]
        new_source_type = new_sources[0]
        data_source = {
            existing_source_type: existing,
            new_source_type: new_session,
        }
        merged = self._merge_swim_session(data_source)
        merged["updated_at"] = pd.Timestamp.now()

        logger.debug(
            "Merged session %s: existing_sources=%s, new_sources=%s",
            existing.get("session_id"), existing_sources, new_sources,
        )
        return merged


# ----------------
# Helper functions
# ----------------
def _extract(data_source: dict, field: str, key: str):
    no_key_map = {
        RawFileTypeEnum.FIT.value: RawFileTypeEnum.JSON.value,
        RawFileTypeEnum.JSON.value: RawFileTypeEnum.FIT.value
    }
    if key not in data_source:
        key = no_key_map.get(key)
    return data_source.get(key, {}).get(field)

def _merge(data_source: dict, field: str):
    result = set()
    for row in data_source.values():
        v = row.get(field)
        if v:
            if isinstance(v, Iterable) and not isinstance(v, (str, bytes)):
                result |= set(v)
            else:
                result |= {v}
    return list(result) if result else None

def _apply_combine_to_list(x, y) -> list:
    s_x = set(x) if isinstance(x, Iterable) and not isinstance(y, (str, bytes)) else {x}
    s_y = set(y) if isinstance(y, Iterable) and not isinstance(y, (str, bytes)) else {y}
    return list(s_x | s_y)

def _merge_training_flag(data_source: dict, field: str) -> str | None:
    fit_flag = data_source.get(RawFileTypeEnum.FIT.value, {}).get(field)
    json_flag = data_source.get(RawFileTypeEnum.JSON.value, {}).get(field)
    
    return json_flag or fit_flag

def _merge_anomaly_fixed_status(data_source: dict, field: str):
    """
    合并异常修复状态
    """
    fit_status = data_source.get(RawFileTypeEnum.FIT.value, {}).get(field)
    json_status = data_source.get(RawFileTypeEnum.JSON.value, {}).get(field)
    if fit_status and json_status:
        fit_flags = set(fit_status.keys())
        json_flags = set(json_status.keys())
        same_flags = fit_flags & json_flags
        just_fit_flags = fit_flags - same_flags
        just_json_flags = json_flags - same_flags
        merged_status = {}
        for flag in same_flags:
            merged_status[flag] = {s: (fit_status[flag][s] or json_status[flag][s]) for s in fit_status[flag]}
        for flag in just_fit_flags:
            merged_status[flag] = fit_status[flag]
        for flag in just_json_flags:
            merged_status[flag] = json_status[flag]
        
        return merged_status or None
    else:
        return fit_status or json_status or None

def _call_extractor(
        data_source: dict, field: str, 
        extractor: Tuple[Callable[[Any], Any],Any] | Callable[[Any], Any]
    ) -> Any:
    """
    调用提取函数

    Args:
        value: 值
        formatter: 格式化函数和参数, 或者格式函数
    Returns:
        Any: 格式化后的值
    """
    if extractor is None:
        return None
    if isinstance(extractor, tuple):
        _func, _args = extractor
    else:
        _func, _args = extractor, None
    if not callable(_func):
        raise ValueError(f"提取函数必须是可调用对象！{_func}不可调用！")
    if isinstance(_args, dict):
        value = _func(data_source, field, **_args)
    elif isinstance(_args, list):
        value = _func(data_source, field, *_args)
    elif _args is not None:
        value = _func(data_source, field, _args)
    else:
        value = _func(data_source, field)
    return value

def _fix_anomaly_no_stroke(swim_session: dict, swim_segment: list[dict], 
                           swim_events: list[dict],
                           anomaly_flag: str) -> tuple[dict, list[dict]]:
    """
    处理无划臂或者是单臂分解非完整划水技术指标(划距，划数，划频，SWOLF等)
    另外，还要重新计算移动和休息时间。

    数量检测逻辑：
    - 活动分段（奇数 LAP）== 空闲分段（偶数 LAP）→ 标准逻辑
    - 活动分段 > 空闲分段 → 需判断是否为多出的零时长方段：
      A) 从 remark 第一句话中提取实际分组数
      B) 若有提取结果，对比实际分组数
      C) 若无提取结果，判断多出的活动分段时长是否为零
    """
    session_data = swim_session.copy()
    training_flag = swim_session.get("training_flag")

    if training_flag in (RawParseTrainingFlags.NO_STROKE.value,
                            RawParseTrainingFlags.SINGLE_STROKE.value):
        # 会话数据修复: 划距，划数，划频，SWOLF，配速，移动时间和休息时间
        # 段数据修复: 划数，划频，SWOLF，配速，泳姿，距离
        segment_df = pd.DataFrame(swim_segment)
        segment_df['start_time'] = pd.to_datetime(segment_df['start_time'])
        segment_df['end_time'] = pd.to_datetime(segment_df['end_time'])
        segment_df['duration_seconds'] = segment_df['duration_seconds'].astype(float)

        # ── 计算活动/空闲分段数量 ──────────────────────────
        lap_mask = segment_df['window_type'] == RawSegmentWindowTypeEnum.LAP.value
        active_lap_mask = lap_mask & (segment_df['segment_number'] % 2 == 1)
        idle_lap_mask = lap_mask & (segment_df['segment_number'] % 2 == 0)
        active_count = active_lap_mask.sum()
        idle_count = idle_lap_mask.sum()

        # ── 判断是否实际为相等（多出一个零时长方段视为相等）──
        equal_counts, actual_group = determine_equal_no_stroke_counts(
            swim_session, segment_df, active_lap_mask, active_count, idle_count,
        )

        # ── 弃除超出实际分组数的分段 ──────────────────────────
        if actual_group is not None:
            if active_count > actual_group:
                active_indices_to_drop = segment_df[active_lap_mask].index[
                    actual_group:
                ]
                segment_df.drop(active_indices_to_drop, inplace=True)
                logger.debug(
                    "Dropped %d excess active segment(s) (actual_group=%d)",
                    len(active_indices_to_drop), actual_group,
                )
            if idle_count > actual_group:
                idle_indices_to_drop = segment_df[idle_lap_mask].index[
                    actual_group:
                ]
                segment_df.drop(idle_indices_to_drop, inplace=True)
                logger.debug(
                    "Dropped %d excess idle segment(s) (actual_group=%d)",
                    len(idle_indices_to_drop), actual_group,
                )
            # 重新计算 mask 和计数
            segment_df = segment_df.reset_index(drop=True)
            lap_mask = segment_df['window_type'] == RawSegmentWindowTypeEnum.LAP.value
            active_lap_mask = lap_mask & (segment_df['segment_number'] % 2 == 1)
            idle_lap_mask = lap_mask & (segment_df['segment_number'] % 2 == 0)
            active_count = active_lap_mask.sum()
            idle_count = idle_lap_mask.sum()

        if equal_counts:
            # 标准逻辑：活动分段时长和 = 移动时间
            moving_time = round(
                float(segment_df.loc[active_lap_mask, 'duration_seconds'].sum()), 2,
            )
        else:
            # 不等逻辑：空闲分段时长和 = 空闲时间，移动时间 = 总时长 - 空闲时间
            idle_time = round(
                float(segment_df.loc[idle_lap_mask, 'duration_seconds'].sum()), 2,
            )
            moving_time = round(swim_session['duration_seconds'] - idle_time, 2)

        session_data['moving_time'] = moving_time
        if equal_counts:
            session_data['rest_time'] = round(swim_session['duration_seconds'] - moving_time, 2)
        else:
            # 不等时 rest_time 直接用空闲分段时长和
            session_data['rest_time'] = idle_time
        for k in ("avg_swolf", "stroke_count", "stroke_distance_cm", "stroke_rate"):
            session_data[k] = 0
        if not swim_session['distance_meters']:
            session_data['avg_pace_seconds_per_100m'] = 0
        else:
            session_data['avg_pace_seconds_per_100m'] = get_avg_pace_per_100m(
                moving_time, swim_session['distance_meters'],
            )
        session_data['num_active_lengths'] = 0
        session_data['anomaly_fixed_status'][anomaly_flag]['session'] = True

        segment_df.loc[lap_mask,
            ['distance_meters', "avg_swolf", "stroke_count", "stroke_rate"]] = 0
        segment_df.loc[lap_mask, 'avg_pace_seconds_per_100m'] = 0.0
        segment_df.loc[lap_mask, 'swim_style'] = None
        segment_df.loc[idle_lap_mask, 'segment_type'] = SegmentTypeEnum.IDLE.value

        # 真实活动分段：数量相同时 = active_lap_mask；实际相等但多一个零时长 → 去掉最后一个
        if equal_counts and active_count > idle_count:
            real_active = active_lap_mask.copy()
            real_active_idx = segment_df[real_active].index
            segment_df.drop(real_active_idx[-1], inplace=True)
            del real_active[real_active_idx[-1]]
            active_len = idle_count
        else:
            real_active = active_lap_mask
            active_len = active_count
        segment_df.loc[real_active, 'swim_style'] = f"{swim_session['swim_style']}-无划臂"
        if active_len:
            active_indices = segment_df[real_active].index
            segment_distance = int((swim_session['distance_meters'] or 0) / active_len)
            if segment_distance > 0:
                segment_df.loc[real_active, 'distance_meters'] = segment_distance
                segment_df_duration = segment_df.loc[real_active, 'duration_seconds']
                segment_df.loc[real_active, 'avg_pace_seconds_per_100m'] = (
                    segment_df_duration / (segment_distance / 100)
                )

            # 不等时调整最后一个活动分段的时长
            if not equal_counts and active_len > 0:
                moving_time = session_data['moving_time']
                if len(active_indices) > 1:
                    prev_active_time = float(
                        segment_df.loc[active_indices[:-1], 'duration_seconds'].sum()
                    )
                else:
                    prev_active_time = 0.0
                last_duration = round(moving_time - prev_active_time, 2)
                if last_duration < 0:
                    last_duration = 0.0
                segment_df.at[active_indices[-1], 'duration_seconds'] = last_duration
                if segment_distance > 0:
                    segment_df.at[active_indices[-1], 'avg_pace_seconds_per_100m'] = (
                        last_duration / (segment_distance / 100)
                    )

            idle_len = idle_count
            # 当空闲分段数 idle_len == active_len 时，调整最后一个空闲分段时长
            if idle_len > 0 and idle_len == active_len:
                previous_idle = segment_df.loc[idle_lap_mask, 'duration_seconds'].iloc[:-1]
                last_idle = round(session_data['rest_time'] - float(previous_idle.sum()), 2)
                if last_idle < 0:
                    last_idle = 0.0
                last_active_endtime = segment_df.at[active_indices[-1], 'end_time']
                last_idle_index = segment_df[idle_lap_mask].index[-1]
                segment_df.at[last_idle_index, 'duration_seconds'] = last_idle
                # 还修正最后一个空闲分段开始时间
                segment_df.at[last_idle_index, 'start_time'] = last_active_endtime
                segment_df.at[last_idle_index, 'end_time'] = last_active_endtime + pd.Timedelta(
                    seconds=round(last_idle)
                )


        session_data['anomaly_fixed_status'][anomaly_flag]['segment'] = True

    return session_data, segment_df.replace({np.nan: None, pd.NaT: None}).to_dict(orient='records')


def determine_equal_no_stroke_counts(
    swim_session: dict,
    segment_df: pd.DataFrame,
    active_lap_mask,
    active_count: int,
    idle_count: int,
) -> tuple[bool, Optional[int]]:
    """判断无划臂 session 的活动/空闲分段是否实际数量相等。

    返回 (equal_counts, actual_group_from_remark)。

    当 active_count == idle_count → (True, actual_group)
    当 active_count == idle_count + 1 → 检测多出的活动分段是否为零时长：
       A) 从 remark 第一句提取实际分组数
       B) 有提取结果 → 对比
       C) 无提取结果 → 判断多出分段时长是否为零
    其他 → (False, None)
    """
    # ── 提取 remark 中的实际分组数 ──────────────────────────────
    actual_group = None
    remark = (swim_session.get('remark') or '').strip()
    if remark:
        first_sentence = remark.split('。')[0]
        interval_info = _extract_swim_interval_info(first_sentence)
        if interval_info is not None:
            actual_group = interval_info[0]  # 第一项为组数

    if active_count == idle_count:
        return True, actual_group
    if active_count != idle_count + 1:
        return False, actual_group

    # ── 多出一个活动分段，检测是否为虚假的零时长方段 ──────────────
    active_indices = segment_df[active_lap_mask].index
    extra_seg_duration = segment_df.at[active_indices[-1], 'duration_seconds'] or 0

    # A + B：尝试从 remark 提取实际分组数
    if actual_group is not None:
        if actual_group == idle_count or actual_group == active_count - 1:
            return True, actual_group
        return False, actual_group

    # C：无提取结果，判断多出的活动分段时长是否为零
    return extra_seg_duration == 0, actual_group


def _fix_anomaly_error_distance(swim_session: dict, swim_segment: list[dict], 
                                swim_events: list[dict], anomaly_flag: str) -> tuple[dict, list[dict]]:
    """
    处理“距离错误-数值不对”的异常情况：整体的划距和配速
    """
    if anomaly_flag != RawParseAnomalyFlags.DISTANCE_VALUE_WRONG.value:
        return swim_session, swim_segment
    
    session_data = swim_session.copy()
    segment_distance_sum = sum(seg.get('distance_meters', 0) for seg in swim_segment if seg.get('segment_type') == SegmentTypeEnum.BASIC.value)
    if segment_distance_sum > session_data['distance_meters']:
        session_data['distance_meters'] = segment_distance_sum
    session_data['avg_pace_seconds_per_100m'] = get_avg_pace_per_100m(
        session_data['moving_time'], session_data['distance_meters'])
    session_data['stroke_distance_cm'] = get_avg_stroke_distance_cm(
        session_data['distance_meters'], session_data['stroke_count'])
    session_data['anomaly_fixed_status'][anomaly_flag]['session'] = True
    session_data['anomaly_fixed_status'][anomaly_flag]['segment'] = True

    return session_data, swim_segment


def _fix_anomaly_distance_unknown(swim_session: dict, swim_segment: list[dict], 
                                swim_events: list[dict], anomaly_flag: str) -> tuple[dict, list[dict]]:
    """
    处理"距离错误-未知"的异常情况，此情况主要在同时存在FIT和JSON数据源，它们的距离不相等，表明FIT做了修正。
    但从数据上不能很明确是那一情况引发的距离异常（比如：在50池长错误与多拆单圈存在可能相同的特征）。
    但距离已给修正了，所以这里只处理会话数据的整体划距和配速修正，其它可能涉及到的会话和分段数据不做处理。
    同时会话和分段的修正状态都设置FALSE，表明还有需要处理的数据修正
    """
    if anomaly_flag != RawParseAnomalyFlags.DISTANCE_UNKNOWN.value:
        return swim_session, swim_segment
    
    session_data = swim_session.copy()
    session_data['avg_pace_seconds_per_100m'] = get_avg_pace_per_100m(
        session_data['moving_time'], session_data['distance_meters'])
    session_data['stroke_distance_cm'] = get_avg_stroke_distance_cm(
        session_data['distance_meters'], session_data['stroke_count'])
    session_data['anomaly_fixed_status'][anomaly_flag]['session'] = False
    session_data['anomaly_fixed_status'][anomaly_flag]['segment'] = False

    return session_data, swim_segment


def _fix_anomaly_split_merge(swim_session: dict, swim_segment: list[dict], 
                             swim_events: list[dict],anomaly_flag: str) -> tuple[dict, list[dict]]:
    """
    程序处理误拆圈导致距离错误，这里只处理会话的数据：整体的划距、SWOLF和配速
    而分段数据处理的逻辑比较复杂和多变，或者由智能体或者手动处理，但可以处理一些容易简单的错误，比如：
    1. 持续游情况下，只是出现一个多拆分的单圏：直接合并相邻的最小用时(或者swolf)的两个单圏
    2. 实际只有一个单圏，直接合并所有被拆分出来的池长单圏（segment_type==BASIC）
    """
    session_data = swim_session.copy()
    pool_length = int(swim_session['pool_length'].rstrip('m'))
    pool_length_nums = int(session_data['distance_meters'] / pool_length)
    session_data['avg_swolf'] = round((session_data['stroke_count'] + session_data['moving_time'])/pool_length_nums)
    session_data['avg_pace_seconds_per_100m'] = get_avg_pace_per_100m(
        session_data['moving_time'], session_data['distance_meters'])
    session_data['stroke_distance_cm'] = get_avg_stroke_distance_cm(
        session_data['distance_meters'], session_data['stroke_count'])
    session_data['num_active_lengths'] = pool_length_nums
    session_data['anomaly_fixed_status'][anomaly_flag]['session'] = True

    if merge_groups := _find_best_merge_candidates(session_data, swim_segment):
        segment_rows = swim_segment.copy()
        for group in merge_groups:
            merged_row = combine_segment_rows([segment_rows[i] for i in group])
            # 合并行替换组合的首行，再删除组合之后的行
            for i in group[-1:]:
                del segment_rows[i]
            # 合并行替换组合的首行
            segment_rows[group[0]]=merged_row
        # 重新对window_type=PoolLength的单圈做重新设置segment_number
        segment_df = pd.DataFrame(segment_rows)
        poollength_mask = segment_df['window_type']==RawSegmentWindowTypeEnum.POOL_LENGTH.value
        segment_df.loc[poollength_mask, 'segment_number'] = range(1, poollength_mask.sum()+1)
        session_data['anomaly_fixed_status'][anomaly_flag]['segment'] = True
        swim_segment = segment_df.replace({np.nan: None, pd.NaT: None}).to_dict(orient='records')

    return session_data, swim_segment


def _find_best_merge_candidates(swim_session: dict, swim_segment: list[dict]) -> list[tuple]:
    """
    找到最适合合并的单圏分段组合，返回它们的索引
    1. 原始的单圏数量比修正后的只多一个（说明是多拆分的单圏），这里的逻辑是找到相邻的两个单圏分段中，时长最小的两个分段进行合并
    2. 实际就只是一个单圏，直接合并所有被拆分出来的池长单圏

    注：
    - 这两个最小时长要求满足以下条件
        1. 必须是相邻的两个”基本“分段
        2. 这两个相邻”基本“分段，也必须是同一泳姿
    - 要求是非无划臂的活动，并且不存在休息时间异常的情况

    Args:
        swim_session (dict): 游泳会话数据，此处数据是已经修正过的，包含了正确的划距、SWOLF和配速等信息
        swim_segment (list[dict]): 游泳分段数据

    Returns:
        list[tuple]: 最适合合并的多个单圏分段的索引列表，格式为 [(index1, index2), ...]。如果没有找到合适的分段，则返回空列表。
    """
    not_allowed = (swim_session['training_flag'] in (RawParseTrainingFlags.NO_STROKE.value) 
                   or RawParseAnomalyFlags.REST_TIME_ERROR.value in swim_session['anomaly_flags'])
    if not_allowed:
        return []
    
    num_active_lengths = int(swim_session['num_active_lengths'])
    segment_df = pd.DataFrame(swim_segment)
    # 筛选基本分段，用于后续条件判断
    basic_mask = segment_df['segment_type']==SegmentTypeEnum.BASIC.value
    basic_segments = segment_df[basic_mask]
    num_basic_segments = basic_mask.sum()
    if num_basic_segments < 2:
        return []
    
    if num_active_lengths == 1:
        # 实际只有一个单圏，直接合并所有被拆分出来的池长单圏
        return [tuple(i for i in basic_segments.index)]
    
    if num_basic_segments - num_active_lengths > 1:
        return []

    # 直接在 segment_df 上构造相邻对（保持原始顺序）
    # 创建下一行的副本
    shifted = segment_df.shift(-1)
    # 标记哪些行与其下一行都是“基本”且泳姿相同
    both_basic = (segment_df['segment_type'] == '基本') & (shifted['segment_type'] == '基本')
    same_style = (segment_df['swim_style'] == shifted['swim_style'])
    valid_pairs = both_basic & same_style

    if not valid_pairs.any():
        return []

    # 计算这些有效对的 swolf 之和
    duration_sum = segment_df['duration_seconds'] + shifted['duration_seconds']
    duration_sum[~valid_pairs] = float('nan')

    # 找到 swolf 和最小的那对
    min_idx = duration_sum.idxmin()
    # 注意：shifted 的索引与 segment_df 对齐，所以下一行的索引是 min_idx + 1（在 segment_df 中连续）
    next_idx = segment_df.index[segment_df.index.get_loc(min_idx) + 1]
    return [(min_idx, next_idx)]


def combine_segment_rows(rows: list[dict]) -> dict:
    """
    合并多个分段数据行，计算合并后的指标。
    距离不变，SWOLF直接加，时间直接加，平均心率加权加，划频要重算。
     - SWOLF直接加，时间直接加，平均心率加权加，划频要重算。
     - 分段用时 = 各分段用时之和
     - 分段划频 = ((分段总SWOLF/分段总用时) -1) x 60
     - 合并后的SWOLF = 各段SWOLF之和
     - 平均心率（时间加权）= ∑(各段心率x各段用时) / ∑(各段用时)
     - 配速 = (∑(各段时间) / 单圈距离) × 100
    """
    rows = sorted(rows, key=lambda r: r.get("start_time") or r.get("segment_number"))
    first = rows[0]
    last = rows[-1]

    # ----- 简单求和 -----
    total_duration = sum(r.get("duration_seconds") or 0 for r in rows)
    calories_burned= sum(r.get("calories_burned") or 0 for r in rows)
    stroke_count   = sum(r.get("stroke_count") or 0 for r in rows)
    avg_swolf = round(total_duration+stroke_count)

    # ----- 极值 -----
    max_heart_rate = max(
        (r["max_heart_rate"] for r in rows if r.get("max_heart_rate") is not None),
        default=None
    )
    min_heart_rate = min(
        (r["min_heart_rate"] for r in rows if r.get("min_heart_rate") is not None),
        default=None
    )

    # ----- 距离（取最大值，符合原逻辑）-----
    merged_distance = max(
        (r.get("distance_meters") or 0 for r in rows),
        default=0
    )

    # ----- 第一个非空值（水温和泳姿）-----
    water_temperature_c = next(
        (r["water_temperature_c"] for r in rows if r.get("water_temperature_c") is not None),
        None
    )
    swim_style = next(
        (r["swim_style"] for r in rows if r.get("swim_style") is not None),
        None
    )

    # ----- 合并集合（仍用循环，避免多次创建临时set）/ 取平均心率的数据 -----
    file_id = set()
    source_type = set()
    heart_rates = []
    durations = []
    for r in rows:
        file_id.update(r.get("file_id", []))
        source_type.update(r.get("source_type", []))
        if r.get("avg_heart_rate") is not None:
            heart_rates.append(r.get("avg_heart_rate"))
            durations.append(r.get("duration_seconds"))

    # ----- 构造返回字典 -----
    total_duration = round(total_duration, 2)

    merged = {
        "session_id": first["session_id"],
        "file_id": list(file_id),
        "source_type": list(source_type),
        "window_type": RawSegmentWindowTypeEnum.POOL_LENGTH.value,
        "segment_type": SegmentTypeEnum.BASIC.value,
        "start_time": first.get("start_time"),
        "end_time": last.get("end_time"),
        "record_date": first.get("record_date"),
        "segment_number": first.get("segment_number"),
        "swim_style": swim_style,
        "distance_meters": merged_distance,
        "duration_seconds": total_duration,
        "avg_pace_seconds_per_100m": get_avg_pace_per_100m(total_duration, merged_distance) or 0,
        "avg_swolf": avg_swolf,
        "avg_heart_rate": None,
        "max_heart_rate": max_heart_rate,
        "min_heart_rate": min_heart_rate,
        "calories_burned": calories_burned,
        "stroke_rate": get_avg_stroke_rate(stroke_count, total_duration) or 0,
        "stroke_count": stroke_count,
        "water_temperature_c": water_temperature_c,
    }

    if heart_rates and durations:
        merged["avg_heart_rate"] = get_weighted_avg_heart_rate(heart_rates, durations)

    return merged


def _fix_anomaly_miss_active_length(swim_session: dict, swim_segment: list[dict], 
                                    swim_events: list[dict],anomaly_flag: str) -> tuple[dict, list[dict]]:
    """
    处理丢失某个池长单圈的异常情况，这个情况主要是FIT 文件丢失了某个池长单圈的记录，正常做合并后就会自动处理了，这里不会做任何修改，这是检查，修改状态
    """
    session_data = swim_session.copy()
    #segment_df = pd.DataFrame(swim_segment)
    #segment_length_nums = len(segment_df[segment_df['segment_type']==SegmentTypeEnum.BASIC.value])
    session_data['anomaly_fixed_status'][anomaly_flag]['segment'] = True
    session_data['anomaly_fixed_status'][anomaly_flag]['session'] = True

    return session_data, swim_segment


def _fix_anomaly_pool_length_wrong(swim_session: dict, swim_segment: list[dict], 
                                   swim_events: list[dict],anomaly_flag: str) -> tuple[dict, list[dict]]:
    """
    处理池长错误，这里只处理会话的数据：整体和单圈的距离，从而引致配速和划距错误
    这个错误识别只有在FIT文件中才可识别，因为FIT才会保存在APP更正的距离。而解析结果合并是处理FIT的距离，所以合并后距离已是修正了。
    这里才做多一次判断，真是池长错误（修正距离/错误池长的数量是要大于或者小于基本类型的分段数量，最大是2倍，也可能是分段被多拆分的错误）
    """
    session_data = swim_session.copy()
    if anomaly_flag != RawParseAnomalyFlags.POOL_LENGTH_WRONG.value:
        return session_data, swim_segment
    
    pool_length = int(swim_session['pool_length'].rstrip('m'))
    fixed_pool_length = {
        25: 50,
        50: 25,
    }
    length_map = {  
        25: PoolLengthEnum.POOL_25M.value,
        50: PoolLengthEnum.POOL_50M.value,
    }
    pool_length_nums = int(session_data['distance_meters'] / pool_length)
    segment_df = pd.DataFrame(swim_segment)
    segment_df = segment_df.replace({np.nan: None, pd.NaT: None})
    basic_mask = segment_df['segment_type']==SegmentTypeEnum.BASIC.value
    base_segment_df = segment_df[basic_mask]
    segment_length_nums = len(base_segment_df)
    if pool_length_nums != segment_length_nums:
        diff_nums_rate = pool_length_nums / segment_length_nums  # 数量比（0.5 or 2.0，用于判断是否还存在错误分圏的情况
        new_anomaly_flag = None
        if diff_nums_rate != 2.0 and diff_nums_rate != 0.5:
            new_anomaly_flag = RawParseAnomalyFlags.SPLIT_MERGE.value
            session_data['anomaly_flags'] = _merge({1: {'flags': session_data['anomaly_flags']}, 2: {'flags': new_anomaly_flag}}, 'flags')
            session_data['anomaly_fixed_status'] = _merge_anomaly_fixed_status({
                RawFileTypeEnum.FIT.value: {'anomaly_fixed_status': session_data['anomaly_fixed_status']},
                RawFileTypeEnum.JSON.value: {'anomaly_fixed_status': {
                    new_anomaly_flag: {
                        'session': False,
                        'segment': False
                    }
                }},
            }, 'anomaly_fixed_status')

        fixed_length = fixed_pool_length.get(pool_length, pool_length)
        session_data['pool_length'] = length_map.get(fixed_length)
        session_data['avg_pace_seconds_per_100m'] = get_avg_pace_per_100m(
            session_data['moving_time'], session_data['distance_meters'])
        session_data['stroke_distance_cm'] = get_avg_stroke_distance_cm(
            session_data['distance_meters'], session_data['stroke_count'])
        if new_anomaly_flag:
            fixed_length_nums = int(session_data['distance_meters'] / fixed_length)
            session_data['avg_swolf'] = get_avg_swolf(session_data['stroke_count'],
                                                      session_data['moving_time'],
                                                      fixed_length_nums)
            session_data['anomaly_fixed_status'][new_anomaly_flag]['session'] = True

        session_data['anomaly_fixed_status'][anomaly_flag]['session'] = True

        segment_df.loc[basic_mask, 'distance_meters'] = fixed_length
        segment_df.loc[basic_mask, 'avg_pace_seconds_per_100m'] = base_segment_df['duration_seconds'] / (fixed_length / 100)
        session_data['anomaly_fixed_status'][anomaly_flag]['segment'] = True

    return session_data, segment_df.to_dict(orient='records')

    
def _fix_anomaly_stroke_mismatch(swim_session: dict, swim_segment: list[dict], 
                                 swim_events: list[dict], anomaly_flag: str) -> tuple[dict, list[dict]]:
    """
    处理泳姿识别有误，只会处理分段中基本类型的分段数据，以及非混合类型的泳姿（蝶泳、蛙泳、仰泳和自由泳）
    而涉及混合泳的情况比较复杂，由大模型或人工处理
    由于FIT文件有事后人工的备注信息可以识别真实反馈泳姿，所以FIT的泳姿准确性高。
    而合并时就是取FIT的泳姿信息，所以泳姿识别错误时，在FIT中就已更正会话里的泳姿，这里的泳姿都是对的，可以直接使用会话泳姿替代分段的泳姿
    """
    session_data = swim_session.copy()
    segment_df = pd.DataFrame(swim_segment)
    segment_df = segment_df.replace({np.nan: None, pd.NaT: None})
    swim_style = session_data.get('swim_style')
    if swim_style and swim_style != '混合泳':
        basic_mask = (segment_df['segment_type']==SegmentTypeEnum.BASIC.value) | (segment_df['segment_type']==SegmentTypeEnum.MANUAL.value)
        segment_df.loc[basic_mask, 'swim_style'] = swim_style
        session_data['anomaly_fixed_status'][anomaly_flag]['segment'] = True

    return session_data, segment_df.to_dict(orient='records')


def _fix_anomaly_rest_time_wrong(swim_session: dict, swim_segment: list[dict],
                                 swim_event: list[dict],
                                 anomaly_flag: str) -> tuple[dict, list[dict]]:
    """
    处理休息时间错误，休息时间错误主要都是在持续游记录才会出现，需要修正地方包括会话数据和池长单圈数据，包括：
    - 会话数据：移动时间、休息时间、划频、配速、SWOLF
    - 池长单圈数据：单圏时长、单圏配速、划频、SWOLF、划水次数和心率。

    这里只对简单情况的分段做处理，直接读取验证函数（_validate_anomaly_rest_time）产出的 adjust_info 执行修正。
    仅处理 merge_groups 中定义的简单合并（首/尾空闲合并到相邻基本分段，以及只有一个中间空闲合并到相邻基本分段）。

    其他复杂情况这里不做处理，交给大模型或人工处理。
    注意：
    - 分段的总划水次数不大于会话记录的划水次数。
    - 虽然间隔练习也有可能出现休息时间异常的情况（每个间隔中出现），但处理比较复杂，验证程序是没有处理的，所以这里不做处理。
    """
    session_data = swim_session.copy()
    if anomaly_flag != RawParseAnomalyFlags.REST_TIME_ERROR.value:
        return session_data, swim_segment

    anomaly_fixed_status = session_data.get('anomaly_fixed_status') or {}
    if anomaly_flag not in anomaly_fixed_status:
        return session_data, swim_segment

    adjust_info = anomaly_fixed_status[anomaly_flag].get('adjust_info')
    if not adjust_info:
        return session_data, swim_segment

    not_idle_time = adjust_info.get('total_adjust_seconds', 0.0)
    if not_idle_time <= 0:
        return session_data, swim_segment

    # ---- 更新会话指标 ----
    pool_length_nums = int(session_data['num_active_lengths'])
    duration_seconds = session_data['duration_seconds']
    moving_time_raw = round(session_data['moving_time'] + not_idle_time, 2)
    session_data['moving_time'] = moving_time_raw if moving_time_raw <= duration_seconds else duration_seconds
    session_data['rest_time'] = round(duration_seconds - session_data['moving_time'], 2)
    session_data['avg_pace_seconds_per_100m'] = get_avg_pace_per_100m(
        session_data['moving_time'], session_data['distance_meters'])
    session_data['stroke_rate'] = get_avg_stroke_rate(
        session_data['stroke_count'], session_data['moving_time'])
    session_data['avg_swolf'] = get_avg_swolf(
        session_data['stroke_count'], session_data['moving_time'], pool_length_nums)
    session_data['anomaly_fixed_status'][anomaly_flag]['session'] = True

    # ---- 分段合并 ----
    merge_groups = adjust_info.get('merge_groups', [])
    if not merge_groups:
        return session_data, swim_segment

    # 定义 position 的优先级映射
    priority = {'head': 0, 'middle': 1, 'tail': 2}
    sorted_groups = sorted(merge_groups, key=lambda g: priority.get(g['position'], 99))

    segments_df = pd.DataFrame(swim_segment)
    segments_df = segments_df.replace({np.nan: None, pd.NaT: None})
    segments_df['start_time'] = pd.to_datetime(segments_df['start_time'])
    segments_df['end_time'] = pd.to_datetime(segments_df['end_time'])
    segments_df['record_date'] = pd.to_datetime(segments_df['record_date'])
    # 先取池长分段
    poollength_seg_mask = (segments_df['window_type']==RawSegmentWindowTypeEnum.POOL_LENGTH.value)
    poollength_seg_df = segments_df[poollength_seg_mask].reset_index(drop=True)
    segment_fixed_status = True
    merged_segments = []
    merged_indexes = set()
    # 处理合并分段
    _idx_offset = 0 # 索引偏移量
    # 当出现合并，然后还存在人工处理的情况，需要更新索引信息
    _ajust_info = {
        'total_adjust_seconds': not_idle_time,
        'merge_groups': []
    }
    for group in sorted_groups:
        _position = group.get('position')
        need_human_merge = group['need_human_merge']
        indexes = group.get('index_groups')
        # 扁平列表 → 嵌套列表（单组合并）
        if indexes and all([isinstance(m, (int, str)) for m in indexes]):
            _l = indexes.copy()
            indexes.clear()
            indexes.extend([_l])
        if need_human_merge:
            _ajust_info['merge_groups'].append({
                'position': _position,
                'need_human_merge': need_human_merge,
                'index_groups': [[(i - _idx_offset) if i>=_idx_offset else 0 for i in idx] for idx in indexes]
            })
            segment_fixed_status = False
            continue
        
        for index_group in indexes:
            if _position != 'tail':
                # 更新索引偏移量，以指向正确的分段列表
                _idx_offset += len(index_group) - 1
            merged_indexes.update(index_group)
            rows = poollength_seg_df.loc[index_group].to_dict(orient='records')
            merged_segments.append(combine_segment_rows(rows))
        _ajust_info['merge_groups'].append({
                        'position': _position,
                        'need_human_merge': need_human_merge
                    })
    # 重新组合池长分段，并重新排序
    segments = swim_segment.copy()
    if merged_segments:
        new_poollength_seg_df = pd.concat([poollength_seg_df.drop(merged_indexes),
                                            pd.DataFrame(merged_segments)])
        new_poollength_seg_df = new_poollength_seg_df.sort_values(by=['end_time']).reset_index(drop=True)
        new_poollength_seg_df['segment_number'] = range(1, len(new_poollength_seg_df) + 1)
        non_poollength_df = segments_df[~poollength_seg_mask]
        final_segments_df = pd.concat([new_poollength_seg_df, non_poollength_df], ignore_index=True)
        final_segments_df = final_segments_df.replace({np.nan: None, pd.NaT: None})
        segments = final_segments_df.to_dict(orient='records')
    session_data['anomaly_fixed_status'][anomaly_flag]['segment'] = segment_fixed_status
    session_data['anomaly_fixed_status'][anomaly_flag]['adjust_info'] = _ajust_info

    return session_data, segments


def _extract_swim_training_style_feeling(remark: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """
    获取泳姿和感觉，根据fit文件备注字段信息(格式：训练内容[[。数据异常情况]。个人感觉])提取，规则：
    1. 针对remark字段，通过正则把信息分段，分隔字符为："；"或者"。"
    2. 在第一个分段，也可以识别练习标签：持续、热身、放松、打腿、单臂分解和基础技术训练
    3. 泳姿信息从第一个分段提取
    4. 个人感觉从最后一个分段提取，前提是存在2个或以上分段
   

    Args:
        remark: 备注字段信息

    Returns:
        tuple[Optional[str], Optional[str], Optional[str]]: 训练标识、泳姿、个人感觉
    """
    training_flag, swim_style, feeling = None, None, None
    if remark:
        sections = re.split(r'[；。]', remark.rstrip('；。'))
        first_section = sections[0]
        training_flag = _extract_training_flag(first_section)
        swim_style = _extract_swim_style(first_section)
        len_sections = len(sections)
        if len_sections == 2:
            is_data_anomaly = False
            for key_word in ["数据异常", "时间异常", "距离异常", "无划臂数据异常"]:
                is_data_anomaly = ( is_data_anomaly or (key_word in sections[1]) )
            if not is_data_anomaly:
                feeling = sections[1]
        elif len_sections > 2:
            feeling = sections[-1]
        
    return training_flag, swim_style, feeling


def _extract_training_flag(remark: str) -> Optional[str]:
    """
    获取训练标识
    """
    training_flag_map = {
        "持续游": RawParseTrainingFlags.CONTINUOUS.value,
        "持续": RawParseTrainingFlags.CONTINUOUS.value,
        "热身": RawParseTrainingFlags.WARM_UP.value,
        "放松": RawParseTrainingFlags.COOL_DOWN.value,
        "基础技术训练": RawParseTrainingFlags.NO_STROKE.value,
        "基础技术练习": RawParseTrainingFlags.NO_STROKE.value,
        "基础技术": RawParseTrainingFlags.NO_STROKE.value,
        "基础训练": RawParseTrainingFlags.NO_STROKE.value,
        "基础练习": RawParseTrainingFlags.NO_STROKE.value,
        "打腿": RawParseTrainingFlags.NO_STROKE.value,
        "单臂分解": RawParseTrainingFlags.NO_STROKE.value,
        "间歇练习": RawParseTrainingFlags.REPETITION.value,
        "技术配合游": RawParseTrainingFlags.REPETITION.value,
    }
    for key, value in training_flag_map.items():
        if key in remark:
            return value
    return None


def _extract_swim_style(remark: str) -> Optional[str]:
    """
    获取泳姿
    """
    mixed_styles = {
        "混合泳": "混合泳",
        "混合": "混合泳",
        "组合泳": "混合泳",
        "组合": "混合泳", 
        "反蛙泳": "反蛙泳",
    }
    for word, val in mixed_styles.items():
        if word in remark:
            return val
    
    single_styles = {
        "自由泳": "自由泳",
        "蛙泳": "蛙泳",
        "蝶泳": "蝶泳",
        "背泳": "仰泳",
        "仰泳": "仰泳",
        "蝶": "蝶泳",
        "仰": "仰泳",
        "蛙": "蛙泳", 
        "自": "自由泳" 
    }
    styles = set()
    for word, val in single_styles.items():
        if word in remark:
            styles.add(val)
    len_styles = len(styles)
    if len_styles == 1:
        return styles.pop()
    elif len_styles > 1:
        return "混合泳"
        
    return None


def _extract_anomaly_flags(remark: str) -> Optional[set[str]]:
    """
    获取异常标识
    """
    anomaly_flag_map = {
        "休息时间异常": RawParseAnomalyFlags.REST_TIME_ERROR.value,
        "休息时间错误": RawParseAnomalyFlags.REST_TIME_ERROR.value,
        "池长设置错误": RawParseAnomalyFlags.POOL_LENGTH_WRONG.value,
        "泳池长度异常": RawParseAnomalyFlags.POOL_LENGTH_WRONG.value,
        "误拆单圈错误": RawParseAnomalyFlags.DISTANCE_SPLIT_MERGE.value,
        "多拆单圈距离错误": RawParseAnomalyFlags.DISTANCE_SPLIT_MERGE.value,
        "多拆单圈数据异常": RawParseAnomalyFlags.DISTANCE_SPLIT_MERGE.value,
        "距离错误-多拆单圈": RawParseAnomalyFlags.DISTANCE_SPLIT_MERGE.value,
        "距离数值错误": RawParseAnomalyFlags.DISTANCE_VALUE_WRONG.value,
        "距离错误-数值不对": RawParseAnomalyFlags.DISTANCE_VALUE_WRONG.value,
        "无划臂数据异常": RawParseAnomalyFlags.NO_STROKE.value,
    }
    anomaly_flags = set()
    if not remark:
        return None
    for key, value in anomaly_flag_map.items():
        if key in remark:
            anomaly_flags.add(value)
    
    return anomaly_flags or None


def _extract_swim_interval_info(text):
    """
    从游泳训练字符串中提取：第一个数字（组数）、第二个数字（距离/时间）及可选单位（米/秒）。
    
    参数:
        text (str): 输入字符串，例如 "2×50米单臂分解"
        
    返回:
        tuple: (组数(int), 数值(int), 单位(str or None))
        若未匹配到合法模式，返回 None
    """
    pattern = r'([1-9]{1,})\s*[x×]\s*(\d+)([米秒])?'
    match = re.search(pattern, text)
    if not match:
        return None
    num1 = int(match.group(1))
    num2 = int(match.group(2))
    unit = match.group(3)  # 可能是 None、'米' 或 '秒'
    return (num1, num2, unit)


def _validate_anomaly_rest_time(swim_session: Dict[str, Any], 
                           swim_segments: List[Dict[str, Any]],
                           swim_events: List[Dict[str, Any]]
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """
    在双数据源情况下，做休息时间异常的排查
    1. 必须是持续游（training_flag 为 持续游 / 热身活动 / 放松活动）
    2. 池长分段数据中，排除首尾“空闲”分段，在“基本”分段之间存在“空闲”分段
    3. 首尾空闲分段，也可能出现这异常，而当前了解到的都是首空闲分段，所以这里只处理首空闲分段
       （通过 event_data 验证首空闲分段是否由多个空闲事件合并而成）
    4. 尾空闲分段异常：最后一个空闲分段内存在 >= N 次 swimming stroke 事件（N 通过环境变量配置）

    注意：
    - 总分段划数不大于会话记录中的划数
    - 虽然间隔练习也有可能出现休息时间异常的情况（每个间隔中出现），但处理比较复杂，这就不去处理，交由人工处理
    - 但是间歇练习的首尾休息时间异常是可以处理的，判断首/最后划水时间节点，来做首尾休息时间异常的识别（持续游也是一样）
    输出：
        - 在 swim_session['anomaly_fixed_status']['休息时间错误'] 中嵌入 adjust_info
          adjust_info = {
              'total_adjust_seconds': 0.0,  # 调整总空闲秒数
              'merge_groups': [
                  {
                      'position': 'head' | 'middle' | 'tail',
                      'index_groups': [#0, #1] or [[#2, #3], [#4, #5]],  # 要合并的分段索引组合，池长分段索引从 0 开始（而segment_number是按1开始）
                                                                        # [#0]，表示需要人工找出合并到的基本单圈
                      'need_human_merge': false,   # 是否需要人工合并，False 表示自动合并，True 表示需要人工合并
                  }
              ]
          }
    """
    source_type = swim_session.get('source_type')
    if source_type and len(source_type) < 2:
        logger.warning(
            "[%s] Validate anomaly data skipped: session_id=%s don't have multiple source types: %s",
            generate_error_id(), swim_session.get('session_id'), source_type,
        )
        return swim_session, swim_segments

    training_flag = swim_session.get('training_flag')
    if training_flag not in [
        RawParseTrainingFlags.CONTINUOUS.value,
        RawParseTrainingFlags.WARM_UP.value,
        RawParseTrainingFlags.COOL_DOWN.value,
        RawParseTrainingFlags.REPETITION.value,
    ]:
        logger.warning(
            "[%s] Validate anomaly rest_time skipped: session_id=%s training_flag=%s not in [持续游, 热身活动, 放松活动, 间歇练习]",
            generate_error_id(), swim_session.get('session_id'), training_flag
        )
        return swim_session, swim_segments
    
    segments_df = pd.DataFrame(swim_segments)
    segments_df['start_time'] = pd.to_datetime(segments_df['start_time'])
    segments_df['end_time'] = pd.to_datetime(segments_df['end_time'])
    segments_df['record_date'] = pd.to_datetime(segments_df['record_date'])
    # 先取池长分段
    poollength_seg_mask = (segments_df['window_type']==RawSegmentWindowTypeEnum.POOL_LENGTH.value)
    poollength_seg_df = segments_df[poollength_seg_mask].reset_index(drop=True)
    if len(poollength_seg_df) <= 1:
        # 池长分段小于2个，则不可能存在休息异常，则不需要处理”
        return swim_session, swim_segments
    
    # 取出所有的空闲分段
    idle_mask = poollength_seg_df['segment_type'] == SegmentTypeEnum.IDLE.value
    idle_indices = poollength_seg_df.index[idle_mask].tolist()
    if not idle_indices:
        return swim_session, swim_segments
    
    # ---- 初始化异常标记和修正信息 ----
    anomaly_flags = set(swim_session.get('anomaly_flags') or [])
    anomaly_fixed_status = swim_session.get('anomaly_fixed_status') or {}
    adjust_info = {
        'total_adjust_seconds': 0.0,
        'merge_groups': []  # 列表，元素为 dict 有可能需要修正合并的分段信息
    }
    has_anomaly = False
    session_data = swim_session.copy()
    segments_data = swim_segments.copy()

    # 先去处理条件3 和 条件4，在处理3时有可能会改变池长分段数，要求swim_events 存在事件数据
    if swim_events:
        events_df = pd.DataFrame(swim_events)
        events_df['event_timestamp'] = pd.to_datetime(events_df['event_timestamp']) 
        events_df = events_df.sort_values(by=['event_timestamp']).reset_index(drop=True)
        middle_indices_start_at = 0
        middle_indices_end_at = len(idle_indices)
        middle_merge_candidate = poollength_seg_df[EnvRestTimeConfig.MIDDLE_IDLE_BASIC_DIFF_FIELD]

        # ---- 条件3：开始空闲异常 ----
        first_idle_idx = idle_indices[0]
        if first_idle_idx == poollength_seg_df.index[0]:
            middle_indices_start_at = 1
            old_first_idle_row = poollength_seg_df.loc[first_idle_idx]
            stroke_count, first_idle_stroke_timestamp = _count_event_strokes(events_df, 
                                                                            old_first_idle_row['start_time'], 
                                                                            old_first_idle_row['end_time'], 
                                                                            False, True)
            if stroke_count >= EnvRestTimeConfig.HEAD_IDLE_STROKE_LIMIT:
                # 提升首空闲为休息异常的判断节点：存在划数
                # 拆分原空闲池长分段，只需要拆分为两个新空闲分段就可以
                lap_start_mask = (events_df['event_name'] == 'lap') & (events_df['event_type'] == 'start')
                event_start_time = events_df.loc[lap_start_mask, 'event_timestamp'].iloc[0]
                new_first_idle_duration = round((first_idle_stroke_timestamp - event_start_time).total_seconds(),1)
                if new_first_idle_duration <= 0 or new_first_idle_duration >= EnvRestTimeConfig.HEAD_IDLE_DURATION_THRESHOLD:
                    index_groups = [poollength_seg_df.index[0], poollength_seg_df.index[1]]
                    # 安全起见，只有不存在多拆单圈错误才允许合并，由于案例20260805101200出现首空闲其实是独立单圈的情况
                    # 否则，给出组合信息，等待人工处理
                    need_human_merge = (RawParseAnomalyFlags.SPLIT_MERGE.value in anomaly_flags)
                    adjust_info['merge_groups'].append({'position': 'head',
                                                        'index_groups': index_groups,
                                                        'need_human_merge': need_human_merge})
                    adjust_info['total_adjust_seconds'] += float(old_first_idle_row['duration_seconds'])
                    if not need_human_merge:
                        middle_merge_candidate[poollength_seg_df.index[1]] = middle_merge_candidate.loc[index_groups].sum()
                    anomaly_flags.add(RawParseAnomalyFlags.REST_TIME_ERROR.value)
                    has_anomaly = True
                else:
                    new_first_idle_row = {
                        'session_id': old_first_idle_row['session_id'],
                        'record_date': old_first_idle_row['record_date'],
                        'file_id': old_first_idle_row['file_id'],
                        'source_type': old_first_idle_row['source_type'],
                        'duration_seconds': new_first_idle_duration,
                        'distance_meters': old_first_idle_row['distance_meters'],
                        'start_time': old_first_idle_row['start_time'],
                        'end_time': first_idle_stroke_timestamp.floor('s'),
                        'segment_type': SegmentTypeEnum.IDLE.value,
                        'window_type': RawSegmentWindowTypeEnum.POOL_LENGTH.value,
                    }
                    tail_seconds = round(float(old_first_idle_row['duration_seconds'] - new_first_idle_duration),1)
                    if tail_seconds < 0:
                        tail_seconds = 0
                    # 取合并后的分段在event中的stroke数据，再计算出空闲分段要补充的划数
                    # 不直接使用stroke_count，因为担心基本分段有可能会在多出一个从空闲中取得的划数
                    end_time = new_first_idle_row['end_time']
                    poollength_seg_df.loc[first_idle_idx, 'start_time'] = end_time
                    poollength_seg_df.loc[first_idle_idx, 'stroke_count'] = stroke_count
                    poollength_seg_df.loc[first_idle_idx, 'duration_seconds'] = tail_seconds
                    poollength_seg_df.loc[first_idle_idx, 'avg_swolf'] = round(stroke_count + tail_seconds)
                    # 合并池长分段，并重置排序
                    poollength_seg_df = pd.concat([pd.DataFrame(new_first_idle_row), poollength_seg_df])
                    poollength_seg_df = poollength_seg_df.sort_values(by=['end_time']).reset_index(drop=True)
                    poollength_seg_df['segment_number'] = range(1, len(poollength_seg_df)+1)
                    middle_merge_candidate = poollength_seg_df[EnvRestTimeConfig.MIDDLE_IDLE_BASIC_DIFF_FIELD]
                    idle_mask = poollength_seg_df['segment_type'] == SegmentTypeEnum.IDLE.value
                    idle_indices = poollength_seg_df.index[idle_mask].tolist()
                    middle_indices_start_at = 2
                    middle_indices_end_at = len(idle_indices)
                    index_groups = [poollength_seg_df.index[1], poollength_seg_df.index[2]]
                    # 安全起见，只有不存在多拆单圈错误才允许合并，由于案例20260805101200出现首空闲其实是独立单圈的情况
                    # 否则，给出组合信息，等待人工处理
                    need_human_merge = (RawParseAnomalyFlags.SPLIT_MERGE.value in anomaly_flags)
                    adjust_info['merge_groups'].append({'position': 'head',
                                                        'index_groups': index_groups,
                                                        'need_human_merge': need_human_merge})
                    adjust_info['total_adjust_seconds'] += tail_seconds
                    if not need_human_merge:
                        middle_merge_candidate[poollength_seg_df.index[2]] = middle_merge_candidate.loc[index_groups].sum()
                    anomaly_flags.add(RawParseAnomalyFlags.REST_TIME_ERROR.value)
                    has_anomaly = True
            elif old_first_idle_row['duration_seconds'] >= EnvRestTimeConfig.HEAD_IDLE_DURATION_THRESHOLD:
                index_groups = [poollength_seg_df.index[0], poollength_seg_df.index[1]]
                # 安全起见，只有不存在多拆单圈错误才允许合并，由于案例20260805101200出现首空闲其实是独立单圈的情况
                # 否则，给出组合信息，等待人工处理
                need_human_merge = (RawParseAnomalyFlags.SPLIT_MERGE.value in anomaly_flags)
                adjust_info['merge_groups'].append({'position': 'head',
                                                    'index_groups': index_groups,
                                                    'need_human_merge': need_human_merge})
                adjust_info['total_adjust_seconds'] += float(old_first_idle_row['duration_seconds'])
                if not need_human_merge:
                    middle_merge_candidate[poollength_seg_df.index[1]] = middle_merge_candidate.loc[index_groups].sum()
                anomaly_flags.add(RawParseAnomalyFlags.REST_TIME_ERROR.value)
                has_anomaly = True

        # ---- 条件4：尾空闲异常 ----
        last_idle_idx = idle_indices[-1]
        if last_idle_idx == poollength_seg_df.index[-1]:
            middle_indices_end_at = -1
            last_idle_row = poollength_seg_df.loc[last_idle_idx]
            stroke_count, _ = _count_event_strokes(events_df, last_idle_row['start_time'],
                                                last_idle_row['end_time'], True)
            # 尾空闲 stroke 数量阈值，可通过环境变量配置，默认 3
            if stroke_count >= EnvRestTimeConfig.TAIL_IDLE_STROKE_LIMIT:
                # 原分段数据不会出现连续的空闲分段，所以尾2的分段是基本分段，合并都是对相邻分段操作
                tail_seconds = float(last_idle_row['duration_seconds'])
                last_basic_idx = poollength_seg_df.index[-2]
                poollength_seg_df.loc[last_idle_idx, 'stroke_count'] = stroke_count
                poollength_seg_df.loc[last_idle_idx, 'avg_swolf'] = round(stroke_count + tail_seconds)
                index_groups = [last_basic_idx, last_idle_idx]
                # 安全起见，只有不存在多拆单圈错误才允许合并，由于案例20260805101200出现首空闲其实是独立单圈的情况
                # 否则，给出组合信息，等待人工处理
                need_human_merge = (RawParseAnomalyFlags.SPLIT_MERGE.value in anomaly_flags)
                adjust_info['merge_groups'].append({'position': 'tail',
                                                    'index_groups': index_groups,
                                                    'need_human_merge': need_human_merge})
                adjust_info['total_adjust_seconds'] += tail_seconds
                if not need_human_merge:
                    middle_merge_candidate[last_basic_idx] = middle_merge_candidate.loc[index_groups].sum()
                anomaly_flags.add(RawParseAnomalyFlags.REST_TIME_ERROR.value)
                has_anomaly = True

        # ---- 条件2：中间空闲异常 （只接受持续游的活动）----
        if training_flag in (RawParseTrainingFlags.CONTINUOUS.value, 
                                RawParseTrainingFlags.WARM_UP.value,
                                RawParseTrainingFlags.COOL_DOWN.value):
            if middle_indices := idle_indices[middle_indices_start_at:middle_indices_end_at]:
                middle_seconds = round(float(poollength_seg_df.loc[middle_indices, 'duration_seconds'].sum()), 1)
                index_groups = []
                need_human_merge = True
                len_mid_idx = 0
                for mid_idx in middle_indices:
                    index_groups.append([mid_idx])  # 只有空闲分段，需要人工查找要合并的基本分段
                    mid_idle_row = poollength_seg_df.loc[mid_idx]
                    mid_stroke_count, _ = _count_event_strokes(events_df, mid_idle_row['start_time'], 
                                                               mid_idle_row['end_time'])
                    poollength_seg_df.loc[mid_idx, 'stroke_count'] = mid_stroke_count
                    poollength_seg_df.loc[mid_idx, 'avg_swolf'] = round(float(mid_stroke_count + mid_idle_row['duration_seconds']))
                    len_mid_idx += 1
                if len_mid_idx == 1:
                    """
                    只有一个中间空闲分段，这时可以进行处理，选择要合并的相邻左右的基本分段：
                    - 优先向后合并：
                        1. 右基本分段时长比左的小
                        2. 如比大，但相差不超过一定阈值（环境变量配置）
                    - 否则向前合并
                    """
                    mid_idx = middle_indices[0]
                    left_basic_idx = poollength_seg_df.index[poollength_seg_df.index < mid_idx][-1]
                    right_basic_idx = poollength_seg_df.index[poollength_seg_df.index > mid_idx][0]
                    # 优先向后合并
                    merge_idx = right_basic_idx
                    # 比较左右基本分段时长，及是否超过阈值
                    left_basic_candidate = middle_merge_candidate[left_basic_idx]
                    right_basic_candidate = middle_merge_candidate[right_basic_idx]
                    left_right_diff = abs(left_basic_candidate - right_basic_candidate)
                    if left_basic_candidate < right_basic_candidate and left_right_diff > EnvRestTimeConfig.MIDDLE_IDLE_BASIC_DIFF_THRESHOLD:
                        # 合并到前一个基本，空闲在后
                        merge_idx = left_basic_idx
                    index_groups = [mid_idx, merge_idx]
                    # 安全起见，只有不存在多拆单圈错误，或者存在多拆单圈错误但已修复时才允许合并
                    # 否则，给出组合信息，等待人工处理
                    # 但由于检查先于修复工作，所以只要存在多拆单圈错误，就需要人工处理，不存在判断是否已修正
                    need_human_merge = (RawParseAnomalyFlags.SPLIT_MERGE.value in anomaly_flags)

                adjust_info['merge_groups'].append({'position':'middle', 'index_groups':index_groups, 
                                                    'need_human_merge':need_human_merge})
                adjust_info['total_adjust_seconds'] += middle_seconds
                anomaly_flags.add(RawParseAnomalyFlags.REST_TIME_ERROR.value)
                has_anomaly = True

    # 组装最终分段数据（池长分段 + 非池长分段）
    if has_anomaly:
        anomaly_fixed_status[RawParseAnomalyFlags.REST_TIME_ERROR.value] = {
            'session': False,
            'segment': False,
            'adjust_info': adjust_info
        }
        session_data['anomaly_flags'] = list(anomaly_flags)
        session_data['anomaly_fixed_status'] = anomaly_fixed_status
        non_poollength_df = segments_df[~poollength_seg_mask]
        final_segments_df = pd.concat([poollength_seg_df, non_poollength_df], ignore_index=True)
        final_segments_df = final_segments_df.replace({np.nan: None, pd.NaT: None})
        segments_data = final_segments_df.to_dict(orient='records')

    return session_data, segments_data


def _count_event_strokes(
        event_df: pd.DataFrame, 
        start_at: pd.Timestamp, 
        end_at: pd.Timestamp, 
        need_buffer=False,
        need_first_timestamp=False
    ) -> Tuple[int, Optional[pd.Timestamp]]:
    """
    计算事件分段内划水次数
    """ 
    if event_df.empty:
        return 0, None

    idle_end_with_buffer = end_at        
    # 为了包容毫秒级误差，将结束时间延长 0.1 秒（100 毫秒）
    if need_buffer:
        idle_end_with_buffer = end_at + pd.Timedelta(milliseconds=100)
    stroke_mask = (
        (event_df['event_name'] == 'swimming') &
        (event_df['event_type'] == 'stroke') &
        (event_df['event_timestamp'].between(start_at, idle_end_with_buffer))
    )

    stroke_count = int(stroke_mask.sum())
    stroke_event_timestamp = None
    if stroke_count > 0:
        idle_strokes_event_idx = 0 if need_first_timestamp else -1
        idle_strokes_event_indices = event_df.index[stroke_mask].tolist() 
        stroke_event_timestamp = event_df.at[idle_strokes_event_indices[idle_strokes_event_idx],
                                            'event_timestamp']
    return stroke_count, stroke_event_timestamp


def _count_event_basic_strokes(event_data: list) -> pd.DataFrame:
    """
    将游泳事件按指定拆分点切分窗口，统计每个窗口内的基本分段的 stroke 次数。

    参数:
        event_data: 事件数据
        timestamp_ranges: 时间范围 DataFrame，包含拆分点的时间戳

    返回:
        DataFrame(['start_time', 'end_time', 'stroke_count'])
    """
    df = pd.DataFrame(event_data)
    cols = ['start_time', 'end_time', 'stroke_count']
    if df.empty:
        return pd.DataFrame(columns=cols)

    # 1. 先过滤出所有 stroke 事件
    stroke_events = df[(df['event_name'] == 'swimming') & (df['event_type'] == 'stroke')]
    if stroke_events.empty:
        return pd.DataFrame(columns=cols)
        
    df['event_timestamp'] = pd.to_datetime(df['event_timestamp'])
    lap_start_mask = (df['event_name'] == 'lap') & (df['event_type'] == 'start')
    is_turn_mask = (df['event_name'] == 'swimming') & (df['event_type'] == 'turn')
    event_fields = ['event_timestamp','prev_pool_length_duration_seconds',
                    'prev_pool_length_style','total_lengths']
    event_segment = df.loc[is_turn_mask, event_fields].reset_index(drop=True)
    start_time = pd.concat([df.loc[lap_start_mask, ['event_timestamp']], 
                            df.loc[is_turn_mask, ['event_timestamp']]]).reset_index(drop=True)
    event_segment['start_time'] = start_time.iloc[:len(event_segment), 0].dt.floor('s')
    event_segment['end_time'] = event_segment['event_timestamp'].dt.floor('s')

    # 2. 从 timestamp_ranges 构造 IntervalIndex（左闭右开）
    intervals = pd.IntervalIndex.from_arrays(
        left=event_segment['start_time'],
        right=event_segment['end_time'],
        closed='left'   # 左闭右开
    )
    # 3. 将 stroke 事件的时间戳分配到各区间
    bins = pd.cut(stroke_events['event_timestamp'], bins=intervals)
    
    # 4. 统计每个区间内的 stroke 数量，并按原窗口顺序填充缺失值为0
    counts = bins.value_counts(sort=False).reindex(intervals, fill_value=0)
    event_segment['stroke_count'] = counts.to_list()

    is_basic_mask = (event_segment['prev_pool_length_style'] != 'other')
    return event_segment.loc[is_basic_mask, cols].reset_index(drop=True)