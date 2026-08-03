"""
ELT Service: raw_data → processed_data fact

Flows:
    1. Manual upload:  raw_data.personal_swimming_data → fact (ELTService)
    2. Auto-parse:     raw_data_swim_session / segment / heart_rate_zone → fact (AutoELTService)

Usage:
    svc = ELTService(db_manager, llm_api_key, llm_base_url, llm_model_name)
    result = svc.process_raw_sessions(start_date, end_date, 100)

    auto_svc = AutoELTService(db_manager)
    result = auto_svc.process_auto_sessions(start_date, end_date, 100)
"""
from typing import Generator
from dataclasses import dataclass
from sqlalchemy import select, delete, update, insert
from ..db.engine import DatabaseManager
from ..db.models.raw_data import (
    RawPersonalSwimmingData,
    RawDataSwimSession,
    RawDataSwimSegment,
    RawDataHeartRateZone,
    RawDataFileMetadata,
    RawDataSwimSample,
    RawDataSwimEvent,
)
from ..db.models.processed_data import (
    FactSwimSegment,
    FactHeartRateZone,
    FactSwimTraining,
    FactSwimSample,
    FactSwimEvent,
)
from ..db.enums import (
    ConfirmStatusEnum,
    RawSegmentWindowTypeEnum,
    ParseStatusEnum, RawManualDataStatusEnum,
    RawDataSourceEnum,
)
from ..db.utils import get_upsert_stmt
from ..utils.elt import (
    FactSwimSegmentTransformer,
    FactSwimTrainingTransformer,
    FactHeartRateZoneTransformer,
    FactSwimTrainingMap,
    FactSwimSegmentMap,
    FactHeartRateZoneMap,
    FactSwimTrainingAutoTransformer,
    FactSwimSegmentAutoTransformer,
    FactHeartRateZoneAutoTransformer,
    FactSwimSampleAutoTransformer,
    FactSwimEventAutoTransformer,
    to_datetime
)
from ..utils.llm import OpenAISwimSegmentParser
from ..utils.logger import setup_logger, generate_error_id
from datetime import datetime

logger = setup_logger(__name__)

# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------
@dataclass
class ETLResult:
    success: bool = False
    processed: int = 0
    skipped: int = 0
    failed: int = 0
    last_processed_record_date: str = ""
    message: str = ""


# ---------------------------------------------------------------------------
# Base ELT Service — shared DB / insert logic
# ---------------------------------------------------------------------------

