"""
src/swim_mcp/services/file_confirm_service.py

文件确认服务（File Confirm Service）

1. 读取“待确认”的文件解析数据
2. 更新确认/纠正/补充的解析数据表
3. 更新文件及解析数据表的数据状态
"""
from sqlalchemy import select, update
from datetime import datetime, time

from ..db.engine import DatabaseManager
from ..db.enums import ConfirmStatusEnum
from ..db.models import (RawDataFileMetadata, RawDataSwimSession, RawDataSwimSample,
                         RawDataHeartRateZone, RawDataSwimSegment, RawDataSwimEvent)


class FileConfirmService:
    """
    文件确认服务类，提供文件解析数据的确认和更新功能。
    """

    def __init__(self, db_manager: DatabaseManager):
        self._db_manager = db_manager

    def get_pending_draft_sessions(
        self,
        start_date: str = None,
        end_date: str = None,
        limit: int = 10,
        offset: int = 0
    ) -> tuple[list[dict], bool]:
        """
        查询待确认草稿会话。

        Args:
            start_date: 起始日期，格式 YYYY-MM-DD
            end_date: 结束日期，格式 YYYY-MM-DD
            limit: 查询数量上限
            offset: 查询偏移

        Returns:
            (drafts, has_more)
        """
        conditions = [RawDataSwimSession.confirm_status == ConfirmStatusEnum.PENDING]

        if start_date:
            try:
                start_dt = datetime.strptime(start_date, "%Y-%m-%d")
            except ValueError as e:
                raise ValueError(f"输入日期格式错误！建议使用 YYYY-MM-DD：{start_date}") from e
            conditions.append(RawDataSwimSession.record_date >= datetime.combine(start_dt.date(), time.min))

        if end_date:
            try:
                end_dt = datetime.strptime(end_date, "%Y-%m-%d")
            except ValueError as e:
                raise ValueError(f"输入日期格式错误！建议使用 YYYY-MM-DD：{end_date}") from e
            conditions.append(RawDataSwimSession.record_date <= datetime.combine(end_dt.date(), time.max))

        if start_date and end_date:
            if start_dt.date() > end_dt.date():
                raise ValueError(f"开始日期不能大于结束日期：{start_date} > {end_date}")

        drafts = []
        including = [
            "session_id",
            "source_type",
            "record_date",
            "swim_style",
            "distance_meters",
            "duration_seconds",
            "pool_length",
            "stroke_count",
            "training_flag",
            "anomaly_flags",
            "anomaly_fixed_status",
            "tss",
            "personal_feeling",
            "medley_style",
            "training_type",
            "training_plan",
            "remark"
        ]
        with self._db_manager.read_session() as session:
            stmt = (
                select(RawDataSwimSession)
                .where(*conditions)
                .order_by(RawDataSwimSession.record_date.asc())
                .offset(offset)
                .limit(limit + 1)
            )
            query_result = session.execute(stmt).scalars().all()
            has_more = len(query_result) > limit
            drafts = [r.to_dict(include=including) for r in query_result[:limit]]

        return drafts, has_more

    def get_pending_draft_detail(self, session_id: str) -> dict | None:
        """
        查询单条待确认草稿的完整信息。

        Args:
            session_id: 草稿ID

        Returns:
            {
                "session": { ... },
                "segments": [ ... ],
                "heart_rate_zones": [ ... ],
                "description": remark
            } 或 None
        """
        with self._db_manager.read_session() as session:
            raw_session = session.get(RawDataSwimSession, str(session_id))
            if not raw_session or raw_session.confirm_status != ConfirmStatusEnum.PENDING:
                return None

            session_data = raw_session.to_dict(exclude=["file_id",
                                                         "confirm_status", 
                                                         "confirmed_at",
                                                         "created_at", 
                                                         "updated_at"])
            raw_segments = session.execute(
                select(RawDataSwimSegment)
                .where(RawDataSwimSegment.session_id == str(session_id))
                .order_by(RawDataSwimSegment.segment_number.asc())
            ).scalars().all()
            segments = [r.to_dict(time_format="%Y-%m-%d %H:%M:%S") for r in raw_segments]

            raw_hr_zones = session.execute(
                select(RawDataHeartRateZone)
                .where(RawDataHeartRateZone.session_id == str(session_id))
                .order_by(RawDataHeartRateZone.zone_number.asc())
            ).scalars().all()
            heart_rate_zones = [r.to_dict(time_format="%Y-%m-%d %H:%M:%S") for r in raw_hr_zones]

        return {
            "session": session_data,
            "segments": segments,
            "heart_rate_zones": heart_rate_zones,
            "description": session_data.get("remark")
        }
