"""
src/swim_mcp/services/agg_service.py

Aggregation Service: Aggregate processed_data into analytics_data
"""
from ..db.models import (
    AnaMonthlySummary,
    AnaWeeklySummary,
    AnaPersonalBaselineMetrics,
    FactSwimTraining,
    DimDate,
    DimSwimStyles,
    DimSwimCombinations,
    DimTrainingPlans,
    DimTrainingTypes
)
from ..db.engine import DatabaseManager
from ..db.utils import get_upsert_stmt
from ..utils.llm import OpenAIMonthlyAnalyzer
from sqlalchemy import select
from enum import Enum
from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from ..utils.metric_calculate import (
    compute_avg_heart_rate_from_records,
    compute_avg_pace_from_records,
    compute_distance_distribution_from_records,
    compute_avg_stroke_distance_from_records
)
from ..utils.logger import setup_logger, generate_error_id
from typing import Generator
import pandas as pd
import calendar

logger = setup_logger(__name__)


@dataclass
class AggResult:
    """
    Aggregation Result
    """
    success: bool = False
    processed: int = 0
    skipped: int = 0
    message: str = ""


class AggService:
    """
    Aggregation Service: Aggregate processed_data into analytics_data
    """
    def __init__(self,  db_manager: DatabaseManager):
        self._db_manager = db_manager

    def _fetch_training_data(self, conditions: list) -> list[dict]:
        """
        Fetch all training sessions for a given period.

        Args:
            conditions (list): List of conditions.
        
        Returns:
            list[dict]: List of training sessions.
        """
        stmt = select(
            FactSwimTraining.training_record_id,
            FactSwimTraining.style_id,
            FactSwimTraining.distance_meters,
            FactSwimTraining.total_duration_seconds,
            FactSwimTraining.moving_time_seconds,
            FactSwimTraining.avg_pace_seconds_per_100m,
            FactSwimTraining.stroke_count,
            FactSwimTraining.stroke_distance,
            FactSwimTraining.stroke_rate,
            FactSwimTraining.swolf_raw,
            FactSwimTraining.swolf_normalized_25m,
            FactSwimTraining.avg_heart_rate,
            FactSwimTraining.max_heart_rate,
            FactSwimTraining.calories_burned,
            FactSwimTraining.pool_length,
            FactSwimTraining.personal_feeling,
            DimDate.full_date,
            DimDate.week_of_year,
            DimDate.day_of_week,
            DimSwimStyles.style_name,
            DimSwimCombinations.combination_name.label("medley_style_name"),
            DimTrainingTypes.training_type_name,
            DimTrainingTypes.training_purpose,
            DimTrainingPlans.training_plan_name,
        ).select_from(FactSwimTraining).join(
            DimDate,
            FactSwimTraining.date_id == DimDate.date_id
        ).join(
            DimSwimStyles,
            FactSwimTraining.style_id == DimSwimStyles.style_id
        ).outerjoin(
            DimSwimCombinations,
            FactSwimTraining.medley_style_id == DimSwimCombinations.combination_id
        ).outerjoin(
            DimTrainingTypes,
            FactSwimTraining.training_type_id == DimTrainingTypes.training_type_id
        ).outerjoin(
            DimTrainingPlans,
            FactSwimTraining.training_plan_id == DimTrainingPlans.training_plan_id
        ).where(
            *conditions
        ).order_by(
            DimDate.full_date.asc()
        )

        result = []
        with self._db_manager.read_session() as reader:
            for row in reader.execute(stmt).mappings():
                result.append({k: (v.value if isinstance(v, Enum) else v) for k,v in row.items()})
        return result
    

