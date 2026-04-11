# test_database.py

def test_db_connection(db_manager):
    """测试数据库管理器"""
    # 验证db_manager正常工作
    assert db_manager is not None
    
    # 测试获取session
    with db_manager.get_session() as session:
        assert session is not None
        print("数据库连接成功")
