"""
src/swim_mcp/services/agg_service.py

Aggregation Service: Aggregate processed_data into analytics_data
"""
from ..db.models import (
    AnaMonthlySummary,
    AnaWeeklySummary,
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
from dataclasses import dataclass
from datetime import date, datetime
from ..utils.metric_calculate import (
    compute_avg_heart_rate_from_records,
    compute_avg_pace_from_records,
    compute_avg_swolf_from_records,
    compute_distance_distribution_from_records
)
import pandas as pd
import calendar


@dataclass
class AggResult:
    """
    Aggregation Result
    """
    processed: int = 0
    skipped: int = 0


class AggService:
    """
    Aggregation Service: Aggregate processed_data into analytics_data
    """
    def __init__(self,  db_manager: DatabaseManager,
                 llm_api_key: str, llm_base_url: str,
                 llm_model_name: str, llm_streaming: bool = False):
        self._db_manager = db_manager
        self._llm_model_name = llm_model_name
        self._monthly_analyzer = OpenAIMonthlyAnalyzer(
            api_key=llm_api_key,
            base_url=llm_base_url,
            model_name=llm_model_name,
            is_stream=llm_streaming
        )

    def generate_weekly_summary(self, start_date: date, end_date: date) -> AggResult:
        """
        Generate weekly summary for a given period.
        """
        if start_date > end_date:
            raise ValueError(f"start_date {start_date} must be <= end_date {end_date}")
        
        start_weekday = start_date.isocalendar()[2]
        end_weekday = end_date.isocalendar()[2]
        if start_weekday != 1 or end_weekday != 7:
            raise ValueError("Invalid week date range! Should be Monday to Sunday")
        
        result = AggResult()
        sessions = self._fetch_training_data(start_date.strftime("%Y-%m-%d"),
                                            end_date.strftime("%Y-%m-%d"))
        summaries = self._agg_weekly_summary(sessions)
        if not summaries:
            return result
        expected_count = len(summaries)
        with self._db_manager.write_session() as session:
            stmt = get_upsert_stmt(session, summaries, AnaWeeklySummary,
                                   ["start_date","end_date"], "do_update")
            cursor_result = session.execute(stmt)
            result.processed = cursor_result.rowcount
            result.skipped = expected_count - cursor_result.rowcount

        return result

    def _agg_weekly_summary(self, sessions: list[dict]) -> list[dict]:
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
                            "avg_pace_sec_per_100m": compute_avg_pace_from_records(sub_group),
                            "avg_swolf": compute_avg_swolf_from_records(sub_group, "swolf_raw")
                        }
                    )
                result.append(summary)
        return result

    def generate_monthly_summary(self, start_date: date, end_date: date) -> AggResult:
        """
        Generate monthly summary for a given period.
        """
        if start_date > end_date:
            raise ValueError(f"start_date {start_date} must be <= end_date {end_date}")
        
        end_last_day = calendar.monthrange(end_date.year, end_date.month)[1]
        if start_date.day != 1 or end_date.day != end_last_day:
            raise ValueError("Invalid month date range! Should be first day of month to last day of month")
        
        result = AggResult()
        datas = self._fetch_training_data(start_date.strftime("%Y-%m-%d"),
                                            end_date.strftime("%Y-%m-%d"))
        summaries = self._agg_monthly_summary(datas)
        if not summaries:
            return result
        expected_count = len(summaries)
        with self._db_manager.write_session() as session:
            stmt = get_upsert_stmt(session, summaries, AnaMonthlySummary,
                                   ["month_date"], "do_update")
            cursor_result = session.execute(stmt)
            result.processed = cursor_result.rowcount
            result.skipped = expected_count - cursor_result.rowcount

        return result
    
    def _agg_monthly_summary(self, sessions: list[dict]) -> list[dict]:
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
        result = []
        for stroke, sub_group in month_group.groupby("style_name"):
            if sub_group.empty:
                continue
            result.append({
                "stroke": stroke,
                "sessions": len(sub_group),
                "distance": int(sub_group["distance_meters"].sum()),
                "avg_pace_sec_per_100m": compute_avg_pace_from_records(sub_group),
                "avg_swolf": compute_avg_swolf_from_records(sub_group, "swolf_raw")
            })

        return result
    
    def _agg_monthly_day_distribution(self, unique_dates: pd.Series) -> dict:
        """
        计算月度训练日分布（每个星期几有多少个训练日）。
        同一天多次训练只算一次。
        """
        week_days = unique_dates.dt.day_name().str.lower()
        return week_days.value_counts().to_dict()

    def _get_llm_monthly_comment(self, month_group: pd.DataFrame) -> dict:
        """
        Generate monthly comment for a given month data from LLM.
        """
        return self._monthly_analyzer.analyze(month_group.to_dict(orient="records"))


    def _fetch_training_data(self, start_date: str, end_date: str) -> list[dict]:
        """
        Fetch all training sessions for a given period.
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
            DimDate.full_date >= start_date,
            DimDate.full_date <= end_date
        ).order_by(
            DimDate.full_date.asc()
        )

        result = []
        with self._db_manager.read_session() as reader:
            for row in reader.execute(stmt).mappings():
                result.append({k: (v.value if isinstance(v, Enum) else v) for k,v in row.items()})
        return result
    