class WeeklyAggService(AggService):
    """
    Weekly aggregation service.
    """
    def generate_weekly_summary(self, start_date: date, end_date: date) -> AggResult:
        """
        Generate weekly summary for a given period.

        Args:
            start_date (date): Start date of the period.
            end_date (date): End date of the period.
        
        Returns:
            AggResult: Aggregation result.
        """
        result = AggResult()
        if start_date > end_date:
            result.message = f"start_date {start_date} must be <= end_date {end_date}!"
            return result
        
        start_weekday = start_date.isocalendar()[2]
        end_weekday = end_date.isocalendar()[2]
        if start_weekday != 1 or end_weekday != 7:
            result.message = f"Invalid week date range! Should be Monday to Sunday!"
            return result
            
        query_conditions = [
            DimDate.full_date >= start_date.strftime("%Y-%m-%d"),
            DimDate.full_date <= end_date.strftime("%Y-%m-%d")
        ]
        try:
            sessions = self._fetch_training_data(query_conditions)
            summaries = self._agg_weekly_summary(sessions)
            if not summaries:
                result.success = True
                result.message = "No weekly summary generated!"
                return result
            expected_count = len(summaries)
            with self._db_manager.write_session() as session:
                stmt = get_upsert_stmt(session, summaries, AnaWeeklySummary,
                                    ["start_date","end_date"], "do_update")
                cursor_result = session.execute(stmt)
                result.success = True
                result.processed = cursor_result.rowcount
                result.skipped = expected_count - cursor_result.rowcount
                result.message = f"Successfully generated weekly summary from {start_date} to {end_date}."
                result.message += f"processed {result.processed} rows, skipped {result.skipped} rows."
        except Exception as e:
            eid = generate_error_id()
            logger.exception("[%s] generate_weekly_summary failed: %s", eid, e)
            result.message = f"generate_weekly_summary failed [{eid}]"

        return result

    def _agg_weekly_summary(self, sessions: list[dict]) -> list[dict]:
        """
        Aggregate weekly summary for a given period.
        
        Args:
            sessions (list[dict]): List of training sessions.
            
        Returns:
            list[dict]: List of weekly summary.
        """
        result = []
        if sessions:
            sessions_df = pd.DataFrame(sessions)
            sessions_df["full_date"] = pd.to_datetime(sessions_df["full_date"])
            for week_end, week_group in sessions_df.resample("W",
                                                        on="full_date",
                                                        label="right",
                                                        closed="right"):
                week_start = week_end - pd.Timedelta(days=6)
                if week_group.empty:
                    continue
                total_distance, distance_counts = compute_distance_distribution_from_records(week_group)
                summary = {
                    "start_date": week_start, 
                    "end_date": week_end,
                    "total_sessions": len(week_group),
                    "total_distance": total_distance,
                    "total_duration": round(float(week_group["total_duration_seconds"].sum()), 2),
                    "total_moving_duration": round(float(week_group["moving_time_seconds"].sum()), 2),
                    "total_calories": int(week_group["calories_burned"].sum()),
                    "avg_pace_sec_per_100m": compute_avg_pace_from_records(week_group) or 0.0,
                    "avg_heart_rate": compute_avg_heart_rate_from_records(week_group) or 0,
                    "training_days": week_group["full_date"].nunique(),
                    "stroke_summary": [],
                    "distance_sessions_distribution": distance_counts
                }
                for stroke, sub_group in week_group.groupby("style_name"):
                    if sub_group.empty:
                        continue
                    summary["stroke_summary"].append(
                        {
                            "stroke": stroke,
                            "sessions": len(sub_group),
                            "distance": int(sub_group["distance_meters"].sum()),
                            "avg_stroke_distance_cm": compute_avg_stroke_distance_from_records(sub_group)
                        }
                    )
                result.append(summary)
        return result


