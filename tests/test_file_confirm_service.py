import pytest
from datetime import datetime, timedelta

from swim_mcp.db.models import (
    RawDataSwimSession,
    RawDataSwimSegment,
    RawDataHeartRateZone,
    RawDataSwimSample,
    RawDataSwimEvent,
)
from swim_mcp.services.file_confirm_service import FileConfirmService
from swim_mcp.db.enums import ConfirmStatusEnum


@pytest.mark.usefixtures("db_manager")
def test_batch_confirm_drafts_confirm_and_segment_corrections(db_manager):
    service = FileConfirmService(db_manager)
    session_id = "20260101000000"

    with db_manager.write_session() as write_session:
        write_session.execute(
            RawDataSwimSession.__table__.insert().values({
                "session_id": session_id,
                "file_id": [1],
                "source_type": ["JSON"],
                "record_date": datetime(2026, 1, 1, 7, 0, 0),
                "swim_style": "自由泳",
                "duration_seconds": 120.0,
                "moving_time": 120.0,
                "rest_time": 0.0,
                "pause_time": 0.0,
                "recovery_time": 0.0,
                "distance_meters": 100,
                "pool_length": "25m",
                "num_active_lengths": 4,
                "avg_pace_seconds_per_100m": 60.0,
                "stroke_rate": 30,
                "stroke_distance_cm": 150,
                "stroke_count": 20,
                "avg_swolf": 40,
                "avg_heart_rate": 120,
                "max_heart_rate": 130,
                "min_heart_rate": 110,
                "calories_burned": 30,
                "tss": 10,
                "epoc": 20,
                "pte": 0.5,
                "trainging_load_peak": 1.0,
                "water_temperature_c": 28,
                "training_flag": "训练",
                "medley_style": None,
                "training_type": None,
                "training_plan": None,
                "personal_feeling": None,
                "remark": None,
                "confirm_status": ConfirmStatusEnum.PENDING,
            })
        )
        write_session.execute(
            RawDataSwimSegment.__table__.insert().values([
                {
                    "segment_id": 1,
                    "session_id": session_id,
                    "file_id": [1],
                    "source_type": ["JSON"],
                    "window_type": None,
                    "start_time": datetime(2026, 1, 1, 7, 0, 0),
                    "end_time": datetime(2026, 1, 1, 7, 1, 0),
                    "record_date": datetime(2026, 1, 1, 7, 0, 0),
                    "segment_number": 1,
                    "segment_type": None,
                    "swim_style": "自由泳",
                    "distance_meters": 50,
                    "duration_seconds": 60.0,
                    "avg_pace_seconds_per_100m": 60.0,
                    "avg_swolf": 40,
                    "avg_heart_rate": 120,
                    "max_heart_rate": 130,
                    "min_heart_rate": 110,
                    "calories_burned": 15,
                    "stroke_rate": 30,
                    "stroke_count": 10,
                    "water_temperature_c": 28,
                },
                {
                    "segment_id": 2,
                    "session_id": session_id,
                    "file_id": [1],
                    "source_type": ["JSON"],
                    "window_type": None,
                    "start_time": datetime(2026, 1, 1, 7, 1, 0),
                    "end_time": datetime(2026, 1, 1, 7, 2, 0),
                    "record_date": datetime(2026, 1, 1, 7, 1, 0),
                    "segment_number": 2,
                    "segment_type": None,
                    "swim_style": "自由泳",
                    "distance_meters": 50,
                    "duration_seconds": 60.0,
                    "avg_pace_seconds_per_100m": 60.0,
                    "avg_swolf": 40,
                    "avg_heart_rate": 120,
                    "max_heart_rate": 130,
                    "min_heart_rate": 110,
                    "calories_burned": 15,
                    "stroke_rate": 30,
                    "stroke_count": 10,
                    "water_temperature_c": 28,
                },
            ])
        )

    result = service.batch_confirm_drafts([
        {
            "session_id": session_id,
            "action": "confirm",
            "training_type": "自由泳技术间歇",
            "segment_corrections": {
                "merge": [[1, 2]]
            }
        }
    ])

    assert result["confirmed"] == 1
    assert result["updated"] == 0
    assert result["deleted"] == 0
    assert result["failed"] == []

    with db_manager.read_session() as read_session:
        raw_session = read_session.get(RawDataSwimSession, session_id)
        assert raw_session is not None
        assert raw_session.confirm_status == ConfirmStatusEnum.CONFIRMED
        assert raw_session.training_type == "自由泳技术间歇"
        assert raw_session.distance_meters == 100
        assert raw_session.stroke_count == 20
        assert raw_session.calories_burned == 30
        assert raw_session.confirmed_at is not None

        segments = read_session.execute(
            RawDataSwimSegment.__table__.select().where(
                RawDataSwimSegment.session_id == session_id
            )
        ).all()
        assert len(segments) == 1
        merged_segment = segments[0]
        assert merged_segment.distance_meters == 50
        assert merged_segment.duration_seconds == 120.0
        assert merged_segment.segment_number == 1
        assert merged_segment.avg_heart_rate == 120


