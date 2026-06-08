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
from sqlalchemy import select, update
from typing import Any, Dict, Callable, Tuple, List, Optional
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass
from collections.abc import Iterable
import pandas as pd

from ..db.models import (RawDataFileMetadata, DimTrainingPlans, RawDataSwimSession,
                         RawDataHeartRateZone, RawDataSwimSegment, RawDataSwimEvent,
                         RawDataSwimSample)
from ..db.engine import DatabaseManager
from ..db.enums import ParseStatusEnum, RawFileTypeEnum, RawParseTrainingFlags, SegmentTypeEnum
from ..db.utils import get_upsert_stmt
from .raw_parser import get_raw_file_parser, RawFileSwimData
from ..utils.logger import setup_logger, generate_error_id

logger = setup_logger(__name__)


@dataclass
class FileParseServiceConfig:
    raw_file_layer_dir: str
    db_manager: DatabaseManager
    need_parse_agent: bool = False
    parse_agent: Any = None


@dataclass
class MergedParseResult:
    file_id: set
    source_type: set
    swim_session: Dict[str, Any]
    swim_segments: List[Dict[str, Any]]
    swim_heart_rate_zones: List[Dict[str, Any]]
    swim_samples: List[Dict[str, Any]]
    swim_events: List[Dict[str, Any]] = None


