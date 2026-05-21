from pathlib import Path
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from swim_mcp.api import main as api_main
from swim_mcp.api.main import app
from swim_mcp.db.models.raw_data import RawDataFileMetadata, RawPersonalSwimmingData


@pytest.fixture
def api_client(db_manager, monkeypatch, tmp_path):
    """Create a TestClient with DB and auth dependencies patched."""
    app.dependency_overrides[api_main.get_db] = lambda: db_manager
    app.dependency_overrides[api_main.get_current_user] = lambda: "test_user"
    monkeypatch.setattr(api_main, "RAW_FILE_LAYER_DIR", str(tmp_path / "raw_files"))

    client = TestClient(app)
    yield client

    app.dependency_overrides.clear()


def test_file_upload_success(api_client, db_manager):
    sample_file = Path(__file__).resolve().parent / "data" / "2026-05-06-backstroke.json"
    with sample_file.open("rb") as fh:
        response = api_client.post(
            "/api/v1/files/upload",
            files={"file": (sample_file.name, fh.read(), "application/json")},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["duplicate"] is False
    assert body["file_id"] > 0
    assert body["file_name"].endswith(".json")
    assert body["file_hash"]
    assert body["file_size"] > 0
    assert "storage_path" not in body

    with db_manager.read_session() as session:
        record = session.get(RawDataFileMetadata, body["file_id"])
        assert record is not None
        assert record.file_name == body["file_name"]
        assert record.file_hash == body["file_hash"]
        assert record.file_size == body["file_size"]


def test_file_upload_invalid_extension(api_client):
    response = api_client.post(
        "/api/v1/files/upload",
        files={"file": ("invalid.txt", b"hello world", "text/plain")},
    )

    assert response.status_code == 400
    assert "不支持的文件格式" in response.json()["detail"]


def test_file_upload_invalid_json(api_client):
    response = api_client.post(
        "/api/v1/files/upload",
        files={"file": ("invalid.json", b"{not valid json}", "application/json")},
    )

    assert response.status_code == 400
    assert "JSON 文件格式无效" in response.json()["detail"]


def test_data_upload_success(api_client, db_manager):
    upload_payload = [
        {
            "record_date": "2026-02-28 17:45:00",
            "swimming_style": "蝶泳",
            "medley_style": None,
            "training_type": "蝶泳技术",
            "training_plan": "恢复训练计划",
            "duration": "05'30.0",
            "distance": 100,
            "pool_length": "25m",
            "average_pace": "02'07",
            "stroke_rate": 20,
            "stroke_distance": 222,
            "stroke_count": 45,
            "calorie_burnt": 65,
            "average_heart_rate": 148,
            "max_heart_rate": 168,
            "min_heart_rate": 129,
            "swolf": 43,
            "heart_rate_zone_distribution": ">159 : 9%, 31.4\n 150 - 159 : 27%, 01'30\n 141 - 150 : 44%, 02'26\n 132 - 141 : 16%, 54.8\n <132 : 2%, 07.78",
            "moving_time": "02'07.9",
            "rest_time": "03'22.1",
            "tss": 4,
            "epoc": 18,
            "pte": 2.2,
            "temperature": 30,
            "personal_feeling": "良好",
            "remark": "测试上传",
        }
    ]

    response = api_client.post(
        "/api/v1/data/upload",
        json=upload_payload,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["processed"] == 1
    assert body["skipped"] == 0
    assert "message" in body

    with db_manager.read_session() as session:
        row = session.scalar(
            select(RawPersonalSwimmingData).where(
                RawPersonalSwimmingData.record_date == datetime(2026, 2, 28, 17, 45, 0)
            )
        )
        assert row is not None
        assert row.distance == 100
        assert row.swimming_style == "蝶泳"


def test_data_upload_missing_required_field(api_client):
    response = api_client.post(
        "/api/v1/data/upload",
        json=[{"swimming_style": "蝶泳"}],
    )

    assert response.status_code == 422
    assert any(
        error["loc"][-1] == "record_date" for error in response.json()["detail"]
    )
