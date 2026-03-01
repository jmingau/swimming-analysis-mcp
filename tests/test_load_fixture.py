# test_load_fixture.py

def test_load_fixture(db_session):
    from swim_mcp.db.fixtures import load_fixture
    from swim_mcp.db.models.processed_data import DimHeartRateZones

    fixture_name = "dim_heart_rate_zones"
    count = load_fixture(db_session, DimHeartRateZones, fixture_name, True)
    zone = db_session.query(DimHeartRateZones).filter(DimHeartRateZones.zone_id == 1).first()
    assert count > 0
    assert zone.zone_name == "主动恢复区"