class MonthlyAggService(AggService):
    """
    Monthly aggregation service.
    """
    def __init__(self,  db_manager: DatabaseManager,
                 llm_api_key: str, llm_base_url: str,
                 llm_model_name: str, llm_streaming: bool = False):
        super().__init__(db_manager)
        self._llm_model_name = llm_model_name
        self._monthly_analyzer = OpenAIMonthlyAnalyzer(
            api_key=llm_api_key,
            base_url=llm_base_url,
            model_name=llm_model_name,
            is_stream=llm_streaming
        )

    def generate_monthly_summary(self, start_date: date, end_date: date) -> AggResult:
        """
        Generate monthly summary for a given period.
        
        Arguments:
            start_date {date} -- Start date
            end_date {date} -- End date
        
        Returns:
            AggResult -- Aggregation result
        """
        result = AggResult()
        if start_date > end_date:
            result.message = f"start_date {start_date} must be <= end_date {end_date}!"
            return result
        
        end_last_day = calendar.monthrange(end_date.year, end_date.month)[1]
        if start_date.day != 1 or end_date.day != end_last_day:
            result.message = f"Invalid month date range! Should be first day of month to last day of month!"
            return result
        
        query_conditions = [
            DimDate.full_date >= start_date.strftime("%Y-%m-%d"),
            DimDate.full_date <= end_date.strftime("%Y-%m-%d")
        ]
        try:
            datas = self._fetch_training_data(query_conditions)
            summaries = self._agg_monthly_summary(datas)
            if not summaries:
                result.success = True
                result.message = "No monthly summary generated!"
                return result
            expected_count = len(summaries)
            with self._db_manager.write_session() as session:
                stmt = get_upsert_stmt(session, summaries, AnaMonthlySummary,
                                    ["month_date"], "do_update")
                cursor_result = session.execute(stmt)
                result.success = True
                result.processed = cursor_result.rowcount
                result.skipped = expected_count - cursor_result.rowcount
                result.message = f"Successfully generated monthly summary from {start_date} to {end_date}."
                result.message += f" processed {result.processed} rows, skipped {result.skipped} rows."
        except Exception as e:
            eid = generate_error_id()
            logger.exception("[%s] generate_monthly_summary failed: %s", eid, e)
            result.message = f"generate_monthly_summary failed [{eid}]"

        return result
    
    def _agg_monthly_summary(self, sessions: list[dict]) -> list[dict]:
        """
        Aggregate monthly summary for a given period.
        
        Arguments:
            sessions {list[dict]} -- Sessions
        
        Returns:
            list[dict] -- Monthly summary
        """
        result = []
        if sessions:
            sessions_df = pd.DataFrame(sessions)
            sessions_df["full_date"] = pd.to_datetime(sessions_df["full_date"])
            for month_end, month_group in sessions_df.resample("ME",
                                                        on="full_date",
                                                        label="right",
                                                        closed="right"):
                if month_group.empty:
                    continue
                month_start = date(month_end.year, month_end.month, 1)
                total_sessions = len(month_group)
                month_weeks = month_end.day // 7
                # 核心：去重后计算间隔
                unique_dates = month_group["full_date"].drop_duplicates().sort_values()
                
                if len(unique_dates) <= 1:
                    max_interval_days = 0
                else:
                    max_interval_days = int(unique_dates.diff().dt.days.max())
                total_distance, distance_counts = compute_distance_distribution_from_records(month_group)
                summary = {
                    "month_date": month_start, 
                    "total_sessions": total_sessions,
                    "training_days": month_group["full_date"].nunique(),
                    "total_distance": total_distance,
                    "total_duration": round(float(month_group["total_duration_seconds"].sum()),2),
                    "total_moving_duration": round(float(month_group["moving_time_seconds"].sum()),2),
                    "total_calories": int(month_group["calories_burned"].sum()),
                    "avg_heart_rate": compute_avg_heart_rate_from_records(month_group),
                    "avg_training_frequency_per_week": round(total_sessions/month_weeks,1),
                    "max_interval_days": max_interval_days,
                    "distance_sessions_distribution": distance_counts,
                    "stroke_summary": self._agg_monthly_stroke_summary(month_group),
                    "training_day_distribution": self._agg_monthly_day_distribution(unique_dates),
                    "pace_trend_analysis": "",
                    "progress_highlights": "",
                    "existing_issues": "",
                    "analysis_generated_at": datetime.now(),
                    "analysis_model_version": self._llm_model_name
                }
                summary.update(self._get_llm_monthly_comment(month_group))

                result.append(summary)

        return result
    
    def _agg_monthly_stroke_summary(self, month_group: pd.DataFrame) -> dict:
        """
        Aggregate monthly stroke summary for a given month.
        
        Args:
            month_group (pd.DataFrame): Monthly training data.
        
        Returns:
            dict: Monthly stroke summary.
        """
        result = []
        for stroke, sub_group in month_group.groupby("style_name"):
            if sub_group.empty:
                continue
            result.append({
                "stroke": stroke,
                "sessions": len(sub_group),
                "distance": int(sub_group["distance_meters"].sum()),
                "avg_stroke_distance_cm": compute_avg_stroke_distance_from_records(sub_group)
            })

        return result
    
    def _agg_monthly_day_distribution(self, unique_dates: pd.Series) -> dict:
        """
        计算月度训练日分布（每个星期几有多少个训练日）。
        同一天多次训练只算一次。

        Arguments:
            unique_dates {pd.Series} -- 训练日列表
        
        Returns:
            dict -- 训练日分布
        """
        week_days = unique_dates.dt.day_name().str.lower()
        return week_days.value_counts().to_dict()

    def _get_llm_monthly_comment(self, month_group: pd.DataFrame) -> dict:
        """
        Generate monthly comment for a given month data from LLM.

        Arguments:
            month_group {pd.DataFrame} -- Month data

        Returns:
            dict -- Monthly comment
        """
        return self._monthly_analyzer.analyze(month_group.to_dict(orient="records"))


