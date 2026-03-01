# test_database.py

def test_db_connection(db_manager):
    """测试数据库管理器"""
    # 验证db_manager正常工作
    assert db_manager is not None
    
    # 测试获取session
    with db_manager.get_session() as session:
        assert session is not None
        print("数据库连接成功")


def test_create_processed_data(db_session):
    """测试创建泳池模型数据"""
    # 测试创建泳池模型数据
    from swim_mcp.db.models.processed_data import DimPools
    pool = DimPools(pool_id=1,
                    pool_name="测试泳池", 
                    pool_length=25,
                    swolf_conversion_factor=1.0,
                    typical_water_temp_min=26,
                    typical_water_temp_max=30)
    db_session.add(pool)
    db_session.commit()
    
    # 验证数据已保存
    saved_pool = db_session.query(DimPools).filter(DimPools.pool_id == 1).first()
    assert saved_pool is not None
    assert saved_pool.pool_name == "测试泳池"


def test_transaction_rollback(db_session):
    """测试事务回滚"""
    # 这个测试结束时，db_session会自动rollback
    from swim_mcp.db.models.processed_data import DimPools

    # 添加数据
    pool = DimPools(pool_id=2,
                    pool_name="测试泳池", 
                    pool_length=50,
                    swolf_conversion_factor=0.5,
                    typical_water_temp_min=26,
                    typical_water_temp_max=30)
    db_session.add(pool)
    db_session.flush()  # 不提交
    # 验证数据已保存
    count = db_session.query(DimPools).count()
    assert count >= 1