class FileParseService:
    def __init__(self, config: FileParseServiceConfig):
        self._config = config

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
                "total_merged": int,
                "last_swim_record_date": str | None,  # 本次处理中最后一条游泳日期
            }
        """
        total_files = 0
        total_failed = 0
        total_merged = 0
        last_swim_record_date = None

        try:
            # ── 1. 获取待处理文件 ─────────────────────────────────────────
            pending_files = self.get_pending_files(start_date, end_date)
            if not pending_files:
                logger.info("No pending files found (%s ~ %s)", start_date, end_date)
                return {"total_files": 0, "total_failed": 0, "total_merged": 0,
                        "last_swim_record_date": None}
            total_files = len(pending_files)
            logger.info(
                "Starting file parse: %d pending file(s), start=%s, end=%s",
                total_files, start_date, end_date,
            )

            # ── 2. 解析文件（逐个，失败不阻断） ─────────────────────────────
            parse_result, failed_ids = self.parse_pending_files(pending_files)
            total_failed = len(failed_ids)
            if failed_ids:
                logger.warning(
                    "Parsed %d/%d files, %d failed: %s",
                    total_files - total_failed, total_files, total_failed, failed_ids,
                )
            else:
                logger.info("All %d files parsed successfully", total_files)

            # ── 提取最后游泳日期（成功的文件中） ───────────────────────────
            processed_file_dates = [
                f.swim_record_date for f in pending_files
                if f.file_id not in failed_ids
            ]
            if processed_file_dates:
                last_dt = max(processed_file_dates)
                last_swim_record_date = last_dt.strftime("%Y-%m-%d %H:%M:%S") if not isinstance(last_dt, str) else str(last_dt)[:19]

            if not parse_result:
                logger.info("No parseable data after file parsing, stopping.")
                return {"total_files": total_files, "total_failed": total_failed,
                        "total_merged": 0, "last_swim_record_date": last_swim_record_date}

            # ── 3. 合并同日期的 FIT + JSON ─────────────────────────────────
            merged_results = self.merge_parse_result(parse_result)
            total_merged = len(merged_results)
            logger.info("Merged into %d session record(s)", total_merged)

            # ── 4. AI 智能体纠正（可选）────────────────────────────────────
            if self._config.need_parse_agent:
                logger.info("Running AI agent correction...")
                merged_results = self._apply_agent_correction(merged_results)
                logger.info("AI agent correction completed")

            # ── 5. 保存 + 更新状态 ────────────────────────────────────────
            self._save_merged_data(merged_results, failed_ids)
            logger.info(
                "Process completed: %d files, %d sessions, %d failed",
                total_files, total_merged, total_failed,
            )

            return {
                "total_files": total_files,
                "total_failed": total_failed,
                "total_merged": total_merged,
                "last_swim_record_date": last_swim_record_date,
            }

        except Exception:
            logger.exception(
                "[%s] File Parse Service process failed",
                generate_error_id(),
            )
            raise

    def get_pending_files(self, start_date: str=None, end_date: str=None) -> list[RawDataFileMetadata]:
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
        with _db_manager.read_session() as session:
            stmt = (
                select(RawDataFileMetadata)
                .where(*conditions)
                .order_by(RawDataFileMetadata.swim_record_date.asc())
            )
            rows = session.execute(stmt).scalars().all()
            # 在 session 关闭前 expunge，避免 DetachedInstanceError
            for row in rows:
                session.expunge(row)
        logger.debug("Found %d pending file(s)", len(rows))
        return rows
    
    def parse_pending_files(
        self, pending_files: list[RawDataFileMetadata],
    ) -> tuple[Dict[str, Dict[str, RawFileSwimData]], set[int]]:
        """逐个解析待处理文件。

        每个文件独立 try/except，失败时自动标记为 ERROR 状态并跳过，
        不阻断其他文件的解析。

        Returns:
            (按日期分组的解析结果, 解析失败的 file_id 集合)
        """
        result: Dict[str, Dict[str, RawFileSwimData]] = defaultdict(dict)
        failed_ids: set[int] = set()
        raw_file_layer_dir = Path(self._config.raw_file_layer_dir)

        for idx, file_meta in enumerate(pending_files, start=1):
            file_path = raw_file_layer_dir / file_meta.file_path
            logger.debug(
                "[%d/%d] Parsing file_id=%d: %s",
                idx, len(pending_files), file_meta.file_id, file_meta.file_name,
            )
            try:
                file_parser = get_raw_file_parser(file_path, file_meta.file_id)
                parse_data = file_parser.parse()
            except Exception:
                eid = generate_error_id()
                logger.exception(
                    "[%s] Failed to parse file_id=%d (%s)",
                    eid, file_meta.file_id, file_meta.file_name,
                )
                # 标记为错误状态
                self._mark_file_error(file_meta.file_id, f"[{eid}] Parse error")
                failed_ids.add(file_meta.file_id)
                continue

            record_date = file_meta.swim_record_date
            if not isinstance(record_date, str):
                record_date = record_date.strftime("%Y-%m-%d %H:%M:%S")
            result[record_date][parse_data.source_type] = parse_data

        if failed_ids:
            logger.warning("Parsing completed: %d success, %d failed", len(pending_files) - len(failed_ids), len(failed_ids))
        return result, failed_ids

    def _mark_file_error(self, file_id: int, message: str) -> None:
        """将单个文件标记为 ERROR 状态（通常发生于解析异常时）。"""
        try:
            _db_manager = self._config.db_manager
            with _db_manager.write_session() as session:
                session.execute(
                    update(RawDataFileMetadata)
                    .where(RawDataFileMetadata.file_id == file_id)
                    .values(
                        parse_status=ParseStatusEnum.ERROR.value,
                        parse_error_message=message,
                    )
                )
                session.flush()
        except Exception:
            logger.exception(
                "[%s] Failed to mark file_id=%d as ERROR",
                generate_error_id(), file_id,
            )
    
    def merge_parse_result(self, parse_result: Dict[str, Dict[str, RawFileSwimData]]) -> Dict[str, MergedParseResult]:
        """
        合并解析结果
        1. 如果同时存在FIT和JSON解析数据，汇总信息和心率数据优先采用FIT，而分段数据则优先采用JSON，采样数据优化FIT，事件数据优化JSON
        2. 只有单个JSON/FIT 数据时，不用考虑优化级别，再训练标签再去处理
        """
        merged_results = {}

        for record_date, sources in parse_result.items():
            fit_data = sources.get(RawFileTypeEnum.FIT.value)
            json_data = sources.get(RawFileTypeEnum.JSON.value)

            if fit_data and json_data:
                swim_session = self._merge_swim_session(fit_data.swim_session, json_data.swim_session)
                swim_segments = self._merge_swim_segments({
                    RawFileTypeEnum.FIT.value: fit_data,
                    RawFileTypeEnum.JSON.value: json_data
                }, swim_session)
                swim_heart_rate_zones = fit_data.swim_heart_rate_zones or json_data.swim_heart_rate_zones
                swim_samples = fit_data.swim_samples or json_data.swim_samples
                swim_events = json_data.swim_events or None
            elif fit_data:
                swim_session = fit_data.swim_session
                swim_session['file_id'] = [swim_session['file_id']]
                swim_session['source_type'] = [swim_session['source_type']]
                swim_segments = self._merge_swim_segments(fit_data, swim_session, key=RawFileTypeEnum.FIT.value)
                swim_heart_rate_zones = fit_data.swim_heart_rate_zones
                swim_samples = fit_data.swim_samples
                swim_events = None
            elif json_data:
                swim_session = json_data.swim_session
                swim_session['file_id'] = [swim_session['file_id']]
                swim_session['source_type'] = [swim_session['source_type']]
                swim_segments = self._merge_swim_segments(json_data, swim_session, key=RawFileTypeEnum.JSON.value)
                swim_heart_rate_zones = json_data.swim_heart_rate_zones
                swim_samples = json_data.swim_samples
                swim_events = json_data.swim_events
            else:
                continue
            swim_plan = self._get_swim_plan(record_date)
            swim_session['medley_style'] = None
            swim_session['training_type'] = None
            swim_session['training_plan'] = None
            if swim_plan:
                swim_session['training_plan'] = swim_plan.training_plan_name
            merged_results[record_date] = MergedParseResult(**{
                'file_id': set(swim_session['file_id']),
                'source_type': set(swim_session['source_type']),
                'swim_session': swim_session,
                'swim_segments': swim_segments,
                'swim_heart_rate_zones': swim_heart_rate_zones,
                'swim_samples': swim_samples,
                'swim_events': swim_events
            })

        return merged_results
    
    def _merge_swim_session(self, fit_session: Dict[str, Any], json_session: Dict[str, Any]) -> Dict[str, Any]:
        """
        合并游泳会话数据
        如果同时存在FIT和JSON数据，按如下规则进行合并：
        1. 优先JSON的数据包括：时间相关数据，池长数据、划水相关数据
        2. 优先FIT的数据包括：距离、心率、泳姿、环境和个人反馈数据优化使用FIT数据
        3. 同时的数据：file_id, source_type, anomaly_flags
        4. 练习标签数据：持续游和间歇游采用JSON数据，其他数据采用FIT数据

        Args:
            fit_session: FIT数据会话数据
            json_session: JSON数据会话数据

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
            'anomaly_flags': (_merge, {})
        }
        data_source = {
            RawFileTypeEnum.FIT.value: fit_session,
            RawFileTypeEnum.JSON.value: json_session
        }
        merge_result = {}
        for field, extractor in session_map.items():
            merge_result[field] = _call_extractor(data_source, field, extractor)

        return merge_result
        
    def _merge_swim_segments(self, data_source: RawFileSwimData|Dict[str, RawFileSwimData],
                             swim_session: dict, key: str=None) -> List[Dict[str, Any]]:
        """
        合并游泳段数据
        如果同时存在FIT和JSON数据，按如下规则进行合并：
        1. 池长单圏数据：JSON数据优化，FIT补充空闲的分段数据
        2. 手动单圈数据：JSON数据优化
        
        如果仅FIT 或者 JSON数据，规则为：
        1. 手动单圈数据：FIT时，为空

        如何选择池长单圏，还是手动单圏数据，根据training_flag字段进行判断：
        - 持续（热身，放松）和间歇游：池长单圏
        - 无划臂/单臂：手动单圈数据，做过滤技术指标数据，设置为0

        Args:
            data_source: 数据源，包含FIT和JSON数据
            swim_session: 游泳会话数据，包含训练标志，用于判断数据来源
            key: 数据源的键，默认为None代表同时存在FIT和JSON数据

        Returns:
            List[Dict[str, Any]]: 合并后的游泳段数据
        """
        pool_length_training_flags = [RawParseTrainingFlags.CONTINUOUS, RawParseTrainingFlags.COOL_DOWN,
                                      RawParseTrainingFlags.REPETITION, RawParseTrainingFlags.WARM_UP]
        manual_training_flags = [RawParseTrainingFlags.SINGLE_STROKE, RawParseTrainingFlags.NO_STROKE]
        if swim_session['training_flag'] in pool_length_training_flags:
            if key is None:
                fit_data = data_source.get(RawFileTypeEnum.FIT.value)
                json_data = data_source.get(RawFileTypeEnum.JSON.value)
                fit_df = pd.DataFrame(fit_data.swim_length_segments)
                # 获取FIT基本段
                fit_df_base = fit_df[fit_df["segment_type"]==SegmentTypeEnum.BASIC.value]
                fit_df_base.reset_index(drop=True,inplace=True)
                # 合并数据
                json_df = pd.DataFrame(json_data.swim_length_segments)
                combine_df = fit_df_base.combine_first(json_df)
                segments_df = fit_df.set_index('start_time').combine_first(combine_df.set_index('start_time'))
                # 重置索引和排序号
                segments_df.sort_index(inplace=True)
                segments_df['segment_number'] = list(range(1,len(segments_df)+1))
                return segments_df.reset_index().to_dict(orient='records')
            else:
                return data_source.swim_length_segments
        elif swim_session['training_flag'] in manual_training_flags:
            if key is None:
                json_data = data_source.get(RawFileTypeEnum.JSON.value)
                segments = json_data.swim_lap_segments
            else:
                segments = data_source.swim_lap_segments
            if not segments:
                return []
            # 做过滤技术指标数据，设置为0
            filter_metrics = {'distance_meters', 'duration_seconds', 'avg_pace_seconds_per_100m', 
                              'avg_swolf', 'stroke_rate','stroke_count'}
            segments_df = pd.DataFrame(segments)
            segments_df[filter_metrics] = 0
            segments_df.loc[segments_df.index % 2 == 0, 'segment_type'] = SegmentTypeEnum.MANUAL.value
            segments_df.loc[segments_df.index % 2 == 1, 'segment_type'] = SegmentTypeEnum.IDLE.value
            if swim_session['distance_meters'] > 0 and swim_session['pool_length'] is not None:
                segments_df.loc[segments_df.index % 2 == 0, 'distance_meters']  = int(swim_session['pool_length'].rstrip('m'))

            return segments_df.to_dict(orient='records')
        else:
            return []
        
    def _get_swim_plan(self, record_date: str) -> Optional[DimTrainingPlans]:
        """获取训练日期对应的训练计划。

        Returns:
            匹配的训练计划，或 None（无计划 / 查询异常）。
        """
        try:
            _dt = pd.to_datetime(record_date).date()
            with self._config.db_manager.read_session() as session:
                plan = session.query(DimTrainingPlans).filter(
                    DimTrainingPlans.start_date <= _dt,
                    DimTrainingPlans.end_date >= _dt,
                ).first()
                if plan is not None:
                    session.expunge(plan)
                return plan
        except Exception:
            logger.warning(
                "[%s] Failed to query training plan for date=%s",
                generate_error_id(), record_date,
            )
            return None

    def _apply_agent_correction(self, merged_data: Dict[str, MergedParseResult]) -> Dict[str, MergedParseResult]:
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
        merged_data: Dict[str, MergedParseResult],
        failed_ids: set[int] | None = None,
    ) -> None:
        """将合并后的解析数据写入 raw_data 暂存表，并更新文件元数据状态。

        Args:
            merged_data: 按日期分组的合并结果。
            failed_ids: 解析失败的文件 ID 集合（已在 parse_pending_files 中标记为 ERROR）。
        """
        if not merged_data:
            logger.info("No merged data to save")
            return

        failed_ids = failed_ids or set()
        sessions = []
        segments = []
        heart_rate_zones = []
        samples = []
        events = []
        file_ids: set[int] = set()

        for _record_date, data in merged_data.items():
            sessions.append(data.swim_session)
            segments.extend(data.swim_segments)
            heart_rate_zones.extend(data.swim_heart_rate_zones)
            samples.extend(data.swim_samples)
            events.extend(data.swim_events or [])
            file_ids |= data.file_id

        # ── 规范化 JSON 列：set → list ─────────────────────────────────────
        # 单文件源解析的 swim_session 包含原生 set 类型（如 anomaly_flags），
        # SQLAlchemy JSON 列需要 list/dict 类型才能序列化。
        _json_columns = {"file_id", "source_type", "anomaly_flags", "training_flag"}
        for s in sessions:
            for col in _json_columns:
                val = s.get(col)
                if isinstance(val, set):
                    s[col] = list(val)
                elif isinstance(val, (tuple, frozenset)):
                    s[col] = list(val)

        # 排除已标记失败的文件（不应覆盖它们的 ERROR 状态）
        processed_file_ids = file_ids - failed_ids

        logger.info(
            "Saving: %d session(s), %d segment(s), %d HR zone(s), %d sample(s), %d event(s)",
            len(sessions), len(segments), len(heart_rate_zones), len(samples), len(events),
        )

        chunk_size = 1000
        models = (RawDataHeartRateZone, RawDataSwimSegment, RawDataSwimSample, RawDataSwimEvent)
        db_manager = self._config.db_manager

        # 附属表 auto-increment PK 列名，写入前剔除以让 DB 自增
        _auto_pk_map = {
            RawDataSwimSegment: "segment_id",
            RawDataHeartRateZone: "zone_id",
            RawDataSwimSample: "sample_id",
            RawDataSwimEvent: "event_id",
        }

        try:
            with db_manager.write_session() as db_session:
                # ── 写入 swim_session ─────────────────────────────────────
                sessions_stmt = get_upsert_stmt(
                    db_session, sessions, RawDataSwimSession,
                    ["session_id"], "do_update",
                )
                _res = db_session.execute(sessions_stmt)
                logger.info("Swim sessions upserted: %d row(s)", _res.rowcount)

                if _res.rowcount > 0:
                    # ── 批量写入附属表 ─────────────────────────────────
                    for model, _data in zip(models, (heart_rate_zones, segments, samples, events)):
                        if not _data:
                            continue
                        # 剔除 auto-increment PK，避免 parser 带入 None 值
                        auto_pk = _auto_pk_map.get(model)
                        if auto_pk:
                            for row in _data:
                                row.pop(auto_pk, None)
                        for i in range(0, len(_data), chunk_size):
                            chunk = _data[i : i + chunk_size]
                            insert_stmt = get_upsert_stmt(db_session, chunk, model)
                            db_session.execute(insert_stmt)
                        logger.debug(
                            "Upserted %d row(s) to %s",
                            len(_data),
                            model.__tablename__,
                        )

                # ── 更新文件元数据为 PARSED ───────────────────────────
                if processed_file_ids:
                    db_session.execute(
                        update(RawDataFileMetadata)
                        .where(RawDataFileMetadata.file_id.in_(processed_file_ids))
                        .values(parse_status=ParseStatusEnum.PARSED.value)
                    )
                    logger.info(
                        "Marked %d file(s) as PARSED", len(processed_file_ids),
                    )

        except Exception:
            logger.exception(
                "[%s] Failed to save merged data to database",
                generate_error_id(),
            )
            # 回滚由 write_session 上下文管理器自动处理
            raise


# ----------------
# Helper functions
# ----------------
def _extract(data_source: dict, field: str, key: str):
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
    return list(result)

def _merge_training_flag(data_source: dict, field: str):
    # mapping = {key: , ...}
    mapping = {
        'fit': {'热身活动','放松活动','无划臂练习','单臂分解练习'},
        'json': {'持续游', '间歇练习'}
    }
    for k, flags in mapping.items():
        val = data_source.get(k, {}).get(field)
        if val in flags:
            return val
    return None

def _call_extractor(data_source: dict, field: str, 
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