@dataclass
class PersonalBaselineMetrics:
    stroke: str
    distance: int
    pool_length: str
    best_time_seconds: float
    best_time_date: date
    best_time_session_id: str
    best_pace_sec_per_100m: float
    best_swolf: int
    best_time_training_type: str
    best_moving_time_seconds: float
    best_moving_time_date: date
    best_moving_time_session_id: str
    metric_id: int | None = None
    updated_at: datetime | None = None

    def to_dict(self, excludes: list[str]=[]) -> dict:
        """
        Convert to dict.

        Args:
            excludes (list[str], optional): Excludes. Defaults to [].

        Returns:
            dict: Dict
        """
        _dict = asdict(self)
        if excludes:
            for exclude in excludes:
                _dict.pop(exclude, None)
        return _dict


@dataclass
class QueryAlternativeKeys:
    strokes: list[str] = field(default_factory=list)
    distances: list[int] = field(default_factory=list)
    pool_lengths: list[str] = field(default_factory=list)


class PersonalBaselineAggService(AggService):
    """
    Aggregate personal best metrics.
    """
    def _check_and_update_pb(
        self, 
        alternative_records: dict[str, PersonalBaselineMetrics],
        query_alternative_keys: QueryAlternativeKeys
    ) -> AggResult:
        """
        check and update personal best

        Args:
            alternative_records (dict[str, PersonalBaselineMetrics]): Alternative records
            query_alternative_keys (QueryAlternativeKeys): Query alternative keys

        Returns:
            AggResult: Aggregation result
        """
        result = AggResult()
        if not alternative_records:
            result.success = True
            result.message = "No personal best records found."
            return result
        unique_keys = list(alternative_records.keys())
        alternatives = list(alternative_records.values())
        batch_size = 10
        pb_metrics_insert = []
        pb_metrics_update = []

        for i in range(0, len(unique_keys), batch_size):
            strokes = set(query_alternative_keys.strokes[i:i+batch_size])
            distances = set(query_alternative_keys.distances[i:i+batch_size])
            pool_lengths = set(query_alternative_keys.pool_lengths[i:i+batch_size])
            pb_metrics = self._query_baseline_metrics(strokes, distances, pool_lengths)
            if not pb_metrics:
                pb_metrics_insert += [r.to_dict(['metric_id','updated_at']) for r in alternatives[i:i+batch_size]]
            else:
                for key in unique_keys[i:i+batch_size]:
                    if key not in pb_metrics:
                        pb_metrics_insert.append(alternative_records[key].to_dict(['metric_id','updated_at']))
                    else:
                        alternative = alternative_records[key]
                        best = pb_metrics[key]
                        need_update = False
                        if alternative.best_time_seconds < best.best_time_seconds:
                            need_update = True
                            best.best_time_seconds = alternative.best_time_seconds
                            best.best_time_date = alternative.best_time_date
                            best.best_time_session_id = alternative.best_time_session_id
                            best.best_pace_sec_per_100m = alternative.best_pace_sec_per_100m
                            best.best_swolf = alternative.best_swolf
                            best.best_time_training_type = alternative.best_time_training_type
                            best.updated_at = datetime.now()

                        if alternative.best_moving_time_seconds < best.best_moving_time_seconds:
                            need_update = True
                            best.best_moving_time_seconds = alternative.best_moving_time_seconds
                            best.best_moving_time_date = alternative.best_moving_time_date
                            best.best_moving_time_session_id = alternative.best_moving_time_session_id
                            best.updated_at = datetime.now()
                        
                        if need_update:
                            pb_metrics_update.append(asdict(best))
        
        result.message = "No personal best records need to update."
        expected_count = len(alternative_records)
        if pb_metrics_insert:
            with self._db_manager.write_session() as session:
                stmt = get_upsert_stmt(session, pb_metrics_insert, AnaPersonalBaselineMetrics)
                cursor_result = session.execute(stmt)
                result.processed += cursor_result.rowcount
                result.message = "Personal best records updated successfully."

        if pb_metrics_update:
            with self._db_manager.write_session() as session:
                update_columns = ["best_time_seconds",
                                    "best_time_date",
                                    "best_time_session_id",
                                    "best_pace_sec_per_100m",
                                    "best_swolf",
                                    "best_time_training_type",
                                    "best_moving_time_seconds",
                                    "best_moving_time_date",
                                    "best_moving_time_session_id",
                                    "updated_at"]
                stmt = get_upsert_stmt(session, pb_metrics_update, AnaPersonalBaselineMetrics,
                                    ["metric_id"], "do_update", update_columns)
                cursor_result = session.execute(stmt)
                result.processed += cursor_result.rowcount           
                result.message = f"Personal best records updated successfully."
        result.skipped = expected_count - result.processed
        result.message += f" {result.processed} records processed, {result.skipped} records skipped."
        result.success = True
            
        return result

    def calculate_by_period(self, period_start: date, 
                            period_end: date,
                            batch_size: int=0) -> AggResult:
        """
        Calculate personal best metrics by period.

        Args:
            period_start (date): Period start date.
            period_end (date): Period end date.
            batch_size (int, optional): Batch size. Defaults to 0.
        """
        result = AggResult()
        query_conditions = []
        if period_start:
            query_conditions.append(DimDate.full_date >= period_start.strftime("%Y-%m-%d"))
        if period_end:
            query_conditions.append(DimDate.full_date <= period_end.strftime("%Y-%m-%d"))
        _len_conditions = len(query_conditions)
        if _len_conditions < 1:
            result.message = "start_date and end_date must be specified."
            return result
        if _len_conditions == 2 and period_start > period_end:
            result.message = f"start_date {period_start} must be <= end_date {period_end}"
            return result
        
        best_alternative_records = {}
        alternative_keys = QueryAlternativeKeys()
        try:
            for alternative_records in self._query_baseline_alternative_records(query_conditions, batch_size):
                for key, alternative in alternative_records.items():
                    if key not in best_alternative_records:
                        best_alternative_records[key] = alternative
                        alternative_keys.strokes.append(alternative.stroke)
                        alternative_keys.distances.append(alternative.distance)
                        alternative_keys.pool_lengths.append(alternative.pool_length)
                    else:
                        best_copy = best_alternative_records[key]
                        if alternative.best_time_seconds < best_copy.best_time_seconds:
                            best_alternative_records[key].best_time_seconds = alternative.best_time_seconds
                            best_alternative_records[key].best_time_date = alternative.best_time_date
                            best_alternative_records[key].best_time_session_id = alternative.best_time_session_id
                            best_alternative_records[key].best_pace_sec_per_100m = alternative.best_pace_sec_per_100m
                            best_alternative_records[key].best_swolf = alternative.best_swolf
                            best_alternative_records[key].best_time_training_type = alternative.best_time_training_type

                        if alternative.best_moving_time_seconds < best_copy.best_moving_time_seconds:
                            best_alternative_records[key].best_moving_time_seconds = alternative.best_moving_time_seconds
                            best_alternative_records[key].best_moving_time_date = alternative.best_moving_time_date
                            best_alternative_records[key].best_moving_time_session_id = alternative.best_moving_time_session_id
            
            result = self._check_and_update_pb(best_alternative_records, alternative_keys)
        except Exception as e:
            eid = generate_error_id()
            logger.exception("[%s] calculate_by_period failed: %s", eid, e)
            result.message = f"calculate_by_period failed [{eid}]"

        return result

    def calculate_by_record_ids(self, record_ids: list[str]) -> AggResult:
        """
        Calculate personal best metrics by record ids.
        
        Args:
            record_ids (list[str]): Record ids.
        
        Returns:
            AggResult: Aggregation result.
        """
        best_alternative_records = {}
        alternative_keys = QueryAlternativeKeys()
        batch_size = 10
        try:
            for i in range(0, len(record_ids), batch_size):
                query_conditions = [
                    FactSwimTraining.training_record_id.in_(record_ids[i:i+batch_size])
                ]
                for alternative_records in self._query_baseline_alternative_records(query_conditions, 0):
                    for key, alternative in alternative_records.items():
                        if key not in best_alternative_records:
                            best_alternative_records[key] = alternative
                            alternative_keys.strokes.append(alternative.stroke)
                            alternative_keys.distances.append(alternative.distance)
                            alternative_keys.pool_lengths.append(alternative.pool_length)
                        else:
                            best_copy = best_alternative_records[key]
                            if alternative.best_time_seconds < best_copy.best_time_seconds:
                                best_alternative_records[key].best_time_seconds = alternative.best_time_seconds
                                best_alternative_records[key].best_time_date = alternative.best_time_date
                                best_alternative_records[key].best_time_session_id = alternative.best_time_session_id
                                best_alternative_records[key].best_pace_sec_per_100m = alternative.best_pace_sec_per_100m
                                best_alternative_records[key].best_swolf = alternative.best_swolf
                                best_alternative_records[key].best_time_training_type = alternative.best_time_training_type

                            if alternative.best_moving_time_seconds < best_copy.best_moving_time_seconds:
                                best_alternative_records[key].best_moving_time_seconds = alternative.best_moving_time_seconds
                                best_alternative_records[key].best_moving_time_date = alternative.best_moving_time_date
                                best_alternative_records[key].best_moving_time_session_id = alternative.best_moving_time_session_id

            result = self._check_and_update_pb(best_alternative_records, alternative_keys)
        except Exception as e:
            eid = generate_error_id()
            logger.exception("[%s] calculate_by_record_ids failed: %s", eid, e)
            result.message = f"calculate_by_record_ids failed [{eid}]"
        
        return result

    def _query_baseline_metrics(
            self,
            strokes: list[str],
            distances: list[int],
            pool_lengths: list[str]
        ) -> dict[str,PersonalBaselineMetrics]:
        """
        Query personal best metrics.

        Args:
            conditions (list): Query conditions.

        Returns:
            dict[str,PersonalBaselineMetrics]: Personal best metrics.
        """
        stmt = select(AnaPersonalBaselineMetrics).where(
            AnaPersonalBaselineMetrics.stroke.in_(strokes),
            AnaPersonalBaselineMetrics.distance.in_(distances),
            AnaPersonalBaselineMetrics.pool_length.in_(pool_lengths)
        ).order_by(
            AnaPersonalBaselineMetrics.metric_id.asc()
        )
        result = {}
        with self._db_manager.read_session() as session:
            for row in session.scalars(stmt):
                record = PersonalBaselineMetrics(**row.to_dict(exclude=["created_at"]))
                result[self._get_unique_key(record)] = record

        return result
    
    def _get_unique_key(self, record: PersonalBaselineMetrics) -> str:
        """
        Get unique key for a given record.
        
        Args:
            record (PersonalBaselineMetrics): Record.
        
        Returns:
            str: Unique key.
        """
        return f"{record.stroke}_{record.distance}_{record.pool_length}"
    
    def _query_baseline_alternative_records(
        self, conditions: list,
        batch_size=0
    ) -> Generator[dict[str,PersonalBaselineMetrics],None, None]:
        """
        Query personal best alternative records.
        
        Args:
            conditions (list): Query conditions.
        
        Returns:
            dict[str,PersonalBaselineMetrics]: Personal best alternative records.
        """
        stmt = select(
            FactSwimTraining.training_record_id,
            FactSwimTraining.distance_meters,
            FactSwimTraining.total_duration_seconds,
            FactSwimTraining.moving_time_seconds,
            FactSwimTraining.avg_pace_seconds_per_100m,
            FactSwimTraining.swolf_raw,
            FactSwimTraining.pool_length,
            DimDate.full_date,
            DimSwimStyles.style_name,
            DimSwimCombinations.is_official_medley,
            DimTrainingTypes.training_type_name,
            DimTrainingTypes.activity_category
        ).select_from(FactSwimTraining).join(
            DimDate,
            FactSwimTraining.date_id == DimDate.date_id
        ).join(
            DimSwimStyles,
            FactSwimTraining.style_id == DimSwimStyles.style_id
        ).outerjoin(
            DimSwimCombinations,
            FactSwimTraining.medley_style_id == DimSwimCombinations.combination_id
        ).outerjoin(
            DimTrainingTypes,
            FactSwimTraining.training_type_id == DimTrainingTypes.training_type_id
        ).where(
            *conditions,
            FactSwimTraining.distance_meters > 0,
            FactSwimTraining.total_duration_seconds > 0,
            FactSwimTraining.moving_time_seconds > 0,
        ).order_by(
            FactSwimTraining.training_record_id.asc()
        )

        with self._db_manager.read_session() as session:
            if batch_size > 0:
                stmt = stmt.execution_options(yield_per=batch_size)
            for result in session.execute(stmt).mappings().partitions():
                records ={}
                for row in result:
                    activity_category = row.activity_category.value if isinstance(row.activity_category, Enum) else row.activity_category
                    pool_length = row.pool_length.value if isinstance(row.pool_length, Enum) else row.pool_length
                    record_date = pd.to_datetime(row.full_date).date()
                    record = PersonalBaselineMetrics(
                                stroke=row.style_name,
                                distance=row.distance_meters,
                                pool_length=pool_length,
                                best_time_seconds=row.total_duration_seconds,
                                best_time_date=record_date,
                                best_time_session_id=row.training_record_id,
                                best_pace_sec_per_100m=row.avg_pace_seconds_per_100m,
                                best_swolf=row.swolf_raw,
                                best_time_training_type=row.training_type_name,
                                best_moving_time_seconds=row.moving_time_seconds,
                                best_moving_time_date=record_date,
                                best_moving_time_session_id=row.training_record_id
                            )
                    if activity_category == "持续游":
                        if row.is_official_medley is None or row.is_official_medley == True:
                            records[self._get_unique_key(record)] = record
                yield records
