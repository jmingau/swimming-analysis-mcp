"""
ELT Service: raw_data.personal_swimming_data → processed_data fact

Flow:
    1. Fetch unprocessed raw sessions
    2. Ensure dim_date row exists for each session date
    3. Resolve FK IDs (style, pool, training_type)
    4. Transform and insert into fact_swim_training, fact_swim_segment and fact_heart_rate_zone

Usage:
    svc = ELTService(db_manager, llm_api_key, llm_base_url, llm_model_name)
    result = svc.process_raw_sessions(start_date, end_date, 100)
"""
from typing import Generator
from dataclasses import dataclass
from sqlalchemy import select, delete
from ..db.engine import DatabaseManager
from ..db.models.raw_data import (
    RawPersonalSwimmingData,
)
from ..db.models.processed_data import (
    FactSwimSegment,
    FactHeartRateZone,
    FactSwimTraining
)
from ..db.utils import get_upsert_stmt
from ..utils.elt import (
    FactSwimSegmentTransformer,
    FactSwimTrainingTransformer,
    FactHeartRateZoneTransformer,
    FactSwimTrainingMap,
    FactSwimSegmentMap,
    FactHeartRateZoneMap,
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
# ELT Service
# ---------------------------------------------------------------------------

class ELTService:
    """
    Upload swiming data into raw_data.personal_swimming_data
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
        self._db_manager = db_manager
        self._llm_api_key = llm_api_key
        self._llm_base_url = llm_base_url
        self._llm_model_name = llm_model_name
        self._llm_streaming = llm_streaming
        self._llm_batch_size = llm_batch_size
        self._fact_tables = {
            "swim_segment": FactSwimSegment,
            "swim_training": FactSwimTraining,
            "swim_heart_rate_zone": FactHeartRateZone
        }

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def upload_raw_sessions(self, raw_rows: list[dict], chunk_size: int=1000) -> ETLResult:
        """
        上传游泳记录到原始数据表

        Args:
            raw_rows: 包含原始游泳记录的列表，游泳记录格式如下：
                {
                    "record_date": "2023-07-01 17:00:00",
                    "swimming_style": "自由泳",
                    "medley_style": "",
                    "training_type": "综合训练",
                    "training_plan": "综合训练计划",
                    "duration": "01'50",
                    "distance": 100,
                    "average_pace": "1'50",
                    "stroke_rate": 100,
                    "stroke_distance": 10,
                    "stroke_count": 100,
                    "calorie_burnt": 50,
                    "average_heart_rate": 100,
                    "max_heart_rate": 130,
                    "min_heart_rate": 80,
                    "pool_length": "50m",
                    "swolf": 100,
                    "heart_rate_zone_distribution": ">159 : 0%, 00.0\n150 - 159 : 0%, 00.0\n141 - 150 : 0%, 00.0\n132 - 141 : 10%, 41.6\n<132 : 90%, 05'51",
                    "moving_time": "01'50",
                    "rest_time": "",
                    "tss": 100,
                    "epoc": 100,
                    "pte": 0.5,
                    "temperature": 30,
                    "personal_feeling": "good",
                    "remark": ""
                }
            chunk_size: Number of rows to insert in each chunk
        """
        result = ETLResult()
        expected_count = len(raw_rows)
        try:
            with self._db_manager.write_session() as session:
                for i in range(0, expected_count, chunk_size):
                    chunk = raw_rows[i:i+chunk_size]
                    insert_stmt = get_upsert_stmt(session, chunk,
                                                RawPersonalSwimmingData, 
                                                ["record_date"],
                                                'do_update')
                    cursor_result = session.execute(insert_stmt)
                    result.processed += cursor_result.rowcount
                    if i > 0 and i % (chunk_size * 10) == 0:
                        session.flush()
            result.skipped = expected_count - result.processed
            result.success = True
            result.message = f"Processed {result.processed} rows, skipped {result.skipped} rows"
        except Exception as e:
            result.failed = expected_count
            eid = generate_error_id()
            logger.exception("[%s] upload_raw_sessions failed: %s", eid, e)
            result.message = f"upload_raw_sessions failed [{eid}]"
        return result
    
    def load_raw_sessions(self, start_date: str, end_date: str,
                           batch_size=0) -> Generator[list[dict],None, None]:
        """
        Load raw sessions from raw_data.personal_swimming_data

        Args:
            start_date: Start date of the range to load
            end_date: End date of the range to load
            batch_size: Number of rows to load in each batch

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
        if not conditions:
            raise ValueError("Invalid date range")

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
            choices: enum [swim_training, swim_segment, swim_heart_rate_zone], Which fact models need to be transformed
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
            "epoc": 'epoc', "pte": 'pte',
            "pool_length": 'pool_length', "personal_feeling": 'personal_feeling'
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
                   

    def insert_processed_sessions(self, processed_rows: dict[str, list]) -> ETLResult:
        """
        Insert processed sessions into the processed_data dimensional model.

        Args:
            processed_rows: Processed sessions, look like this:
                {
                    "swim_training": [
                        {
                            "training_record_id": "2023-07-01",
                            "date_id": "2023-07-01",
                            "training_type_id": "swim",
                            "training_plan_id": "none",
                            "style_id": "freestyle",
                            "medley_style_id": "none",
                        }
                    ],
                    "swim_segment": [
                        {
                            "training_record_id": "2023-07-01",
                            "segment": "1",
                            "distance_meters": "100",
                            "medley_style_name": "none",
                            "style_name": "freestyle",
                            "pool_length": "25"
                        }
                    ],
                    "swim_heart_rate_zone": [
                        {
                            "training_record_id": "2023-07-01",
                            "heart_rate_zone": "1",
                            "total_duration": "100"
                        }
                    ]
                }

        Return:
            ETLResult,object as follow:
                {
                    "processed": 1000,
                    "skipped": 0,
                    "failed": 0,
                    "last_processed_record_date": "2023-07-01"
                }
        """
        from operator import itemgetter

        result = ETLResult()
        chunk_size = 1000
        swim_training_data = processed_rows.get('swim_training')
        if not swim_training_data:
            result.success = True
            result.message = "没有数据需要处理"
            return result
        with self._db_manager.write_session() as session:
            record_ids = list(map(itemgetter("training_record_id"), swim_training_data))
            insert_training = get_upsert_stmt(session, 
                                              swim_training_data,
                                              FactSwimTraining, 
                                              ["training_record_id"],
                                              "do_update")
            _res = session.execute(insert_training)
            if _res.rowcount > 0:
                for table in ["swim_segment", "swim_heart_rate_zone"]:
                    table_data = processed_rows.get(table)
                    if not table_data:
                        continue
                    expected_count = len(table_data)
                    model = self._fact_tables[table]
                    _del_column = getattr(model, "training_record_id")
                    delete_stmt = delete(model).where(_del_column.in_(record_ids))
                    session.execute(delete_stmt)
                    
                    for i in range(0, expected_count, chunk_size):
                        chunk = table_data[i:i+chunk_size]
                        insert_stmt = get_upsert_stmt(session, chunk, model)
                        session.execute(insert_stmt)
                        if i > 0 and i % (chunk_size * 10) == 0:
                            session.flush()
            result.processed += _res.rowcount
            result.skipped = len(swim_training_data) - result.processed                 

        return result

    def process_raw_sessions(self, start_date: str, end_date: str,
                             batch_size=0, choices: list=[]) -> ETLResult:
        """
        Process raw sessions into the processed_data dimensional model.
        """
        result = ETLResult()
        try:
        # load raw sessions
            result.message = "No data to process"
            for raw_rows in self.load_raw_sessions(start_date, end_date, batch_size):
                # transform raw sessions
                processed_rows = self.transform_raw_sessions(raw_rows, choices)
                # insert processed sessions
                _r = self.insert_processed_sessions(processed_rows)
                result.processed += _r.processed
                result.skipped += _r.skipped
                last_record_date = raw_rows[-1]["record_date"]
                result.last_processed_record_date = last_record_date.strftime("%Y-%m-%d %H:%M:%S") \
                    if isinstance(last_record_date, datetime) else last_record_date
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
