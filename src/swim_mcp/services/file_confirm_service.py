"""
src/swim_mcp/services/file_confirm_service.py

文件确认服务（File Confirm Service）

1. 读取“待确认”的文件解析数据
2. 更新确认/纠正/补充的解析数据表
3. 更新文件及解析数据表的数据状态
"""
from sqlalchemy import select, update, delete
from datetime import datetime, time

from ..db.engine import DatabaseManager
from ..db.enums import ConfirmStatusEnum, ParseStatusEnum
from ..db.models import (RawDataFileMetadata, RawDataSwimSession, RawDataSwimSample,
                         RawDataHeartRateZone, RawDataSwimSegment, RawDataSwimEvent)
from ..utils.metric_calculate import (
    get_avg_pace_per_100m,
    get_avg_stroke_rate,
    get_avg_stroke_distance_cm,
    get_avg_swolf,
    get_weighted_avg_heart_rate,
)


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
            "moving_time",
            "rest_time",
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

    def batch_confirm_drafts(self, confirmations: list[dict]) -> dict:
        """
        批量处理草稿确认、更新或删除。处理流程：
        1. 检查action = ?
        2. 如果action = delete，则执行删除动作，处理下条草稿
        3. 非删除动作，则先根据参数confirmations中的信息，补充有可能派生的信息
        4. 分别处理每条确认信息，更新会话和分段数据（如需要）
        5. 返回结果

        Args:
            confirmations: 每条包含 session_id、action、可选的 session 字段和 segment_corrections
            action: 确认动作，可选值：
                - confirm: 确认（更新及更改状态为“已确认”）
                - update: 更新（只更新，不更改状态）
                - delete: 删除（软删除，只更改状态为“拒绝”）
            可选 session字段中会派生出其他需要更新内容：
                - pool_length: 泳池长度，会派生出更新会话距离，池长单圏的距离和配速
                - distance_meters: 距离，会派生出更新会话的配速、划距和SWOLF
                - swim_style: 泳姿，会派生出更新非空闲单圏的泳姿
                - moving_time: 移动时间，会派生出更新会话的配速、划频、SWOLF和休息时间
                - stroke_count: 划数，会派生出更新会话的划频、SWOLF和划距
                其中 distance_meters 和 stroke_count 都存在一个特殊值情况，就是`0`，表示为无划臂练习，而距离为`0`，则为纯时间练习
                  - 非时间的无划臂练习：会话的划距、划数、划频和SWOLF都为`0`，而相应分段的划距、划数、划频和SWOLF都为`0`
                  - 纯时间的无划臂练习：会话的配速、划距、划数、划频和SWOLF都为`0`，而相应分段的配速、划距、划数、划频和SWOLF都为`0`

        Returns:
            dict: {confirmed, updated, deleted, failed}
        """
        result = {
            "confirmed": 0,
            "updated": 0,
            "deleted": 0,
            "failed": [],
        }

        for item in confirmations or []:
            session_id = item.get("session_id")
            if session_id is None:
                result["failed"].append({
                    "session_id": None,
                    "reason": "缺少 session_id"
                })
                continue

            try:
                action = self._normalize_action(item.get("action"))
                with self._db_manager.write_session() as db_session:
                    raw_session = db_session.get(RawDataSwimSession, str(session_id))
                    if not raw_session or raw_session.confirm_status != ConfirmStatusEnum.PENDING:
                        raise ValueError(f"草稿 {session_id} 不存在或不处于待确认状态")
                    if action == "delete":
                        # 软删除
                        raw_session.confirm_status = ConfirmStatusEnum.REJECTED
                        raw_session.confirmed_at = datetime.now()
                        self._update_file_metadata_status(
                            db_session,
                            raw_session.file_id,
                            ParseStatusEnum.CONFIRMED,
                        )
                        result["deleted"] += 1
                        continue

                    has_segment_changes = self._apply_segment_corrections(
                        db_session,
                        str(session_id),
                        item.get("segment_corrections"),
                    )

                    explicit_updates = self._extract_session_updates(item)
                    if explicit_updates:
                        self._apply_session_updates(raw_session, explicit_updates)
                        relevant_updates = self._should_recompute_session_derived_fields(explicit_updates)
                        if relevant_updates:
                            self._recompute_session_derived_fields(raw_session)

                    if action == "confirm":
                        raw_session.confirm_status = ConfirmStatusEnum.CONFIRMED
                        raw_session.confirmed_at = datetime.now()
                        self._update_file_metadata_status(
                            db_session,
                            raw_session.file_id,
                            ParseStatusEnum.CONFIRMED,
                        )
                        result["confirmed"] += 1
                    else:
                        result["updated"] += 1

                # commit happens when context exits
            except Exception as exc:
                result["failed"].append({
                    "session_id": session_id,
                    "reason": str(exc)
                })

        return result

    def _normalize_action(self, action_value: str | None) -> str:
        if action_value is None:
            return "confirm"
        action = str(action_value).strip().lower()
        if action in {"delete", "删除", "reject", "拒绝"}:
            return "delete"
        if action in {"update", "更新"}:
            return "update"
        if action in {"confirm", "确认"}:
            return "confirm"
        raise ValueError(f"未知的 action 类型：{action_value}")

    def _extract_session_updates(self, item: dict) -> dict:
        allowed_fields = {
            "training_type", "training_plan", "medley_style", "swim_style",
            "personal_feeling", "tss", "distance_meters", "moving_time",
            "stroke_count", "pool_length", "training_flag", "remark",
            "duration_seconds", "avg_pace_seconds_per_100m", "stroke_rate",
            "avg_swolf", "avg_heart_rate", "max_heart_rate", "min_heart_rate",
            "calories_burned", "rest_time", "stroke_distance_cm",
        }
        updates = {}
        for key, value in item.items():
            if key in allowed_fields and value is not None:
                updates[key] = value
        return updates

    def _apply_session_updates(self, raw_session: RawDataSwimSession, updates: dict) -> None:
        for key, value in updates.items():
            setattr(raw_session, key, value)

    def _should_recompute_session_derived_fields(self, explicit_updates: dict) -> dict:
        if not explicit_updates:
            return None
        relevant_keys = {
            "distance_meters",
            "moving_time",
            "stroke_count",
            "pool_length",
            "swim_style"
        }
        return {k: explicit_updates.get(k) for k in relevant_keys if k in explicit_updates}

    def _parse_datetime(self, value):
        if value is None:
            return None
        if isinstance(value, datetime):
            return value
        text = str(value).strip()
        try:
            return datetime.fromisoformat(text)
        except ValueError:
            try:
                return datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                raise ValueError(f"无法解析日期时间字段: {text}")

    def _load_segments(self, db_session, session_id: str, ids: list=[]) -> list[dict]:
        segments = []
        conditions = [RawDataSwimSegment.session_id == session_id]
        if ids:
            conditions.append(RawDataSwimSegment.id.in_(ids))
        query_result = db_session.execute(
            select(RawDataSwimSegment).where(*conditions)
        ).scalars().all()
        for r in query_result:
            segments.append(r.to_dict(time_format=None))
        return segments

    def _apply_segment_corrections(
        self,
        db_session,
        session_id: str,
        corrections: dict | None,
    ) -> bool:
        normalized = self._normalize_segment_corrections(corrections)
        if not normalized:
            return False
        
        # 校验是否存在不属于会话的分段ID
        self._validate_correction_segment_ids(db_session, session_id, normalized.get('segment_ids'))
        
        # 按动作优化处理：更新 > 合并 > 删除
        update_correction = 'update' in normalized
        if update_correction:
            # update segments
            self._update_segments(db_session, session_id, normalized.get("update"))

        merge_correction = 'merge' in normalized
        if merge_correction:
            self._merge_segments(db_session, session_id, normalized.get("merge"))

        delete_correction = "delete" in normalized
        if delete_correction:
            ids = self._extract_segment_ids(normalized.get("delete"))
            self._delete_segments(db_session, session_id, ids)

        return bool(update_correction or merge_correction or delete_correction)

    def _normalize_segment_corrections(self, corrections):
        if not corrections:
            return {}
        if not isinstance(corrections, dict):
            raise ValueError(
                "segment_corrections must be a dict like {merge: action_info}, {update: action_info}, or {delete: action_info}"
            )

        normalized_corrections = {
            'segment_ids': set(),
        }
        format_checkers = {
            "update": _check_segment_update_info,
            "merge": _check_segment_merge_info,
            "delete": _check_segment_delete_info
        }
        have_action = False
        for action, action_info in corrections.items():
            action = str(action).strip().lower()  
            if action in format_checkers:
                normalized_corrections['segment_ids'].update(format_checkers[action](action_info))
                normalized_corrections[action] = action_info
                have_action = True
        if not have_action:
            raise ValueError(
                "segment_corrections just support actions: merge/update/delete"
            )

        return normalized_corrections
    
    def _validate_correction_segment_ids(self, db_session, session_id: str, ids: list[int]) -> None:
        """
        验证修改的 segment_ids是否存在不属于指定的session
        """
        stmt = select(RawDataSwimSegment.segment_id).where(
            RawDataSwimSegment.session_id == session_id,
            RawDataSwimSegment.segment_id.in_(ids)
        )
        query_result = db_session.execute(stmt).scalars().all()
        if len(query_result) != len(ids):
            raise ValueError(f"在分段修正项中输入的分段ID中存在不属于会话`{session_id}`，请重新输入！")

    def _extract_segment_ids(self, ids):
        if ids is None:
            return []
        if isinstance(ids, (int, str)):
            return [int(ids)]
        if isinstance(ids, list):
            if not ids:
                return []
            if all(isinstance(i, (int, str)) for i in ids):
                return [int(i) for i in ids]
            # nested list (merge groups treated separately)
            return [int(i) for group in ids for i in (group or []) if isinstance(i, (int, str))]
        return []

    def _delete_segments(self, db_session, session_id: str, segment_ids: list[int]) -> None:
        if not segment_ids:
            stmt = delete(RawDataSwimSegment).where(RawDataSwimSegment.session_id == session_id)
            db_session.execute(stmt)
            return

        stmt = delete(RawDataSwimSegment).where(
            RawDataSwimSegment.session_id == session_id,
            RawDataSwimSegment.segment_id.in_(segment_ids)
        )
        db_session.execute(stmt)

    def _update_segments(self, db_session, session_id: str, updates: dict) -> None:
        """
        更新分段信息，已经过验证格式再执行
        """     
        valid_fields = RawDataSwimSegment.valid_confirm_update_fields()
        for segment_id, data in updates.items():
            update_values = {
                key: self._parse_datetime(value) if key in {"start_time", "end_time"} else value
                for key, value in data.items()
                if key in valid_fields
            }
            if not update_values:
                continue
            stmt = (
                update(RawDataSwimSegment)
                .where(
                    RawDataSwimSegment.session_id == session_id,
                    RawDataSwimSegment.segment_id == int(segment_id)
                )
                .values(**update_values)
            )
            db_session.execute(stmt)

    def _merge_segments(self, db_session, session_id: str, groups: list) -> None:
        if not groups:
            return

        group_segments_ids = self._extract_segment_ids(groups)
        existing_segments = self._load_segments(db_session, session_id, group_segments_ids)
        if not existing_segments:
            return

        segment_by_id = {seg["segment_id"]: seg for seg in existing_segments}
        for group in groups:
            valid_ids = [sid for sid in group if sid in segment_by_id]
            if len(valid_ids) < 2:
                continue
            source_rows = [segment_by_id[sid] for sid in valid_ids]
            merged = self._combine_segment_rows(source_rows)

            # Keep the first segment_id as the merged segment id
            first_id = int(valid_ids[0])
            update_values = {
                key: value
                for key, value in merged.items()
                if key not in {"segment_id", "session_id"}
            }
            stmt = (
                update(RawDataSwimSegment)
                .where(
                    RawDataSwimSegment.session_id == session_id,
                    RawDataSwimSegment.segment_id == first_id)
                .values(**update_values)
            )
            db_session.execute(stmt)

            # Delete the other merged segments
            other_ids = [sid for sid in valid_ids if int(sid) != first_id]
            if other_ids:
                self._delete_segments(db_session, session_id, other_ids)

    def _combine_segment_rows(self, rows: list[dict]) -> dict:
        rows = sorted(rows, key=lambda r: r.get("start_time") or datetime.min)
        first = rows[0]
        last = rows[-1]
        merged_distance = next((row.get("distance_meters") for row in rows if row.get("distance_meters") is not None), None)
        total_duration = sum((row.get("duration_seconds") or 0) for row in rows)
        merged = {
            "session_id": first["session_id"],
            "file_id": sorted({fid for row in rows for fid in (row.get("file_id") or [])}),
            "source_type": sorted({stype for row in rows for stype in (row.get("source_type") or [])}),
            "window_type": first.get("window_type"),
            "segment_type": first.get("segment_type"),
            "start_time": first.get("start_time"),
            "end_time": last.get("end_time"),
            "record_date": first.get("record_date"),
            "segment_number": first.get("segment_number") or 1,
            "swim_style": first.get("swim_style"),
            "distance_meters": merged_distance,
            "duration_seconds": round(total_duration, 2) if total_duration else None,
            "avg_pace_seconds_per_100m": None,
            "avg_swolf": None,
            "avg_heart_rate": None,
            "max_heart_rate": None,
            "min_heart_rate": None,
            "calories_burned": sum((row.get("calories_burned") or 0) for row in rows) or None,
            "stroke_rate": None,
            "stroke_count": sum((row.get("stroke_count") or 0) for row in rows) or None,
            "water_temperature_c": first.get("water_temperature_c"),
        }

        if merged_distance and total_duration:
            merged["avg_pace_seconds_per_100m"] = round(total_duration / (merged_distance / 100), 2)
        if merged["stroke_count"] and total_duration:
            merged["stroke_rate"] = int(round(merged["stroke_count"] / (total_duration / 60)))

        heart_rates = [row.get("avg_heart_rate") for row in rows if row.get("avg_heart_rate") is not None]
        if heart_rates:
            durations = [(row.get("duration_seconds") or 0) for row in rows if row.get("avg_heart_rate") is not None]
            merged["avg_heart_rate"] = get_weighted_avg_heart_rate(heart_rates, durations)
            merged["max_heart_rate"] = max(hr for hr in heart_rates if hr is not None)
            merged["min_heart_rate"] = min(hr for hr in heart_rates if hr is not None)

        return merged

    def _insert_segments(self, db_session, segments: list[dict]) -> None:
        for segment in segments:
            stmt = RawDataSwimSegment.__table__.insert().values(segment)
            db_session.execute(stmt)

    def _reset_segment_numbers(self, db_session, session_id: str) -> None:
        """
        由于分段的改变（非内容改变）导致分段编号的丢失，这里重置编号。
        编号重置必须按window_type分组再排序，但以下实现逻辑并没有按window_type分组。
        这里不再重置编号，交由之后的ELT去做处理
        """
        segments = self._load_segments(db_session, session_id)
        sorted_segments = sorted(
            segments,
            key=lambda row: row.get("start_time") or datetime.min
        )
        for index, segment in enumerate(sorted_segments, start=1):
            if segment.get("segment_number") != index:
                stmt = (
                    update(RawDataSwimSegment)
                    .where(RawDataSwimSegment.segment_id == segment["segment_id"])
                    .values(segment_number=index)
                )
                db_session.execute(stmt)

    def _recompute_session_derived_fields(
        self,
        raw_session: RawDataSwimSession,
        relevant_updates: dict,
    ) -> None:
        # 涉及重新计算的字段，及其计算方式（按设置排序执行），执行顺序好重要
        relevant_recomputers = {
            "pool_length": _recomputer_by_pool_length,
            "distance_meters": _recomputer_by_distance_meters,
            "swim_style": _recomputer_by_swim_style,
            "moving_time": _recomputer_by_moving_time,
            "stroke_count": _recomputer_by_stroke_count,
        }
        for field, recomputer in relevant_recomputers.items():
            if field in relevant_updates:
                recomputer(raw_session, relevant_updates)
        distance_meters = raw_session.distance_meters or 0
        moving_time = raw_session.moving_time or 0
        stroke_count = raw_session.stroke_count or 0

        if moving_time > 0 and distance_meters > 0:
            raw_session.avg_pace_seconds_per_100m = get_avg_pace_per_100m(moving_time, distance_meters)
        else:
            raw_session.avg_pace_seconds_per_100m = None

        if moving_time > 0 and stroke_count > 0:
            raw_session.stroke_rate = get_avg_stroke_rate(stroke_count, moving_time)
        else:
            raw_session.stroke_rate = None

        if stroke_count > 0 and distance_meters > 0:
            raw_session.stroke_distance_cm = get_avg_stroke_distance_cm(distance_meters, stroke_count)
        else:
            raw_session.stroke_distance_cm = None

        if distance_meters > 0 and moving_time > 0 and raw_session.pool_length:
            try:
                pool_length_raw = raw_session.pool_length.value if hasattr(raw_session.pool_length, 'value') else raw_session.pool_length
                pool_length_value = int(str(pool_length_raw).replace("m", ""))
            except (TypeError, ValueError):
                pool_length_value = 0
            if pool_length_value > 0:
                lap_count = distance_meters / pool_length_value
                raw_session.avg_swolf = get_avg_swolf(stroke_count, moving_time, lap_count)
            else:
                raw_session.avg_swolf = None
        else:
            raw_session.avg_swolf = None

        if raw_session.duration_seconds is not None and raw_session.moving_time is not None:
            raw_session.rest_time = round(raw_session.duration_seconds - raw_session.moving_time, 2)

    def _delete_draft(self, db_session, session_id: str) -> None:
        self._delete_segments(db_session, session_id, [])
        db_session.execute(
            delete(RawDataHeartRateZone).where(RawDataHeartRateZone.session_id == session_id)
        )
        db_session.execute(
            delete(RawDataSwimEvent).where(RawDataSwimEvent.session_id == session_id)
        )
        db_session.execute(
            delete(RawDataSwimSample).where(RawDataSwimSample.session_id == session_id)
        )
        db_session.execute(
            delete(RawDataSwimSession).where(RawDataSwimSession.session_id == session_id)
        )

    def _update_file_metadata_status(
        self,
        db_session,
        file_ids,
        new_status,
    ) -> None:
        if not file_ids:
            return

        normalized_file_ids = [int(fid) for fid in file_ids if fid is not None]
        if not normalized_file_ids:
            return

        stmt = (
            update(RawDataFileMetadata)
            .where(RawDataFileMetadata.file_id.in_(normalized_file_ids))
            .values(parse_status=new_status, updated_at=datetime.now())
        )
        db_session.execute(stmt)