@pytest.mark.usefixtures("db_manager")
def test_batch_confirm_drafts_rejects_legacy_segment_action_format(db_manager):
    service = FileConfirmService(db_manager)
    session_id = "20260101000003"

    with db_manager.write_session() as write_session:
        write_session.execute(
            RawDataSwimSession.__table__.insert().values({
                "session_id": session_id,
                "file_id": [1],
                "source_type": ["JSON"],
                "record_date": datetime(2026, 1, 1, 10, 0, 0),
                "swim_style": "自由泳",
                "duration_seconds": 60.0,
                "distance_meters": 50,
                "pool_length": "25m",
                "confirm_status": ConfirmStatusEnum.PENDING,
            })
        )

    result = service.batch_confirm_drafts([
        {
            "session_id": session_id,
            "action": "confirm",
            "segment_corrections": {
                "segment_action": "merge",
                "action_info": [[1, 2]]
            }
        }
    ])

    assert result["confirmed"] == 0
    assert result["updated"] == 0
    assert result["deleted"] == 0
    assert len(result["failed"]) == 1
    assert "no longer supports legacy" in result["failed"][0]["reason"]


@pytest.mark.usefixtures("db_manager")
def test_batch_confirm_drafts_recomputes_rest_time_when_moving_time_updated(db_manager):
    service = FileConfirmService(db_manager)
    session_id = "20260101000002"

    with db_manager.write_session() as write_session:
        write_session.execute(
            RawDataSwimSession.__table__.insert().values({
                "session_id": session_id,
                "file_id": [1],
                "source_type": ["JSON"],
                "record_date": datetime(2026, 1, 1, 9, 0, 0),
                "swim_style": "自由泳",
                "duration_seconds": 120.0,
                "moving_time": 100.0,
                "rest_time": 20.0,
                "distance_meters": 100,
                "pool_length": "25m",
                "stroke_count": 40,
                "confirm_status": ConfirmStatusEnum.PENDING,
            })
        )

    result = service.batch_confirm_drafts([
        {
            "session_id": session_id,
            "action": "confirm",
            "moving_time": 90.0,
        }
    ])

    assert result["confirmed"] == 1
    assert result["failed"] == []

    with db_manager.read_session() as read_session:
        raw_session = read_session.get(RawDataSwimSession, session_id)
        assert raw_session is not None
        assert raw_session.confirm_status == ConfirmStatusEnum.CONFIRMED
        assert raw_session.moving_time == 90.0
        assert raw_session.duration_seconds == 120.0
        assert raw_session.rest_time == 30.0
        assert raw_session.avg_pace_seconds_per_100m == 90.0
        assert raw_session.stroke_rate == 27
        assert raw_session.stroke_distance_cm == 250
        assert raw_session.avg_swolf == 32


