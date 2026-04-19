# test_database.py

def test_db_connection(db_manager):
    """测试数据库管理器"""
    # 验证db_manager正常工作
    assert db_manager is not None
    
    # 测试获取session
    with db_manager.get_session() as session:
        assert session is not None
        print("数据库连接成功")


def test_dim_fixtures(db_session):
    """测试 fixtures"""
    # 测试 fixtures
    from swim_mcp.db.models import DimDate, DimSwimStyles

    date = db_session.query(DimDate).first()
    assert date is not None

    stroke = db_session.query(DimSwimStyles).first()
    assert stroke is not None