# ---- Helpers ----
def _check_segment_update_info(update_info: dict) -> set:
    """
    检查分段更新信息的格式

    Args:
        update_info: 分段更新信息

    Returns:
        set: 更新分段ID列表
    Raises:
        ValueError: 分段更新信息格式错误
    """
    if not isinstance(update_info, dict):
        raise ValueError("segment_corrections.update 必须为 segment_id -> 字段映射的字典")
    valid_fields = RawDataSwimSegment.valid_confirm_update_fields()
    segment_ids = set()
    for segment_id, fields in update_info.items():
        if not isinstance(fields, dict):
            raise ValueError(f"segment_corrections.update 的字段映射必须是字典，但实际为：{fields}")
        for field in fields:
            if field not in valid_fields:
                raise ValueError(f"segment_corrections.update 的字段映射中包含无效字段：{field}")
        segment_ids.add(segment_id)

    return segment_ids
            

def _check_segment_delete_info(delete_info: list) -> set:
    """
    检查分段删除信息的格式

    Args:
        delete_info: 分段删除信息
    
    Raises:
        ValueError: 分段删除信息格式错误
    """
    if not delete_info:
        return set()
    
    if not isinstance(delete_info, list):
        raise ValueError("segment_corrections.delete 必须为 segment_id 的列表")
    segment_ids = set()
    for segment_id in delete_info:
        if not isinstance(segment_id, int):
            raise ValueError(f"segment_corrections.delete 的 segment_id 必须为整数，但实际为：{segment_id}")
        segment_ids.add(segment_id)

    return segment_ids
        