class BaseELTService:
    """
    ELT 服务基类：提供数据库管理与事实表写入能力。

    Args:
        db_manager: DatabaseManager
    """
    def __init__(self, db_manager: DatabaseManager):
        self._db_manager = db_manager
        self._fact_tables = {
            "swim_segment": FactSwimSegment,
            "swim_training": FactSwimTraining,
            "swim_heart_rate_zone": FactHeartRateZone
        }

    # ------------------------------------------------------------------
    # Fact 表合并写入（复用 PK，非 delete-all-then-insert）
    # ------------------------------------------------------------------

    def _merge_fact_segments(
        self, session, record_ids: list[str], new_segments: list[dict]
    ) -> None:
        """按 training_record_id 分组后，采用 _split_segments_with_existing 的
        位置对齐策略合并 Segment：查询已有行，新旧按 start_time 排序后，前 N
        行复用已有 PK 做 update，多余新行 insert，多余旧行 delete。
        """
        if not new_segments:
            return

        existing_rows = session.scalars(
            select(FactSwimSegment).where(
                FactSwimSegment.training_record_id.in_(record_ids)
            ).order_by(FactSwimSegment.training_record_id.asc(),
                       FactSwimSegment.segment_start_time.asc())
        ).all()

        old_by_rid: dict[str, list[dict]] = {}
        for e in existing_rows:
            old_by_rid.setdefault(e.training_record_id, []).append(
                e.to_dict(time_format=None)
            )

        new_sorted = sorted(new_segments,
                            key=lambda s: (s["training_record_id"],
                                           s.get("segment_start_time")
                                           or s.get("segment_number", 0)))
        new_by_rid: dict[str, list[dict]] = {}
        for s in new_sorted:
            new_by_rid.setdefault(s["training_record_id"], []).append(s)

        insert_list: list[dict] = []
        update_list: list[dict] = []
        del_ids: list[int] = []

        for rid in record_ids:
            new_rows = new_by_rid.get(rid, [])
            old_rows = old_by_rid.get(rid, [])

            if not new_rows:
                del_ids.extend(r["segment_id"] for r in old_rows)
                continue
            if not old_rows:
                insert_list.extend(new_rows)
                continue

            n_new = len(new_rows)
            n_old = len(old_rows)
            diff = n_new - n_old

            if diff > 0:
                for i in range(n_old):
                    new_rows[i]["segment_id"] = old_rows[i]["segment_id"]
                update_list.extend(new_rows[:n_old])
                insert_list.extend(new_rows[n_old:])
            elif diff < 0:
                for i in range(n_new):
                    new_rows[i]["segment_id"] = old_rows[i]["segment_id"]
                update_list.extend(new_rows)
                del_ids.extend(r["segment_id"] for r in old_rows[n_new:])
            else:
                for i in range(n_new):
                    new_rows[i]["segment_id"] = old_rows[i]["segment_id"]
                update_list.extend(new_rows)

        if del_ids:
            session.execute(
                delete(FactSwimSegment).where(
                    FactSwimSegment.segment_id.in_(del_ids)
                )
            )
        if update_list:
            session.execute(
                get_upsert_stmt(session, update_list, FactSwimSegment,
                                ["segment_id"], "do_update")
            )
        if insert_list:
            clean = [{k: v for k, v in r.items() if k != "segment_id"}
                     for r in insert_list]
            session.execute(insert(FactSwimSegment).values(clean))

    def _merge_fact_hr_zones(
        self, session, record_ids: list[str], new_zones: list[dict]
    ) -> None:
        """按 (training_record_id, heart_rate_zone_type) 匹配合并 HR zone 数据。"""
        if not new_zones:
            return

        existing_rows = session.scalars(
            select(FactHeartRateZone).where(
                FactHeartRateZone.training_record_id.in_(record_ids)
            )
        ).all()

        old_map: dict[tuple, dict] = {}
        for e in existing_rows:
            key = (e.training_record_id, e.heart_rate_zone_type)
            old_map[key] = e.to_dict(time_format=None)

        new_map: dict[tuple, dict] = {}
        for z in new_zones:
            key = (z["training_record_id"], z["heart_rate_zone_type"])
            new_map[key] = z

        all_keys = set(old_map.keys()) | set(new_map.keys())
        update_list: list[dict] = []
        insert_list: list[dict] = []
        del_ids: list[int] = []

        for key in all_keys:
            if key in new_map and key in old_map:
                row = new_map[key]
                row["zone_record_id"] = old_map[key]["zone_record_id"]
                update_list.append(row)
            elif key in new_map:
                insert_list.append(new_map[key])
            elif key in old_map:
                del_ids.append(old_map[key]["zone_record_id"])

        if del_ids:
            session.execute(
                delete(FactHeartRateZone).where(
                    FactHeartRateZone.zone_record_id.in_(del_ids)
                )
            )
        if update_list:
            session.execute(
                get_upsert_stmt(session, update_list, FactHeartRateZone,
                                ["zone_record_id"], "do_update")
            )
        if insert_list:
            clean = [{k: v for k, v in r.items() if k != "zone_record_id"}
                     for r in insert_list]
            session.execute(insert(FactHeartRateZone).values(clean))

    def _merge_fact_samples(
        self, session, record_ids: list[str], new_samples: list[dict]
    ) -> None:
        """按 (training_record_id, sample_timestamp) 匹配合并 Sample 数据。"""
        if not new_samples:
            return

        existing_rows = session.scalars(
            select(FactSwimSample).where(
                FactSwimSample.training_record_id.in_(record_ids)
            )
        ).all()

        old_map: dict[tuple, dict] = {}
        for e in existing_rows:
            key = (e.training_record_id, e.sample_timestamp)
            old_map[key] = e.to_dict(time_format=None)

        new_map: dict[tuple, dict] = {}
        for s in new_samples:
            key = (s["training_record_id"], s["sample_timestamp"])
            new_map[key] = s

        all_keys = set(old_map.keys()) | set(new_map.keys())
        update_list: list[dict] = []
        insert_list: list[dict] = []
        del_ids: list[int] = []

        for key in all_keys:
            if key in new_map and key in old_map:
                row = new_map[key]
                row["sample_id"] = old_map[key]["sample_id"]
                update_list.append(row)
            elif key in new_map:
                insert_list.append(new_map[key])
            elif key in old_map:
                del_ids.append(old_map[key]["sample_id"])

        if del_ids:
            session.execute(
                delete(FactSwimSample).where(
                    FactSwimSample.sample_id.in_(del_ids)
                )
            )
        if update_list:
            session.execute(
                get_upsert_stmt(session, update_list, FactSwimSample,
                                ["sample_id"], "do_update")
            )
        if insert_list:
            clean = [{k: v for k, v in r.items() if k != "sample_id"}
                     for r in insert_list]
            session.execute(insert(FactSwimSample).values(clean))

    def _merge_fact_events(
        self, session, record_ids: list[str], new_events: list[dict]
    ) -> None:
        """按 (training_record_id, event_timestamp) 匹配合并 Event 数据。"""
        if not new_events:
            return

        existing_rows = session.scalars(
            select(FactSwimEvent).where(
                FactSwimEvent.training_record_id.in_(record_ids)
            )
        ).all()

        old_map: dict[tuple, dict] = {}
        for e in existing_rows:
            key = (e.training_record_id, e.event_timestamp)
            old_map[key] = e.to_dict(time_format=None)

        new_map: dict[tuple, dict] = {}
        for e in new_events:
            key = (e["training_record_id"], e["event_timestamp"])
            new_map[key] = e

        all_keys = set(old_map.keys()) | set(new_map.keys())
        update_list: list[dict] = []
        insert_list: list[dict] = []
        del_ids: list[int] = []

        for key in all_keys:
            if key in new_map and key in old_map:
                row = new_map[key]
                row["event_id"] = old_map[key]["event_id"]
                update_list.append(row)
            elif key in new_map:
                insert_list.append(new_map[key])
            elif key in old_map:
                del_ids.append(old_map[key]["event_id"])

        if del_ids:
            session.execute(
                delete(FactSwimEvent).where(
                    FactSwimEvent.event_id.in_(del_ids)
                )
            )
        if update_list:
            session.execute(
                get_upsert_stmt(session, update_list, FactSwimEvent,
                                ["event_id"], "do_update")
            )
        if insert_list:
            clean = [{k: v for k, v in r.items() if k != "event_id"}
                     for r in insert_list]
            session.execute(insert(FactSwimEvent).values(clean))

    # ------------------------------------------------------------------
    # Shared insert
    # ------------------------------------------------------------------

    def insert_processed_sessions(self, processed_rows: dict[str, list],
                                  force: bool = False,
                                  training_only: bool = False) -> ETLResult:
        """
        将转换后的维度数据写入 processed_data 事实表。

        - 主表 fact_swim_training：保护来自 auto_parse 的记录（除非 force+training_only）
        - 子表 fact_swim_segment / fact_heart_rate_zone：merge-by-PK 策略

        Args:
            processed_rows: {"swim_training": [...], ...}
            force: 强制模式（允许覆盖 auto_parse 记录，仅当 training_only=True 时生效）
            training_only: 仅处理游泳训练数据，无子表
        """
        from operator import itemgetter

        result = ETLResult(success=True)
        swim_training_data = processed_rows.get('swim_training')
        if not swim_training_data:
            result.success = True
            result.message = "没有数据需要处理"
            return result

        with self._db_manager.write_session() as session:
            record_ids = list(map(itemgetter("training_record_id"), swim_training_data))

            # ── AUTO 保护：查询已有记录，排除 source_from=auto_parse 的行 ──
            existing = {}
            if not (force and training_only):
                _existing_rows = session.scalars(
                    select(FactSwimTraining).where(
                        FactSwimTraining.training_record_id.in_(record_ids)
                    )
                ).all()
                existing = {r.training_record_id: r for r in _existing_rows}

                # 分离出自 AUTO 的记录——除非 force && training_only
                auto_ids = {
                    rid for rid, r in existing.items()
                    if r.source_from == RawDataSourceEnum.AUTO.value
                }
                if auto_ids:
                    logger.info(
                        "Skipping %d auto_parse training record(s): not overwritten",
                        len(auto_ids),
                    )
                    swim_training_data = [
                        d for d in swim_training_data
                        if d["training_record_id"] not in auto_ids
                    ]
                    record_ids = [d["training_record_id"] for d in swim_training_data]

            if not swim_training_data:
                result.success = True
                result.message = "所有记录来自自动解析，已跳过"
                return result

            # ── 主表 upsert ──
            insert_training = get_upsert_stmt(session, swim_training_data,
                                              FactSwimTraining,
                                              ["training_record_id"], "do_update")
            _res = session.execute(insert_training)
            result.processed = _res.rowcount
            result.skipped = len(swim_training_data) - result.processed

            if _res.rowcount <= 0 or training_only:
                return result

            # ── 子表：merge-by-PK ──
            seg_data = processed_rows.get('swim_segment')
            if seg_data:
                self._merge_fact_segments(session, record_ids, seg_data)

            hr_data = processed_rows.get('swim_heart_rate_zone')
            if hr_data:
                self._merge_fact_hr_zones(session, record_ids, hr_data)

        return result


