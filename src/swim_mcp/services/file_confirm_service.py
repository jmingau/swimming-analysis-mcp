"""
src/swim_mcp/services/file_confirm_service.py

文件确认服务（File Confirm Service）

1. 读取"待确认"的文件解析数据
2. 更新确认/纠正/补充的解析数据表
3. 更新文件及解析数据表的数据状态
"""
from sqlalchemy import select, update, delete
from sqlalchemy.orm import Session
from datetime import datetime, time
import pandas as pd
import numpy as np

from ..db.engine import DatabaseManager
from ..db.enums import (ConfirmStatusEnum, ParseStatusEnum, SegmentTypeEnum,
                         RawSegmentWindowTypeEnum, PoolLengthEnum, 
                         RawParseAnomalyFlags, RawParseTrainingFlags)
from ..db.models import (RawDataFileMetadata, RawDataSwimSession, RawDataSwimSample,
                         RawDataHeartRateZone, RawDataSwimSegment, RawDataSwimEvent)
from ..utils.metric_calculate import (
    get_avg_pace_per_100m,
    get_avg_stroke_rate,
    get_avg_stroke_distance_cm,
    get_avg_swolf,
    get_weighted_avg_heart_rate,
)
from ..db.utils import get_upsert_stmt
from .file_parse_service import determine_equal_no_stroke_counts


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
                "events": [ ... ],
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

            raw_events = session.execute(
                select(RawDataSwimEvent)
                .where(RawDataSwimEvent.session_id == str(session_id))
                .order_by(RawDataSwimEvent.event_timestamp.asc())
            ).scalars().all()
            events = [r.to_dict(time_format="%Y-%m-%d %H:%M:%S") for r in raw_events]

        return {
            "session": session_data,
            "segments": segments,
            "heart_rate_zones": heart_rate_zones,
            "events": _agg_events(events),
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
                - confirm: 确认（更新及更改状态为"已确认"）
                - update: 更新（只更新，不更改状态）
                - delete: 删除（软删除，只更改状态为"拒绝"）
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
                    # -- 2. 删除处理 ──────────────────────────────
                    if action == "delete":
                        raw_session.confirm_status = ConfirmStatusEnum.REJECTED
                        raw_session.confirmed_at = datetime.now()
                        self._update_file_metadata_status(
                            db_session,
                            raw_session.file_id,
                            ParseStatusEnum.CONFIRMED,
                        )
                        result["deleted"] += 1
                        continue

                    # ── 3. 非删除动作处理 ──────────────────────────────
                    # 格式处理参数confirmation，针对可能派生出来的字段
                    expand_confirmation = self._normalize_confirmation(db_session, raw_session, item)
                    explicit_updates = self._extract_session_updates(expand_confirmation)
                    if explicit_updates:
                        # 仅对允许字段进行更新
                        self._apply_session_updates(raw_session, explicit_updates)

                    # ── 4. 分段处理：收集-合并-一次性提交 ────────────
                    self._apply_segment_corrections_batched(
                        db_session,
                        str(session_id),
                        expand_confirmation.get("segment_corrections")
                    )

                    # ─ 4. 异常标记修正处理 ──────────────────────────────
                    self._apply_anomaly_corrections(raw_session, expand_confirmation.get("anomaly_corrections"))

                    # ── 5. 最终状态 ──────────────────────────────────
                    if action == "confirm":
                        anomaly_fixed_status = raw_session.anomaly_fixed_status
                        if anomaly_fixed_status and isinstance(anomaly_fixed_status, dict):
                            raw_session.anomaly_fixed_status = {f : {k: True if k.lower() in ('session', 'segment') else v
                                                                      for k, v in fixed_status.items()} 
                                                                for f, fixed_status in anomaly_fixed_status.items()}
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
    
    def _normalize_confirmation(self, db_session: Session, raw_session: RawDataSwimSession, item: dict) -> dict:
        """
        格式处理参数confirmation，针对可能派生出来的字段
        """
        # 处理分段修正选项，以及连带做验证（如果存在的话）
        segment_corrections = self._normalize_segment_corrections(item.get("segment_corrections"))
        if segment_corrections:
            _corrected_segment_ids = segment_corrections.get("segment_ids")
            raw_segments = self._load_segments(db_session, raw_session.session_id)
            raw_segments_by_id = {int(seg.get('segment_id')): seg for seg in raw_segments}
            _tmp_segment_ids = _corrected_segment_ids & set(raw_segments_by_id.keys())
            if _tmp_segment_ids != _corrected_segment_ids:
                raise ValueError(f"分段修正选项中指定的分段 ID 不属于当前会话 `{raw_session.session_id}`：{_corrected_segment_ids - _tmp_segment_ids}")
            if "update" in segment_corrections:
                # 使用分段修正的更新信息，同步更新raw_segments，在同步之前还要对更新信息是否涉及派生字段
                for seg_id, update_info in segment_corrections.get("update").items():
                    segment, updates = self._normalize_sync_segment_updates(raw_segments_by_id[seg_id], 
                                                                            update_info)
                    raw_segments_by_id[seg_id] = segment
                    segment_corrections['update'][seg_id] = updates
            segment_corrections['raw_segments'] = list(raw_segments_by_id.values())
        item["segment_corrections"] = segment_corrections
        
        # 处理异常标记修正选项
        anomaly_corrections = self._normalize_anomaly_corrections(raw_session.anomaly_flags, item.get("anomaly_corrections"))
        item["anomaly_corrections"] = anomaly_corrections

        if not self._should_recompute_session_derived_fields(item):
            return item
    
        # 按优先级顺序逐一触发，格式: (扩展修正选项函数,)
        prio_chain = (_expand_confirmation_by_pool_length, 
                      _expand_confirmation_by_swim_style, 
                      _expand_confirmation_by_metric)
        _confirmation = item.copy()
        for pri in prio_chain:
            pri(db_session, raw_session, _confirmation)

        return _confirmation
    
    def _normalize_sync_segment_updates(self, segment: dict, updates: dict) -> tuple[dict, dict]:
        """
        使用分段修正的更新信息，同步更新raw_segments，在同步之前还要对更新信息是否涉及派生字段
        """
        segment_data = segment.copy()
        update_info = updates.copy()
        relevant_keys = {
            "distance_meters",
            "duration_seconds",
            "stroke_count",
        }
        should_recompute = bool(relevant_keys & set(updates.keys()))
        if should_recompute:
            distance_meters = updates.get("distance_meters", segment.get("distance_meters"))
            duration_seconds = updates.get("duration_seconds", segment.get("duration_seconds"))
            stroke_count = updates.get("stroke_count", segment.get("stroke_count"))
            if stroke_count is not None:
                update_info['avg_swolf'] = round(duration_seconds + stroke_count) if stroke_count>0 else 0
                update_info['stroke_rate'] = get_avg_stroke_rate(stroke_count, duration_seconds) or 0
            if distance_meters is not None:
                update_info['avg_pace_seconds_per_100m'] = get_avg_pace_per_100m(duration_seconds, distance_meters) or 0
        segment_data.update(update_info)

        return segment_data, update_info
    
    def _normalize_anomaly_corrections(self, current_flags: list | None,
                                    anomaly_corrections: dict | None) -> dict:
        """
        规范化 anomaly_corrections 的格式，确保其为字典，并检查每个动作的合法性。
        规范化后的字典结构：
        {
            'remove': set(),  # 移除的异常类型集合
            'add': set(),     # 添加的异常类型集合
        }
        """
        if not anomaly_corrections:
            return {}
        if not isinstance(anomaly_corrections, dict):
            raise ValueError("anomaly_corrections 必须为字典")
        
        normalized = {'remove': set(), 'add': set()}
        for action, action_info in anomaly_corrections.items():
            action_key = action.strip().lower()
            if action_key not in normalized:
                raise ValueError(f"anomaly_corrections 不支持的动作：{action}")
            if not isinstance(action_info, list):
                raise ValueError(f"anomaly_corrections.{action} 必须为列表")
            flags = {str(f).strip() for f in action_info if f is not None}
            if action_key == 'remove':
                if current_flags is None:
                    raise ValueError("无法移除异常标记，因为当前会话的 anomaly_flags 为空")
                invalid_flags = flags - set(current_flags)
                if invalid_flags:
                    raise ValueError(f"anomaly_corrections.remove 中指定的异常标记不属于当前会话的 anomaly_flags：{invalid_flags}")
            normalized[action_key] = flags
        
        return normalized

    def _extract_session_updates(self, item: dict) -> dict:
        """
        提取 session 更新
        """
        allowed_fields = {
            "training_type", "training_plan", "medley_style", "swim_style",
            "personal_feeling", "tss", "distance_meters", "moving_time",
            "stroke_count", "pool_length", "training_flag", "remark",
            "duration_seconds", "avg_pace_seconds_per_100m", "stroke_rate",
            "avg_swolf", "avg_heart_rate", "max_heart_rate", "min_heart_rate",
            "calories_burned", "rest_time", "stroke_distance_cm", 'num_active_lengths'
        }
        updates = {}
        for key, value in item.items():
            if key in allowed_fields and value is not None:
                updates[key] = value
        return updates

    def _apply_session_updates(self, raw_session: RawDataSwimSession, updates: dict) -> None:
        """
        应用 session 更新
        """
        for key, value in updates.items():
            setattr(raw_session, key, value)

    def _apply_anomaly_corrections(self, raw_session: RawDataSwimSession, anomaly_corrections: dict) -> None:
        """
        应用异常标记修正
        """
        if not anomaly_corrections:
            return
        current_flags = set(raw_session.anomaly_flags or [])
        anomaly_flag_status = raw_session.anomaly_fixed_status or {}
        remove_flags = anomaly_corrections.get("remove", set())
        add_flags = anomaly_corrections.get("add", set())
        for flag in remove_flags:
            if flag in anomaly_flag_status:
                del anomaly_flag_status[flag]
        for flag in add_flags:
            anomaly_flag_status[flag] = {"session": True, "segment": True}
        updated_flags = (current_flags - remove_flags) | add_flags
        raw_session.anomaly_flags = list(updated_flags) if updated_flags else None
        raw_session.anomaly_fixed_status = anomaly_flag_status

    def _should_recompute_session_derived_fields(self, explicit_updates: dict) -> bool:
        """
        判断是否需要重新计算 session 的派生字段
        """
        if not explicit_updates:
            return False
        relevant_keys = {
            "distance_meters",
            "moving_time",
            "rest_time",
            "stroke_count",
            "pool_length",
            "swim_style"
        }
        return bool(relevant_keys & set(explicit_updates.keys()))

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
        return _load_segments(db_session, session_id, ids)

    def _apply_segment_corrections_batched(
        self,
        db_session,
        session_id: str,
        corrections: dict | None,
    ) -> None:
        """将分段的更新、合并、删除操作先收集成最终结果，再一次性提交。

        处理顺序：先收集 merge（产生合并结果 + 待删 ID），再收集 delete，
        最后合并所有 update / merge_result / delete，在一次 DB session 内执行。
        """
        normalized = corrections
        if not normalized:
            return

        collected_updates: dict[int, dict] = {}        # segment_id → update_values
        collected_deletes: set[int] = set()
        collected_adds: list[dict] = []

        # ── 2. 收集 update ──────────────────────────────────────────
        if 'update' in normalized:
            for seg_id, data in normalized['update'].items():
                seg_id = int(seg_id)
                collected_updates.setdefault(seg_id, {}).update(data)

        # ── 3. 收集 merge（返回合并结果 + 被删的其他 ID）───────────
        if 'merge' in normalized:
            merge_groups = normalized['merge']
            raw_segments = normalized.get('raw_segments')
            if not raw_segments:
                raw_segments = self._load_segments(db_session, session_id)
            merge_updates, merge_deletes = self._collect_merge_results(
                merge_groups, raw_segments
            )
            for seg_id, values in merge_updates.items():
                seg_id = int(seg_id)
                if seg_id in collected_updates and 'swim_style' in collected_updates[seg_id]:
                    values['swim_style'] = collected_updates[seg_id]['swim_style']
                collected_updates.setdefault(seg_id, {}).update(values)
            collected_deletes |= merge_deletes

        # ── 4. 收集 delete ─────────────────────────────────────────
        if 'delete' in normalized:
            ids = self._extract_segment_ids(normalized['delete'])
            collected_deletes |= set(ids)

        # -- 5. 收集 add ──────────────────────────────────────────────
        if 'add' in normalized:
            for _new in normalized['add']:
                if 'segment_id' in _new:
                    del _new['segment_id']
                _new['file_id'] = [0]
                _new['source_type'] = ['MANUAL']
                collected_adds.append(_new)

        # ── 6. 一次性执行 ─────────────────────────────────────────
        if collected_updates:
            self._batch_update_segments(db_session, session_id, collected_updates)
        if collected_deletes:
            self._delete_segments(db_session, session_id, list(collected_deletes))
        if collected_adds:
            self._insert_segments(db_session, collected_adds)

    def _normalize_segment_corrections(self, corrections) -> dict:
        """
        规范化 segment_corrections 的格式，确保其为字典，并检查每个动作的合法性。
        规范化后的字典结构：
        {
            'segment_ids': set(),  # 所有涉及的 segment_id 集合
        }
        其中 'merge', 'update', 'delete', 'add' 的值分别为对应的操作信息。
        """
        if not corrections:
            return {}
        if not isinstance(corrections, dict):
            raise ValueError("segment_corrections 必须为字典")
        
        normalized = {'segment_ids': set()}
        handlers = {
            'merge': _check_segment_merge_info,
            'update': _check_segment_update_info,
            'delete': _check_segment_delete_info,
            'add': _check_segment_add_info,
        }
        
        for action, action_info in corrections.items():
            action_key = action.strip().lower()
            if action_key not in handlers:
                raise ValueError(f"segment_corrections 不支持的动作：{action}")
            
            ids = handlers[action_key](action_info)
            if ids:
                normalized['segment_ids'].update(ids)
            normalized[action_key] = action_info
        
        return normalized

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

    def _batch_update_segments(
        self, db_session, session_id: str, collected_updates: dict[int, dict],
    ) -> None:
        """批量执行分段更新（一次性收集所有 update 后统一提交）。"""
        for seg_id, values in collected_updates.items():
            stmt = (
                update(RawDataSwimSegment)
                .where(
                    RawDataSwimSegment.session_id == session_id,
                    RawDataSwimSegment.segment_id == seg_id,
                )
                .values(**values)
            )
            db_session.execute(stmt)

    def _collect_merge_results(
        self, groups: list, raw_segments: list[dict]
    ) -> tuple[dict[int, dict], set[int]]:
        """收集合并操作的结果（不执行 DB 写入）。

        Returns:
            (seg_id → merged_values, ids_to_delete)
        """
        updates: dict[int, dict] = {}
        deletes: set[int] = set()
        if not groups:
            return updates, deletes

        group_segments_ids = self._extract_segment_ids(groups)
        segment_by_id = {seg["segment_id"]: seg for seg in raw_segments if seg["segment_id"] in group_segments_ids}
        if not segment_by_id:
            return updates, deletes
        
        for group in groups:
            valid_ids = [sid for sid in group if sid in segment_by_id]
            if len(valid_ids) < 2:
                continue
            source_rows = [segment_by_id[sid] for sid in valid_ids]
            merged = self._combine_segment_rows(source_rows)
            merged_values = {
                k: v for k, v in merged.items()
                if k not in {"segment_id", "session_id"}
            }
            updates[int(valid_ids[0])] = merged_values
            deletes |= {int(sid) for sid in valid_ids[1:]}

        return updates, deletes

    def _combine_segment_rows(self, rows: list[dict]) -> dict:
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
        avg_swolf      = sum(r.get("avg_swolf") or 0 for r in rows)
        calories_burned= sum(r.get("calories_burned") or 0 for r in rows)
        stroke_count   = sum(r.get("stroke_count") or 0 for r in rows)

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

    def _insert_segments(self, db_session, segments: list[dict]) -> None:
        stmt = get_upsert_stmt(db_session, segments, RawDataSwimSegment)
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
def _load_segments(db_session, session_id: str, ids: list=[]) -> list[dict]:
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


def _parse_datetime(value):
    """
    解析日期时间字段
    """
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
    normalize = {}
    for segment_id, fields in update_info.items():
        try:
            seg_id = _normalize_segment_id(segment_id)
        except ValueError as e:
            raise ValueError(f"segment_corrections.update 的键无效：{e}")
        
        if not isinstance(fields, dict):
            raise ValueError(f"segment_corrections.update 的字段映射必须是字典，但实际为：{fields}")
        for field, val in fields.items():
            if field not in valid_fields:
                raise ValueError(f"segment_corrections.update 的字段映射中包含无效字段：{field}")
            if field in ("start_time", "end_time"):
                fields[field] = _parse_datetime(val)
        normalize[seg_id] = fields
        segment_ids.add(seg_id)
    update_info.clear()
    update_info.update(normalize)

    return segment_ids


def _check_segment_add_info(add_info: list) -> set:
    """
    检查分段添加信息的格式

    Args:
        add_info: 分段添加信息
    
    Raises:
        ValueError: 分段添加信息格式错误
    """
    if not add_info:
        return set()
    
    if not isinstance(add_info, list):
        raise ValueError("segment_corrections.add 必须为 segment 的列表")
    valid_fields = RawDataSwimSegment.valid_confirm_add_fields()
    for i, segment in enumerate(add_info):
        if not isinstance(segment, dict):
            raise ValueError("segment_corrections.add 的 segment 必须为字典")
        _fields_in_segment = set(segment.keys())
        missing_fields = valid_fields - _fields_in_segment
        if missing_fields:
            raise ValueError(f"segment_corrections.add 的 segment 字段映射中缺失必要字段：{valid_fields - _fields_in_segment}")
        add_info[i] = {k: _parse_datetime(v) if k in ("record_date", "start_time", "end_time") else v
                       for k, v in segment.items()}
            
    return set()
            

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
        try:
            seg_id = _normalize_segment_id(segment_id)
        except ValueError as e:
            raise ValueError(f"segment_corrections.delete 中的 ID 无效：{e}")
        segment_ids.add(seg_id)
    delete_info.clear()
    delete_info.extend(segment_ids)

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
    
    # 扁平列表 → 嵌套列表（单组合并）
    if merge_info and all([isinstance(m, (int, str)) for m in merge_info]):
        _l = merge_info.copy()
        merge_info.clear()
        merge_info.extend([_l])
    
    segment_ids = set()
    for i, merge_pair in enumerate(merge_info):
        if not isinstance(merge_pair, (list, set, tuple)):
            raise ValueError(f"segment_corrections.merge 的每个元素必须是列表，但遇到：{merge_pair}")
        if len(merge_pair) < 2:
            raise ValueError(f"segment_corrections.merge 的每个合并组至少需要2个ID，但 {merge_pair} 只有 {len(merge_pair)} 个")
        
        normalized_pair = []
        for value in merge_pair:
            try:
                seg_id = _normalize_segment_id(value)
            except ValueError as e:
                raise ValueError(f"segment_corrections.merge 中的 ID 无效：{e}")
            normalized_pair.append(seg_id)
        
        segment_ids.update(normalized_pair)
        merge_info[i] = normalized_pair  # 替换为整数列表
    
    return segment_ids


def _normalize_segment_id(value: any) -> int:
    """
    检查并规范化单个 segment_id，确保其为有效的整数类型。
    
    Args:
        value: 待检查的值，可能是 int 或 str
    
    Returns:
        int: 规范化后的整数 ID
    
    Raises:
        ValueError: 当值无法转换为整数时抛出
    """
    if isinstance(value, int):
        return value
    
    if isinstance(value, str):
        if value.isdigit():  # 仅含数字的正整数
            return int(value)
        else:
            raise ValueError(f"segment_id 必须为纯数字字符串，但收到：'{value}'")
    
    raise ValueError(f"segment_id 必须为 int 或 str 类型，但收到：{type(value).__name__} ({value})")


def _expand_confirmation_by_pool_length(db_session: Session,
                                   raw_session: RawDataSwimSession, 
                                   confirmation: dict) -> None:
    """
    扩展修正信息，由于更新了池长和泳姿这些非技术指标
    """
    pool_length_raw = confirmation.get('pool_length')
    if pool_length_raw is None:
        return
    
    try:
        pool_length_value = int(str(pool_length_raw).replace("m", ""))
    except (TypeError, ValueError):
        raise ValueError(f"修正内容中pool_length 必须为 m 后缀的数字，但实际为：{pool_length_raw}")
    segment_corrections = confirmation.get('segment_corrections',{})
    # 需要添加分段修正信息
    raw_segments = segment_corrections.get('raw_segments')
    if raw_segments is None:
        raw_segments = _load_segments(db_session, raw_session.session_id)
        segment_corrections['raw_segments'] = raw_segments
    if raw_segments:
        _original_update = segment_corrections.get('update', {})
        new_raw_segments = []
        for seg in raw_segments:
            if seg['segment_type'] == SegmentTypeEnum.BASIC.value:
                seg['distance_meters'] = pool_length_value
                seg['avg_pace_seconds_per_100m'] = get_avg_pace_per_100m(seg['duration_seconds'],
                                                                        pool_length_value)
                _original_update.setdefault(seg['segment_id'],{}).update({
                    'distance_meters': pool_length_value,
                    'avg_pace_seconds_per_100m': seg['avg_pace_seconds_per_100m']
                })
            new_raw_segments.append(seg)
        segment_corrections['update'] = _original_update
        segment_corrections['raw_segments'] = new_raw_segments
        confirmation['segment_corrections'] = segment_corrections
    
    #检查修正同时有没有传递更正距离
    if confirmation.get('distance_meters') is None:
        # 当确认信息中没有更新距离时，需要补充距离
        confirmation['distance_meters'] = round(raw_session.num_active_lengths * pool_length_value)


def _expand_confirmation_by_swim_style(db_session: Session,
                                       raw_session: RawDataSwimSession, 
                                       confirmation: dict) -> None:
    """
    扩展修正信息，由于更新泳姿需要，主要是非混合泳的处理
    """
    swim_style = confirmation.get('swim_style')
    if swim_style is None:
        return
    
    swim_style = _extract_swim_style(swim_style)
    if swim_style is None:
        raise ValueError(f"修正内容中swim_style 非合法的泳姿名称：{swim_style}")
    if swim_style != "混合泳":
        # 纯单泳姿需要同时更新分段泳姿
        segment_corrections = confirmation.get('segment_corrections',{})
        # 需要添加分段修正信息
        raw_segments = segment_corrections.get('raw_segments')
        if raw_segments is None:
            raw_segments = _load_segments(db_session, raw_session.session_id)
            segment_corrections['raw_segments'] = raw_segments
        if raw_segments:
            _original_update = segment_corrections.get('update', {})
            new_raw_segments = []
            for seg in raw_segments:
                if seg['segment_type'] != SegmentTypeEnum.IDLE.value:
                    seg['swim_style'] = swim_style
                    _original_update.setdefault(seg['segment_id'],{}).update({
                        'swim_style': swim_style
                    })
                new_raw_segments.append(seg)
            segment_corrections['update'] = _original_update
            segment_corrections['raw_segments'] = new_raw_segments
            confirmation['segment_corrections'] = segment_corrections


def _expand_confirmation_by_metric(db_session: Session,
                                   raw_session: RawDataSwimSession, 
                                   confirmation: dict) -> None:
    """
    扩展修正信息，因更新了指标相关信息
    """
    distance_meters_corr = confirmation.get('distance_meters')
    moving_time_corr = confirmation.get('moving_time')
    rest_time_corr = confirmation.get('rest_time')
    stroke_count_corr = confirmation.get('stroke_count')
    avg_pace_seconds_per_100m = confirmation.get('avg_pace_seconds_per_100m')
    metric_is_none = [distance_meters_corr is None, stroke_count_corr is None,
                moving_time_corr is None, rest_time_corr is None]
    if all(metric_is_none):
        return
    
    if distance_meters_corr is not None and distance_meters_corr < 0:
        raise ValueError(f"修正内容中distance_meters 必须为正数，但实际为：{distance_meters_corr}")
    if moving_time_corr is not None and moving_time_corr <= 0:
        raise ValueError(f"修正内容中moving_time 必须为非零正数，但实际为：{moving_time_corr}")
    if rest_time_corr is not None and rest_time_corr < 0:
        raise ValueError(f"修正内容中rest_time 必须为正数，但实际为：{rest_time_corr}")
    if stroke_count_corr is not None and stroke_count_corr < 0:
        raise ValueError(f"修正内容中stroke_count 必须为正数，但实际为：{stroke_count_corr}")
    
    is_no_stroke_activity = any([stroke_count_corr is not None and stroke_count_corr == 0,
                                 distance_meters_corr is not None and distance_meters_corr == 0])
    training_flag = raw_session.training_flag
    if is_no_stroke_activity and training_flag != RawParseTrainingFlags.NO_STROKE.value:
        # 无划臂练习的修正，需要处理分段及计算移动时间
        # 只针对从非无划臂练习转为无划臂练习
        _expand_confirmation_by_no_stroke(db_session, raw_session, confirmation)
    else:
        # 正常活动，或者纯无划臂
        if moving_time_corr is None and rest_time_corr is None:
            moving_time = raw_session.moving_time
            rest_time = raw_session.rest_time
        elif moving_time_corr is None:
            moving_time = round(raw_session.duration_seconds - rest_time_corr, 2)
            rest_time = rest_time_corr
        else:
            moving_time = moving_time_corr
            rest_time = round(raw_session.duration_seconds - moving_time, 2)
        distance_meters = distance_meters_corr if distance_meters_corr is not None else raw_session.distance_meters
        stroke_count = stroke_count_corr if stroke_count_corr is not None else raw_session.stroke_count
        pool_length = confirmation.get('pool_length', raw_session.pool_length)
        if isinstance(pool_length, PoolLengthEnum):
            pool_length = pool_length.value
        pool_length_value = int(str(pool_length).replace("m", ""))
        num_active_lengths = int(distance_meters / pool_length_value)
        if confirmation.get('num_active_lengths') is None and stroke_count > 0:
            confirmation['num_active_lengths'] = num_active_lengths
        confirmation['rest_time'] = rest_time
        confirmation['moving_time'] = moving_time
        if avg_pace_seconds_per_100m is None:
            confirmation['avg_pace_seconds_per_100m'] = get_avg_pace_per_100m(moving_time, distance_meters) or 0
        confirmation['stroke_distance_cm'] = get_avg_stroke_distance_cm(distance_meters, stroke_count) or 0
        confirmation['stroke_rate'] = get_avg_stroke_rate(stroke_count, moving_time)
        confirmation['avg_swolf'] = get_avg_swolf(stroke_count, moving_time, num_active_lengths) or 0


def _expand_confirmation_by_no_stroke(db_session: Session,
                                      raw_session: RawDataSwimSession,
                                      confirmation: dict) -> None:
    """
    扩展修正信息，由于是无划臂活动，需要处理分段及计算移动时间和休息时间
    """
    distance_meters = confirmation.get('distance_meters', raw_session.distance_meters)
    moving_time = confirmation.get('moving_time')
    avg_pace_seconds_per_100m = confirmation.get('avg_pace_seconds_per_100m')
    swim_style = confirmation.get('swim_style', raw_session.swim_style)
    confirmation['training_flag'] = RawParseTrainingFlags.NO_STROKE.value
    confirmation['stroke_distance_cm'] =  0
    confirmation['stroke_rate'] = 0
    confirmation['avg_swolf'] = 0
    confirmation['stroke_count'] = 0

    segment_corrections = confirmation.get('segment_corrections') or {}
    raw_segments = segment_corrections.get('raw_segments')
    if raw_segments is None:
        raw_segments = _load_segments(db_session, raw_session.session_id)
        segment_corrections['raw_segments'] = raw_segments
    if raw_segments:
        del_segment_ids = set()
        original_update = segment_corrections.get('update', {})
        add_segments = segment_corrections.get('add', [])
        lap_segments = [s for s in raw_segments if s['window_type'] == RawSegmentWindowTypeEnum.LAP.value]
        if not lap_segments:
            # FIT文件有可能缺失lap数据的情况，这情况只能通过手动添加lap数据解决，这里只做检查是否输入，是否按顺序要求输入，就只能相信输入方了
            if not add_segments:
                msg = f"""
                缺失手动的lap数据，请查看APP并按展示顺序补充全部lap数据！
                并且填写window_type={RawSegmentWindowTypeEnum.LAP.value}，
                以及如实填写segment_type={SegmentTypeEnum.MANUAL.value} or {SegmentTypeEnum.IDLE.value}
                """
                raise ValueError(msg)
            if moving_time is None:
                moving_time = round(sum(
                    [s['duration_seconds'] for s in add_segments if s['segment_type'] == SegmentTypeEnum.MANUAL.value],
                                        2))
                confirmation['moving_time'] = moving_time

            confirmation['rest_time'] = round(raw_session.duration_seconds - moving_time,2)
            if avg_pace_seconds_per_100m is None:
                confirmation['avg_pace_seconds_per_100m'] = get_avg_pace_per_100m(moving_time, distance_meters) or 0
            return
        lap_segment_df = pd.DataFrame(lap_segments)
        lap_segment_df.set_index('segment_id', inplace=True) 
        # ── 计算活动/空闲分段数量 ──────────────────────────
        active_lap_mask = (lap_segment_df['segment_number'] % 2 == 1)
        idle_lap_mask = (lap_segment_df['segment_number'] % 2 == 0)
        active_count = active_lap_mask.sum()
        idle_count = idle_lap_mask.sum()

        equal_counts, actual_group = determine_equal_no_stroke_counts(
            raw_session.to_dict(), lap_segment_df, active_lap_mask, active_count, idle_count,
        )

        # ── 弃除超出实际分组数的分段 ──────────────────────────
        if actual_group is not None:
            if active_count > actual_group:
                active_indices_to_drop = lap_segment_df[active_lap_mask].index[
                    actual_group:
                ]
                lap_segment_df.drop(active_indices_to_drop, inplace=True)
                del_segment_ids.update(active_indices_to_drop)
            if idle_count > actual_group:
                idle_indices_to_drop = lap_segment_df[idle_lap_mask].index[
                    actual_group:
                ]
                lap_segment_df.drop(idle_indices_to_drop, inplace=True)
                del_segment_ids.update(idle_indices_to_drop)
            # 重新计算 mask 和计数
            active_lap_mask = (lap_segment_df['segment_number'] % 2 == 1)
            idle_lap_mask = (lap_segment_df['segment_number'] % 2 == 0)
            active_count = active_lap_mask.sum()
            idle_count = idle_lap_mask.sum()

        # ── 判断是否需要重新计划移动和休息时间，只有在没有输入移动时间时才需要 ── 
        # - 判断是否实际为相等（多出一个零时长方段视为相等）──
        if moving_time is None:
            if equal_counts:
                # 标准逻辑：活动分段时长和 = 移动时间
                moving_time = round(
                    float(lap_segment_df.loc[active_lap_mask, 'duration_seconds'].sum()), 2
                )
                confirmation['rest_time'] = round(raw_session.duration_seconds - moving_time, 2)
            else:
                # 不等逻辑：空闲分段时长和 = 空闲时间，移动时间 = 总时长 - 空闲时间
                idle_time = round(
                    float(lap_segment_df.loc[idle_lap_mask, 'duration_seconds'].sum()), 2
                )
                moving_time = round(raw_session.duration_seconds - idle_time, 2)
                confirmation['rest_time'] = idle_time
            confirmation['moving_time'] = moving_time
        else:
            confirmation['rest_time'] = round(raw_session.duration_seconds - moving_time,2)        

        lap_segment_df[['distance_meters', "avg_swolf", "stroke_count", "stroke_rate"]] = 0
        lap_segment_df['avg_pace_seconds_per_100m'] = 0.0
        lap_segment_df.loc[idle_lap_mask, ['distance_meters', "avg_swolf", 
                                       "stroke_count", "stroke_rate",
                                       'avg_pace_seconds_per_100m','swim_style']] = None
        lap_segment_df.loc[idle_lap_mask, 'segment_type'] = SegmentTypeEnum.IDLE.value

        # 真实活动分段：数量相同时 = active_lap_mask；实际相等但多一个零时长 → 去掉最后一个
        if equal_counts and active_count > idle_count:
            real_active = active_lap_mask.copy()
            real_active_idx = lap_segment_df[real_active].index
            del real_active[real_active_idx[-1]]
            active_len = idle_count
            lap_segment_df.drop(real_active_idx[-1], inplace=True)
            del_segment_ids.add(real_active_idx[-1])
        else:
            real_active = active_lap_mask
            active_len = active_count
        lap_segment_df.loc[real_active, 'swim_style'] = f"{swim_style}-无划臂"
        if distance_meters and active_len:
            active_indices = lap_segment_df[real_active].index
            segment_distance = int(distance_meters / active_len)
            lap_segment_df.loc[real_active, 'distance_meters'] = segment_distance
            segment_df_duration = lap_segment_df.loc[real_active, 'duration_seconds']
            lap_segment_df.loc[real_active, 'avg_pace_seconds_per_100m'] = (
                segment_df_duration / (segment_distance / 100)
            )

            # 不等时调整最后一个活动分段的时长
            if not equal_counts and active_len > 0:
                if len(active_indices) > 1:
                    prev_active_time = float(
                        lap_segment_df.loc[active_indices[:-1], 'duration_seconds'].sum()
                    )
                else:
                    prev_active_time = 0.0
                last_duration = round(moving_time - prev_active_time, 2)
                if last_duration < 0:
                    last_duration = 0.0
                lap_segment_df.at[active_indices[-1], 'duration_seconds'] = last_duration
                lap_segment_df.at[active_indices[-1], 'avg_pace_seconds_per_100m'] = (
                    last_duration / (segment_distance / 100) if segment_distance > 0 else 0.0
                )

            idle_len = idle_count
            # 当空闲分段数 idle_len == active_len 时，调整最后一个空闲分段时长
            if idle_len > 0 and idle_len == active_len:
                previous_idle = lap_segment_df.loc[idle_lap_mask, 'duration_seconds'].iloc[:-1]
                last_idle = round(confirmation['rest_time'] - float(previous_idle.sum()), 2)
                if last_idle < 0:
                    last_idle = 0.0
                lap_segment_df.at[lap_segment_df[idle_lap_mask].index[-1], 'duration_seconds'] = last_idle

        lap_updates = lap_segment_df[['distance_meters', "avg_swolf", "duration_seconds",
                                       "stroke_count", "stroke_rate", 'segment_type',
                                       'avg_pace_seconds_per_100m','swim_style']
                                       ].replace({np.nan: None, pd.NaT: None}).to_dict(orient='index')
        for sid, update in lap_updates.items():
            if sid in original_update:
                if 'swim_style' in original_update[sid]:
                    update['swim_style'] = original_update[sid]['swim_style']
                original_update[sid].update(update)
            else:
                original_update[sid] = update
        segment_corrections['update'] = original_update
        if del_segment_ids:
            if segment_corrections.get('delete') is None:
                segment_corrections['delete'] = list(del_segment_ids)
            elif segment_corrections.get('delete'):
                segment_corrections['delete'].extend(list(del_segment_ids))
        confirmation['segment_corrections'] = segment_corrections

    anomaly_corrections = confirmation.get('anomaly_corrections',{})
    if 'add' in anomaly_corrections:
        anomalys = set(anomaly_corrections.get('add')) | {RawParseAnomalyFlags.NO_STROKE.value}
        anomaly_corrections['add'] = list(anomalys)
    else:
        anomaly_corrections['add'] = [RawParseAnomalyFlags.NO_STROKE.value]
    confirmation['anomaly_corrections'] = anomaly_corrections
    confirmation['num_active_lengths'] = active_len
    if avg_pace_seconds_per_100m is None:
        confirmation['avg_pace_seconds_per_100m'] = get_avg_pace_per_100m(moving_time, distance_meters) or 0


def _extract_swim_style(swim_style: str) -> str|None:
    """
    验证泳姿是否正确，这里预留了查询泳姿维度表的接口，目前这里直接判断不走数据库查询
    """
    valid_styles = {
        "混合泳":"混合泳",
        "蛙泳":"蛙泳", 
        "自由泳":"自由泳", 
        "蝶泳":"蝶泳", 
        "仰泳":"仰泳",
        "背泳":"仰泳",
        "反蛙泳":"反蛙泳"
        }
    
    return valid_styles.get(swim_style, None)


def _agg_events(events: list) -> list:
    """
    按分割点切分窗口（分割点定义：event_name='swimming' 且 event_type == 'turn'），
    统计每个窗口内的 swimming stroke 次数，并补充分割点上的字段（归属于前一个窗口），
    同时生成 event 列描述窗口内所有事件类型。

    参数:
        events: 事件数据 list，需含 event_name, event_type, event_timestamp
            以及 prev_pool_length_duration_seconds, prev_pool_length_style, total_lengths, distance_meters
        split_point_as_start: 是否将分割点时间作为下一个窗口的开始时间（默认 True）
                              True  -> 分割点本身作为窗口第一条记录
                              False -> 分割点被排除，窗口从分割点后开始

    返回:
        DataFrame，包含列：
            start_time, end_time, stroke_count,
            duration_seconds, swim_style, total_lengths, distance_meters,
            event
    """
    if not events:
        return []
    
    data = pd.DataFrame(events)
    split_on = 'turn'
    # 1. 复制数据，转换时间戳并排序
    data['event_timestamp'] = pd.to_datetime(data['event_timestamp'])
    data = data.sort_values('event_timestamp').reset_index(drop=True)

    # 2. 标记分割点：event_name='swimming' 且 event_type == split_on
    is_split = (data['event_name'] == 'swimming') & (data['event_type'] == split_on)

    # 3. 生成窗口 ID
    group_id = is_split.cumsum()
    data['window_id'] = group_id
    working_data = data.copy()

    # 4. 计算基本统计（start_time, end_time, stroke_count）
    basic_stats = (
        working_data.groupby('window_id', sort=False)
        .agg(
            start_time=('event_timestamp', 'first'),
            end_time=('event_timestamp', 'last'),
            stroke_count=('event_type', lambda x: ((working_data.loc[x.index, 'event_name'] == 'swimming') & (x == 'stroke')).sum())
        )
        .reset_index()
    )

    # 5. 生成 event 描述（需要整个分组 DataFrame）
    def make_event_desc(grp: pd.DataFrame) -> str:
        pairs = grp[['event_name', 'event_type']].drop_duplicates()
        parts = []
        for ename, sub in pairs.groupby('event_name'):
            types = sub['event_type'].unique().tolist()
            types = [t for t in types if pd.notna(t) and t != '']
            if types:
                parts.append(f"{ename} - {', '.join(types)}")
            else:
                parts.append(ename)
        return '; '.join(parts)

    event_desc = (
        working_data.groupby('window_id', sort=False)
        .apply(make_event_desc, include_groups=False)
        .reset_index(name='event')
    )

    # 合并基本统计和 event 描述
    stats = basic_stats.merge(event_desc, on='window_id', how='left')

    # 6. 提取分割点记录中的额外字段（归属于前一个窗口）
    splits = data[is_split].copy()
    if not splits.empty:
        splits['split_order'] = range(len(splits))
        split_fields = (
            splits.groupby('split_order', sort=False)
            .agg(
                duration_seconds=('prev_pool_length_duration_seconds', 'first'),
                swim_style=('prev_pool_length_style', 'first'),
                total_lengths=('total_lengths', 'first'),
                distance_meters=('distance_meters', 'first')
            )
            .reset_index()
            .rename(columns={'split_order': 'window_id'})
        )
        result = stats.merge(split_fields, on='window_id', how='left')
    else:
        result = stats.copy()
        for col in ['duration_seconds', 'swim_style', 'total_lengths', 'distance_meters']:
            result[col] = None

    result.drop(columns='window_id', inplace=True)
    return result.replace({np.nan: None, pd.NaT: None}).to_dict(orient='records')