@pytest.mark.usefixtures("db_manager")
def test_batch_confirm_drafts_delete_draft_and_related_data(db_manager):
    service = FileConfirmService(db_manager)
    session_id = "20260101000001"

    with db_manager.write_session() as write_session:
        write_session.execute(
            RawDataSwimSession.__table__.insert().values({
                "session_id": session_id,
                "file_id": [1],
                "source_type": ["JSON"],
                "record_date": datetime(2026, 1, 1, 8, 0, 0),
                "swim_style": "蛙泳",
                "duration_seconds": 60.0,
                "distance_meters": 50,
                "pool_length": "25m",
                "confirm_status": ConfirmStatusEnum.PENDING,
            })
        )
        write_session.execute(
            RawDataSwimSegment.__table__.insert().values({
                "segment_id": 3,
                "session_id": session_id,
                "file_id": [1],
                "source_type": ["JSON"],
                "window_type": None,
                "start_time": datetime(2026, 1, 1, 8, 0, 0),
                "end_time": datetime(2026, 1, 1, 8, 1, 0),
                "record_date": datetime(2026, 1, 1, 8, 0, 0),
                "segment_number": 1,
                "duration_seconds": 60.0,
                "distance_meters": 50,
            })
        )
        write_session.execute(
            RawDataHeartRateZone.__table__.insert().values({
                "session_id": session_id,
                "file_id": 1,
                "source_type": "JSON",
                "record_date": datetime(2026, 1, 1, 8, 0, 0),
                "zone_number": 1,
                "zone_name": "ZONE_1",
                "zone_percentage": 100,
                "zone_seconds": 60,
            })
        )
        write_session.execute(
            RawDataSwimSample.__table__.insert().values({
                "session_id": session_id,
                "file_id": 1,
                "source_type": "JSON",
                "record_date": datetime(2026, 1, 1, 8, 0, 0),
                "sample_timestamp": datetime(2026, 1, 1, 8, 0, 30),
                "heart_rate_bpm": 120,
                "distance_meters": 25,
            })
        )
        write_session.execute(
            RawDataSwimEvent.__table__.insert().values({
                "session_id": session_id,
                "file_id": 1,
                "source_type": "JSON",
                "record_date": datetime(2026, 1, 1, 8, 0, 0),
                "event_timestamp": datetime(2026, 1, 1, 8, 0, 30),
                "event_name": "lap",
                "event_type": "start",
                "prev_pool_length_duration_seconds": 0.0,
                "prev_pool_length_style": None,
                "total_lengths": 1,
                "distance_meters": 25,
            })
        )

    result = service.batch_confirm_drafts([
        {
            "session_id": session_id,
            "action": "delete",
        }
    ])

    assert result["deleted"] == 1
    assert result["confirmed"] == 0
    assert result["updated"] == 0
    assert result["failed"] == []

    with db_manager.read_session() as read_session:
        raw_session = read_session.get(RawDataSwimSession, session_id)
        assert raw_session is None

        segment_count = read_session.execute(
            RawDataSwimSegment.__table__.select().where(
                RawDataSwimSegment.session_id == session_id
            )
        ).all()
        assert len(segment_count) == 0

        hr_zone_count = read_session.execute(
            RawDataHeartRateZone.__table__.select().where(
                RawDataHeartRateZone.session_id == session_id
            )
        ).all()
        assert len(hr_zone_count) == 0

        sample_count = read_session.execute(
            RawDataSwimSample.__table__.select().where(
                RawDataSwimSample.session_id == session_id
            )
        ).all()
        assert len(sample_count) == 0

        event_count = read_session.execute(
            RawDataSwimEvent.__table__.select().where(
                RawDataSwimEvent.session_id == session_id
            )
        ).all()
        assert len(event_count) == 0