# ---------------------------------------------------------------------------
# ELT Service — manual upload flow (LLM-based segment parsing)
# ---------------------------------------------------------------------------

class ELTService(BaseELTService):
    """
    Upload swimming data into raw_data.personal_swimming_data.
    Transforms raw swim sessions into the processed_data fact model.

    Args:
        db_manager: DatabaseManager
        llm_api_key: OpenAI API key
        llm_base_url: OpenAI API base URL
        llm_model_name: OpenAI model name
        llm_streaming: Whether to stream the LLM response
        llm_batch_size: Number of rows to process in each batch
    """

    def __init__(self,  db_manager: DatabaseManager,
                 llm_api_key: str, llm_base_url: str,
                 llm_model_name: str, llm_streaming: bool = False,
                 llm_batch_size: int = 10):
        super().__init__(db_manager)
        self._llm_api_key = llm_api_key
        self._llm_base_url = llm_base_url
        self._llm_model_name = llm_model_name
        self._llm_streaming = llm_streaming
        self._llm_batch_size = llm_batch_size

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def upload_raw_sessions(self, raw_rows: list[dict], chunk_size: int=1000) -> ETLResult:
        """
        上传游泳记录到原始数据表（含数据校验）。

        Args:
            raw_rows: 原始游泳记录列表
            chunk_size: 每批插入的行数
        """
        import re as _re

        # ── 校验规则 ──
        _MODEL_COLUMNS = {
            # required
            "record_date":     ("datetime", True),
            "swimming_style":  ("str",      True),
            "duration":        ("str",      True),
            # optional
            "medley_style":                   ("str",   False),
            "training_type":                  ("str",   False),
            "training_plan":                  ("str",   False),
            "distance":                       ("int",   False),
            "average_pace":                   ("str",   False),
            "stroke_rate":                    ("int",   False),
            "stroke_distance":                ("int",   False),
            "stroke_count":                   ("int",   False),
            "calorie_burnt":                  ("int",   False),
            "average_heart_rate":             ("int",   False),
            "max_heart_rate":                 ("int",   False),
            "min_heart_rate":                 ("int",   False),
            "pool_length":                    ("str",   False),
            "swolf":                          ("int",   False),
            "heart_rate_zone_distribution":   ("str",   False),
            "moving_time":                    ("str",   False),
            "rest_time":                      ("str",   False),
            "tss":                            ("int",   False),
            "epoc":                           ("int",   False),
            "pte":                            ("float", False),
            "temperature":                    ("int",   False),
            "personal_feeling":               ("str",   False),
            "remark":                         ("str",   False),
            "anomaly_flags":                  ("json_list", False),
        }
        _DURATION_RE = _re.compile(
            r"(\d+)[:'‘’](\d{2,}(?:\.\d+)?)|(\d+):(\d+):(\d{2,}(?:\.\d+)?)|(\d+(?:\.\d+)?)"
        )

        def _validate(row: dict):
            """校验单行，返回 (cleaned: dict | None, error: str)"""
            import json as _json

            cleaned = {}
            for col, (dtype, required) in _MODEL_COLUMNS.items():
                val = row.get(col)
                if val is None or (isinstance(val, str) and val.strip() == ""):
                    val = None
                if required and val is None:
                    return None, f"缺少必填字段: {col}"
                if val is not None:
                    try:
                        if dtype == "datetime":
                            val = to_datetime(val)
                        elif dtype == "int":
                            val = int(val)
                        elif dtype == "float":
                            val = float(val)
                        elif dtype == "str":
                            val = str(val)
                        elif dtype == "json_list":
                            if isinstance(val, str):
                                val = _json.loads(val)
                            if not isinstance(val, list):
                                return None, f"字段 {col} 需为 JSON 列表（字符串或数组）: {val}"
                        # 校验 duration 格式
                        if col == "duration" and not _DURATION_RE.fullmatch(str(val)):
                            return None, f"duration 格式无效: {val}"
                    except (ValueError, TypeError):
                        return None, f"字段 {col} 类型错误: {val}"
                cleaned[col] = val
            return cleaned, ""

        # ── 校验 ──
        valid_rows = []
        errors = []
        for row in raw_rows:
            cleaned, err = _validate(row)
            if err:
                record_date = row.get("record_date", "unknown")
                errors.append(f"[{record_date}] {err}")
            else:
                valid_rows.append(cleaned)

        result = ETLResult()
        if errors:
            logger.warning("Skipped %d invalid row(s): %s", len(errors), "; ".join(errors[:5]))

        if not valid_rows:
            result.success = False
            result.message = f"全部 {len(errors)} 行校验失败，已跳过"
            return result

        expected_count = len(valid_rows)
        with self._db_manager.write_session() as session:
            for i in range(0, expected_count, chunk_size):
                chunk = valid_rows[i:i+chunk_size]
                insert_stmt = get_upsert_stmt(session, chunk,
                                            RawPersonalSwimmingData, 
                                            ["record_date"],
                                            'do_update')
                cursor_result = session.execute(insert_stmt)
                result.processed += cursor_result.rowcount
                if i > 0 and i % (chunk_size * 10) == 0:
                    session.flush()
        result.skipped = expected_count - result.processed + len(errors)
        msg = f"Uploaded {result.processed} rows, skipped {result.skipped} rows."
        if errors:
            msg += f" 校验失败 {len(errors)} 行."
        result.message = msg
        result.success = True
        
        return result
    
    def load_raw_sessions(self, start_date: str, end_date: str,
                           batch_size=0, 
                           force: bool = False) -> Generator[list[dict],None, None]:
        """
        Load raw sessions from raw_data.personal_swimming_data

        Args:
            start_date: Start date of the range to load
            end_date: End date of the range to load
            batch_size: Number of rows to load in each batch
            force: 强制模式，同时包含「待处理」和「已完成」的上传记录（默认仅「待处理」）

        Yields:
            A list of raw sessions
        """
        conditions =[]
        if start_date:
            start_dt = to_datetime(start_date).strftime("%Y-%m-%d 00:00:00")
            conditions.append(RawPersonalSwimmingData.record_date >= start_dt)
        if end_date:
            end_dt = to_datetime(end_date).strftime("%Y-%m-%d 23:59:59")
            conditions.append(RawPersonalSwimmingData.record_date <= end_dt)

        if force:
            conditions.append(RawPersonalSwimmingData.process_status.in_(
                [RawManualDataStatusEnum.PENDING, RawManualDataStatusEnum.FINISHED]))
        else:
            conditions.append(RawPersonalSwimmingData.process_status == RawManualDataStatusEnum.PENDING)

        with self._db_manager.read_session() as session:
            stmt = select(RawPersonalSwimmingData).where(
                *conditions
            ).order_by(RawPersonalSwimmingData.record_date.asc())
            if batch_size > 0:
                stmt = stmt.execution_options(yield_per=batch_size)
            for result in session.scalars(stmt).partitions():
                yield [row.to_dict() for row in result]

    def transform_raw_sessions(self, raw_rows: list[dict], choices: list=[]) -> dict[str, list[dict]]:
        """
        Transform raw sessions into the processed_data dimensional model.

        Args:
            raw_rows: list[dict], Raw sessions
            choices: enum [swim_training, swim_segment, swim_heart_rate_zone]
        Returns:
            {
            "swim_training": list[dict],
            "swim_segment": list[dict],
            "swim_heart_rate_zone": list[dict]
            }        
        """
        result = {"swim_training": [], "swim_segment": [], "swim_heart_rate_zone": []}
        swim_training_map = {
            "training_record_id": 'record_date', "date_id": 'record_date',
            "training_type_id": 'training_type', "training_plan_id": 'training_plan',
            "style_id": 'swimming_style', "medley_style_id": 'medley_style',
            "distance_meters": 'distance', "total_duration_seconds": 'duration',
            "avg_pace_seconds_per_100m": 'average_pace', "swolf_raw": 'swolf',
            "swolf_normalized_25m": 'swolf', "avg_heart_rate": 'average_heart_rate',
            "max_heart_rate": 'max_heart_rate', "min_heart_rate": 'min_heart_rate',
            "stroke_count": 'stroke_count', "stroke_rate": 'stroke_rate',
            "stroke_distance": 'stroke_distance', "calories_burned": 'calorie_burnt',
            "water_temperature": 'temperature', "moving_time_seconds": 'moving_time',
            "rest_time_seconds": 'rest_time', "tss_seconds": 'tss',
            "epoc": 'epoc', "pte": 'pte', "pool_length": 'pool_length', 
            "personal_feeling": 'personal_feeling', 'anomaly_flags': 'anomaly_flags'
        }
        swim_segment_map = {
            "training_record_id": 'record_date', "segment": 'remark',
            "distance_meters": 'distance', "medley_style_name": 'medley_style',
            "style_name": 'swimming_style', "pool_length": 'pool_length'
        }
        swim_heart_rate_zone_map = {
            "training_record_id": 'record_date', "heart_rate_zone": 'heart_rate_zone_distribution',
            "total_duration": 'duration'
        }
        with self._db_manager.read_session() as session:
            transformers_map = {
                "swim_training": FactSwimTrainingTransformer(
                    FactSwimTrainingMap(**swim_training_map),
                    session
                ),
                "swim_segment": FactSwimSegmentTransformer(
                    FactSwimSegmentMap(**swim_segment_map),
                    OpenAISwimSegmentParser(api_key=self._llm_api_key,
                                            base_url=self._llm_base_url,
                                            model_name=self._llm_model_name,
                                            is_stream=self._llm_streaming),
                    self._llm_batch_size
                ),
                "swim_heart_rate_zone": FactHeartRateZoneTransformer(
                    FactHeartRateZoneMap(**swim_heart_rate_zone_map)
                )
            }
            if choices:
                transformers = {
                    table: transformers_map[table] for table in choices if table in transformers_map
                }
                if not transformers:
                    return result
            else:
                transformers = transformers_map
            for row in raw_rows:
                for table, transformer in transformers.items():
                    result[table] += transformer.extract(row)
            
            if "swim_segment" in transformers:
                result["swim_segment"] += transformers["swim_segment"].flush()

        return result
                   

    def process_raw_sessions(self, start_date: str, end_date: str,
                             batch_size=0, choices: list=[],
                             force: bool = False) -> ETLResult:
        """
        Process raw sessions into the processed_data dimensional model.

        Args:
            force: 强制模式，当 choices 仅含 swim_training 时可覆盖 auto_parse 记录
        """
        result = ETLResult()
        choices = set(choices) # 去重
        len_choices = len(choices)
        training_only = (len_choices == 1 and "swim_training" in choices)
        try:
            result.message = "No data to process"
            for raw_rows in self.load_raw_sessions(start_date, end_date, batch_size, force):
                processed_rows = self.transform_raw_sessions(raw_rows, choices)
                _r = self.insert_processed_sessions(
                    processed_rows, force=force, training_only=training_only)
                if _r.processed > 0 and len_choices==3:
                    self._update_completion_status(raw_rows)
                result.processed += _r.processed
                result.skipped += _r.skipped
            if result.processed > 0 and len_choices==3:
                last_record_date = raw_rows[-1]["record_date"]
                result.last_processed_record_date = last_record_date.strftime("%Y-%m-%d %H:%M:%S") \
                    if isinstance(last_record_date, datetime) else last_record_date
            else:
                result.last_processed_record_date = None
            result.message = "Processed sessions from {} to {}, processed {} rows, skipped {} rows.".format(
                start_date, end_date, result.processed, result.skipped)
            result.success = True
        except Exception as e:
            result.failed = result.processed + result.skipped
            result.last_processed_record_date = None
            eid = generate_error_id()
            logger.exception("[%s] process_raw_sessions failed: %s", eid, e)
            result.message = f"process_raw_sessions failed [{eid}]"

        return result

    def _update_completion_status(self, items: list[dict]) -> None:
        """
        ELT 完成后更新状态：
            - raw_personal_swimming_data.process_status → 已完成
        """
        session_ids = [item["id"] for item in items]

        if not session_ids:
            return

        with self._db_manager.write_session() as session:
            # 会话确认状态 → 已完成
            session.execute(
                update(RawPersonalSwimmingData)
                .where(RawPersonalSwimmingData.id.in_(session_ids))
                .values(process_status=RawManualDataStatusEnum.FINISHED,
                        updated_at=datetime.now())
            )