def _check_segment_merge_info(merge_info: list) -> set:
    """
    检查分段合并信息的格式

    Args:
        merge_info: 分段合并信息
    
    Raises:
        ValueError: 分段合并信息格式错误
    """
    if not isinstance(merge_info, list):
        raise ValueError("segment_corrections.merge 必须为 [[id1,id2], [id3,id4]] 的列表")
    segment_ids = set()
    for merge_pair in merge_info:
        if not isinstance(merge_pair, (list, set)) or len(merge_pair) <= 1:
            raise ValueError(f"segment_corrections.merge 的合并对必须是两个以上的id列表，但实际为：{merge_pair}")
        for segment_id in merge_pair:
            if not isinstance(segment_id, int):
                raise ValueError(f"segment_corrections.merge 的 segment_id 必须为整数，但实际为：{segment_id}")
            segment_ids.add(segment_id)

    return segment_ids


def _recomputer_by_pool_length(raw_session: RawDataSwimSession, relevant_updates: dict) -> None:
    """
    草稿确认中要求修改泳道长度时，重新计算相关：更新分段的距离和配速
    """
    pool_length_raw = relevant_updates.get('pool_length')
    if not pool_length_raw:
        return
    pool_length_value = int(str(pool_length_raw).replace("m", ""))
    updated_distance_meters = relevant_updates.get('distance_meters')
    if updated_distance_meters is None:
        # 当确认信息中没有更新距离时，需要补充距离
        new_relevant_updates = relevant_updates.copy()
        new_relevant_updates['distance_meters'] = round(raw_session.num_active_lengths * pool_length_value)
        _recomputer_by_distance_meters(raw_session, new_relevant_updates)


def _recomputer_by_distance_meters(raw_session: RawDataSwimSession, relevant_updates: dict) -> None:
    """
    草稿确认中要求修改距离时，重新计算相关的字段
    """
    distance_meters_raw = relevant_updates.get('distance_meters')
    if distance_meters_raw is None:
        return
    
    raw_session.distance_meters = int(distance_meters_raw)


def _recomputer_by_swim_style(raw_session: RawDataSwimSession, relevant_updates: dict) -> None:
    """
    草稿确认中要求修改泳姿时，重新计算相关的字段
    """


def _recomputer_by_moving_time(raw_session: RawDataSwimSession, relevant_updates: dict) -> None:
    """
    草稿确认中要求修改移动时间时，重新计算相关的字段
    """


def _recomputer_by_stroke_count(raw_session: RawDataSwimSession, relevant_updates: dict) -> None:
    """
    草稿确认中要求修改划水次数时，重新计算相关的字段
    """