# ---------------------------------------------------------------------------
# Auto ELT Service — auto-parse flow (no LLM needed)
#   raw_data_swim_session / raw_data_swim_segment / raw_data_heart_rate_zone
#   → fact_swim_training / fact_swim_segment / fact_heart_rate_zone
#   raw_data_swim_event / raw_data_swim_sample
#   → fact_swim_event / fact_swim_sample
# ---------------------------------------------------------------------------

class AutoELTService(BaseELTService):
    """
    自动解析数据流的 ELT 服务。
    仅依赖 DatabaseManager，无需 LLM 参数。

    Args:
        db_manager: DatabaseManager
    """
    TRANSFORM_TABLE_CHOICES = ["swim_training", "swim_segment", "swim_heart_rate_zone","swim_event","swim_sample"]

    def __init__(self, db_manager: DatabaseManager):
        super().__init__(db_manager)

    # ------------------------------------------------------------------
    # Auto-flow methods
    # ------------------------------------------------------------------

    def load_auto_sessions(self, start_date: str, end_date: str,
                           batch_size: int = 0,
                           force: bool = False) -> Generator[list[dict], None, None]:
        """
        加载自动解析游泳会话，并预取分段与心率区间数据。

        分段数据按会话级 stroke_count 决定 window_type：
          - stroke_count == 0（无划臂，如打腿/分解练习）→ window_type = Lap
          - stroke_count != 0（常规游进）            → window_type = PoolLength

        Args:
            start_date: 开始日期（含），为 None 时不限制开始日期
            end_date: 结束日期（含），为 None 时不限制结束日期
            batch_size: 每批加载的会话数，0 表示不分批
            force: 强制模式，同时包含「已确认」和「已完成」的会话（默认仅「已确认」）
        Yields:
            每个元素为会话字典列表，字典额外携带 _segments / _zones 子列表
        """
        conditions = []
        if start_date:
            start_dt = to_datetime(start_date).strftime("%Y-%m-%d 00:00:00")
            conditions.append(RawDataSwimSession.record_date >= start_dt)
        if end_date:
            end_dt = to_datetime(end_date).strftime("%Y-%m-%d 23:59:59")
            conditions.append(RawDataSwimSession.record_date <= end_dt)

        if force:
            conditions.append(RawDataSwimSession.confirm_status.in_(
                [ConfirmStatusEnum.CONFIRMED, ConfirmStatusEnum.FINISHED]))
        else:
            conditions.append(RawDataSwimSession.confirm_status == ConfirmStatusEnum.CONFIRMED)

        with self._db_manager.read_session() as session:
            stmt = select(RawDataSwimSession).where(
                *conditions
            ).order_by(RawDataSwimSession.record_date.asc())
            if batch_size > 0:
                stmt = stmt.execution_options(yield_per=batch_size)
            for batch in session.scalars(stmt).partitions():
                items = []
                for s in batch:
                    s_dict = s.to_dict(time_format=None)
                    window_type = (
                        RawSegmentWindowTypeEnum.LAP
                        if (s.stroke_count or 0) == 0
                        else RawSegmentWindowTypeEnum.POOL_LENGTH
                    )
                    segs = session.scalars(
                        select(RawDataSwimSegment).where(
                            RawDataSwimSegment.session_id == s.session_id,
                            RawDataSwimSegment.window_type == window_type.value,
                        )
                    ).all()
                    zones = session.scalars(
                        select(RawDataHeartRateZone).where(
                            RawDataHeartRateZone.session_id == s.session_id,
                        )
                    ).all()
                    samples = session.scalars(
                        select(RawDataSwimSample).where(
                            RawDataSwimSample.session_id == s.session_id,
                        )
                    ).all()
                    events = session.scalars(
                        select(RawDataSwimEvent).where(
                            RawDataSwimEvent.session_id == s.session_id,
                        )
                    ).all()
                    s_dict["_segments"] = [seg.to_dict(time_format=None) for seg in segs]
                    s_dict["_zones"] = [z.to_dict(time_format=None) for z in zones]
                    s_dict["_samples"] = [s.to_dict(time_format=None) for s in samples]
                    s_dict["_events"] = [e.to_dict(time_format=None) for e in events]
                    items.append(s_dict)
                yield items

    def transform_auto_sessions(self, items: list[dict],
                                choices: list = []) -> dict[str, list[dict]]:
        """
        将自动解析会话转换为 processed_data 维度模型。

        Args:
            items: load_auto_sessions 产出的会话字典列表
            choices: 需要转换的表
        Returns:
            {"swim_training": [...], "swim_segment": [...], "swim_heart_rate_zone": [...],
             "swim_sample": [...], "swim_event": [...]}
        """
        result = {t: [] for t in AutoELTService.TRANSFORM_TABLE_CHOICES}
        effective = choices if choices else AutoELTService.TRANSFORM_TABLE_CHOICES

        with self._db_manager.read_session() as session:
            training_transformer = FactSwimTrainingAutoTransformer(session)
            seg_transformer = FactSwimSegmentAutoTransformer()
            hr_transformer = FactHeartRateZoneAutoTransformer()
            sample_transformer = FactSwimSampleAutoTransformer()
            event_transformer = FactSwimEventAutoTransformer()

            for item in items:
                if "swim_training" in effective:
                    result["swim_training"] += training_transformer.extract(item)
                if "swim_segment" in effective and item.get("_segments"):
                    result["swim_segment"] += seg_transformer.extract(
                        item["session_id"], item["_segments"])
                if "swim_heart_rate_zone" in effective and item.get("_zones"):
                    result["swim_heart_rate_zone"] += hr_transformer.extract(
                        item["_zones"], item["session_id"])
                if "swim_sample" in effective and item.get("_samples"):
                    result["swim_sample"] += sample_transformer.extract(
                        item["_samples"], item["session_id"])
                if "swim_event" in effective and item.get("_events"):
                    result["swim_event"] += event_transformer.extract(
                        item["_events"], item["session_id"])

        return result

    def _update_completion_status(self, items: list[dict]) -> None:
        """
        ELT 完成后更新状态：
          - raw_data_swim_session.confirm_status → 已完成
          - raw_data_file_metadata.parse_status → 已完成
        """
        session_ids = [item["session_id"] for item in items]
        all_file_ids = set()
        for item in items:
            file_ids = item.get("file_id", [])
            if isinstance(file_ids, list):
                all_file_ids.update(file_ids)

        if not session_ids:
            return

        with self._db_manager.write_session() as session:
            # 会话确认状态 → 已完成
            session.execute(
                update(RawDataSwimSession)
                .where(RawDataSwimSession.session_id.in_(session_ids))
                .values(confirm_status=ConfirmStatusEnum.FINISHED,
                        confirmed_at=datetime.now())
            )
            # 关联原始文件解析状态 → 已完成
            if all_file_ids:
                session.execute(
                    update(RawDataFileMetadata)
                    .where(RawDataFileMetadata.file_id.in_(list(all_file_ids)))
                    .values(parse_status=ParseStatusEnum.FINISHED)
                )

    # ------------------------------------------------------------------
    # Fact 表写入（委托基类 merge-by-PK）
    # ------------------------------------------------------------------

    def _insert_auto_fact_data(self, processed_rows: dict[str, list]) -> ETLResult:
        """写入自动解析流事实数据。"""
        from operator import itemgetter

        result = ETLResult(success=True)
        table_keys = AutoELTService.TRANSFORM_TABLE_CHOICES
        fact_data = [processed_rows.get(k) for k in table_keys]
        if not any(fact_data):
            result.success = True
            result.message = "没有数据需要处理"
            return result
        
        record_ids = None
        with self._db_manager.write_session() as session:
            swim_training_data = fact_data[0]
            if swim_training_data:
                record_ids = list(map(itemgetter("training_record_id"), swim_training_data))
                insert_training = get_upsert_stmt(session, swim_training_data,
                                                FactSwimTraining,
                                                ["training_record_id"], "do_update")
                _res = session.execute(insert_training)
                result.processed = _res.rowcount
                result.skipped = len(swim_training_data) - result.processed

            seg_data = fact_data[1]
            if seg_data:
                if record_ids is None:
                    record_ids = set(map(itemgetter("training_record_id"), seg_data))
                self._merge_fact_segments(session, record_ids, seg_data)
                result.processed = len(record_ids)

            hr_data = fact_data[2]
            if hr_data:
                if record_ids is None:
                    record_ids = set(map(itemgetter("training_record_id"), hr_data))
                self._merge_fact_hr_zones(session, record_ids, hr_data)
                result.processed = len(record_ids)

            sample_data = fact_data[4]
            if sample_data:
                if record_ids is None:
                    record_ids = set(map(itemgetter("training_record_id"), sample_data))
                self._merge_fact_samples(session, record_ids, sample_data)
                result.processed = len(record_ids)

            event_data = fact_data[3]
            if event_data:
                if record_ids is None:
                    record_ids = set(map(itemgetter("training_record_id"), event_data))
                self._merge_fact_events(session, record_ids, event_data)
                result.processed = len(record_ids)

        return result

    def process_auto_sessions(self, start_date: str, end_date: str,
                              batch_size: int = 0, choices: list = [],
                              force: bool = False) -> ETLResult:
        """
        处理自动解析数据流：raw_data → processed_data 维度模型。

        与 ELTService.process_raw_sessions 平行，数据源为 raw_data_swim_session 等，
        主表按 training_record_id 幂等 upsert，子表使用 merge-by-PK 策略（复用已有主键）。

        Args:
            force: 强制模式，对「已确认」和「已完成」的会话都执行 ELT（默认仅「已确认」）
        """
        result = ETLResult()
        try:
            choices = set(choices)
            len_choices = len(choices)
            result.message = "No data to process"
            for items in self.load_auto_sessions(start_date, end_date, batch_size, force=force):
                processed_rows = self.transform_auto_sessions(items, choices)
                _r = self._insert_auto_fact_data(processed_rows)
                if _r.processed > 0 and len_choices == 3:
                    self._update_completion_status(items)
                result.processed += _r.processed
                result.skipped += _r.skipped
            if result.processed > 0 and len_choices == 3:
                last_session = items[-1]
                last_record_date = last_session.get("record_date")
                result.last_processed_record_date = (
                    last_record_date.strftime("%Y-%m-%d %H:%M:%S")
                    if isinstance(last_record_date, datetime) else last_record_date
                )
            else:
                result.last_processed_record_date = None
            result.message = (
                "Processed auto sessions from {} to {}, processed {} rows, "
                "skipped {} rows.".format(start_date, end_date,
                                            result.processed, result.skipped)
            )
            result.success = True
        except Exception as e:
            result.failed = result.processed + result.skipped
            result.last_processed_record_date = None
            eid = generate_error_id()
            logger.exception("[%s] process_auto_sessions failed: %s", eid, e)
            result.message = f"process_auto_sessions failed [{eid}]"

        return result
