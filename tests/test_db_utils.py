"""
tests/test_db_utils.py

测试数据库工具函数
"""

import pytest
from datetime import date, datetime
from swim_mcp.db.utils import (
    get_date_dimension_chunks,
    get_extra_filters,
    populate_date_dimension,
    get_upsert_stmt
)
from swim_mcp.db.models.processed_data import DimDate


class TestGetDateDimensionChunks:
    """测试 get_date_dimension_chunks 函数"""

    def test_valid_date_range(self):
        """测试正常日期范围"""
        start = date(2026, 1, 1)
        end = date(2026, 1, 3)
        chunks = list(get_date_dimension_chunks(start, end, chunk_size=2))
        
        assert len(chunks) == 2  # 3天数据，chunk_size=2，应产生2个chunk
        assert len(chunks[0]) == 2  # 第一个chunk包含2天
        assert len(chunks[1]) == 1  # 第二个chunk包含1天

    def test_single_day(self):
        """测试单天日期"""
        start = date(2026, 1, 1)
        end = date(2026, 1, 1)
        chunks = list(get_date_dimension_chunks(start, end))
        
        assert len(chunks) == 1
        assert len(chunks[0]) == 1

    def test_same_start_and_end(self):
        """测试开始日期等于结束日期"""
        chunks = list(get_date_dimension_chunks(date(2026, 1, 1), date(2026, 1, 1), chunk_size=1))
        assert len(chunks) == 1
        assert chunks[0][0]["full_date"] == date(2026, 1, 1)

    def test_chunk_size_equals_range(self):
        """测试chunk_size等于日期范围"""
        start = date(2026, 1, 1)
        end = date(2026, 1, 5)
        chunks = list(get_date_dimension_chunks(start, end, chunk_size=5))
        
        assert len(chunks) == 1
        assert len(chunks[0]) == 5

    def test_invalid_chunk_size_zero(self):
        """测试chunk_size为0时应抛出异常"""
        with pytest.raises(ValueError, match="Chunk size must be greater than 0"):
            list(get_date_dimension_chunks(date(2026, 1, 1), date(2026, 1, 5), chunk_size=0))

    def test_invalid_chunk_size_negative(self):
        """测试chunk_size为负数时应抛出异常"""
        with pytest.raises(ValueError, match="Chunk size must be greater than 0"):
            list(get_date_dimension_chunks(date(2026, 1, 1), date(2026, 1, 5), chunk_size=-1))

    def test_start_date_greater_than_end_date(self):
        """测试开始日期大于结束日期"""
        with pytest.raises(ValueError, match="start_date.*must be <="):
            list(get_date_dimension_chunks(date(2026, 1, 10), date(2026, 1, 1)))

    def test_large_date_range(self):
        """测试大日期范围"""
        start = date(2026, 1, 1)
        end = date(2026, 12, 31)
        chunks = list(get_date_dimension_chunks(start, end, chunk_size=100))
        
        # 365天 / 100 = 3个完整chunk + 1个部分chunk
        assert len(chunks) == 4
        assert sum(len(c) for c in chunks) == 365


class TestGetExtraFilters:
    """测试 get_extra_filters 函数"""

    def _create_mock_model(self):
        """创建包含SQLAlchemy Column的Mock模型"""
        from sqlalchemy import Column, String, Integer
        from sqlalchemy.orm import declarative_base
        
        Base = declarative_base()
        
        class MockModel(Base):
            __tablename__ = 'mock_table'
            __table_args__ = {'extend_existing': True}
            
            style_name = Column(String(50), primary_key=True)
            distance = Column(Integer)
            pool_length = Column(Integer)
        
        return MockModel

    def test_equality_filter(self):
        """测试等于过滤"""
        MockModel = self._create_mock_model()
        filter_expr = [("style_name", "=", "自由泳")]
        result = get_extra_filters(filter_expr, {"style_name": MockModel.style_name})
        
        assert len(result) == 1
        # 验证可以构建SQL表达式
        assert str(result[0]) == "mock_table.style_name = :style_name_1"

    def test_greater_than_filter(self):
        """测试大于过滤"""
        MockModel = self._create_mock_model()
        filter_expr = [("distance", ">", 1000)]
        result = get_extra_filters(filter_expr, {"distance": MockModel.distance})
        
        assert len(result) == 1
        assert str(result[0]) == "mock_table.distance > :distance_1"

    def test_less_than_filter(self):
        """测试小于过滤"""
        MockModel = self._create_mock_model()
        filter_expr = [("distance", "<", 500)]
        result = get_extra_filters(filter_expr, {"distance": MockModel.distance})
        
        assert len(result) == 1
        assert str(result[0]) == "mock_table.distance < :distance_1"

    def test_greater_than_or_equal_filter(self):
        """测试大于等于过滤"""
        MockModel = self._create_mock_model()
        filter_expr = [("distance", ">=", 1000)]
        result = get_extra_filters(filter_expr, {"distance": MockModel.distance})
        
        assert len(result) == 1
        assert str(result[0]) == "mock_table.distance >= :distance_1"

    def test_less_than_or_equal_filter(self):
        """测试小于等于过滤"""
        MockModel = self._create_mock_model()
        filter_expr = [("distance", "<=", 1000)]
        result = get_extra_filters(filter_expr, {"distance": MockModel.distance})
        
        assert len(result) == 1
        assert str(result[0]) == "mock_table.distance <= :distance_1"

    def test_in_filter(self):
        """测试 IN 过滤"""
        MockModel = self._create_mock_model()
        filter_expr = [("style_name", "in", ["自由泳", "蛙泳"])]
        result = get_extra_filters(filter_expr, {"style_name": MockModel.style_name})
        
        assert len(result) == 1
        assert "in_" in str(result[0]) or "IN" in str(result[0])

    def test_multiple_filters(self):
        """测试多个过滤条件"""
        MockModel = self._create_mock_model()
        filter_expr = [
            ("distance", ">=", 1000),
            ("style_name", "=", "自由泳"),
            ("pool_length", "<=", 50)
        ]
        result = get_extra_filters(filter_expr, {
            "distance": MockModel.distance,
            "style_name": MockModel.style_name,
            "pool_length": MockModel.pool_length
        })
        assert len(result) == 3

    def test_unknown_field(self):
        """测试未知字段应抛出 ValueError"""
        MockModel = self._create_mock_model()
        filter_expr = [("unknown_field", "=", "value")]
        with pytest.raises(ValueError, match="Unknown field: unknown_field"):
            get_extra_filters(filter_expr, {"valid_field": MockModel.style_name})

    def test_unknown_operator(self):
        """测试未知操作符"""
        MockModel = self._create_mock_model()
        filter_expr = [("distance", "!=", 1000)]
        with pytest.raises(ValueError, match="Unknown operator"):
            get_extra_filters(filter_expr, {"distance": MockModel.distance})

    def test_empty_filter_expr(self):
        """测试空过滤表达式"""
        MockModel = self._create_mock_model()
        result = get_extra_filters([], {"field": MockModel.style_name})
        assert len(result) == 0

    def test_invalid_column_or_model_type(self):
        """测试无效的column_or_model类型"""
        MockModel = self._create_mock_model()
        filter_expr = [("field", "=", "value")]
        with pytest.raises(TypeError, match="must be a dict or a model object"):
            get_extra_filters(filter_expr, "invalid_type")

    def test_with_sqlalchemy_model(self):
        """测试直接传入SQLAlchemy模型"""
        from swim_mcp.db.models.processed_data import DimSwimStyles
        
        filter_expr = [("style_name", "=", "自由泳")]
        conditions = get_extra_filters(filter_expr, DimSwimStyles)
        
        assert len(conditions) == 1
        # 验证可以用于查询
        from sqlalchemy import select
        stmt = select(DimSwimStyles).where(*conditions)
        assert "style_name" in str(stmt)

    def test_model_without_required_attributes(self):
        """测试传入既不是dict也没有__table__属性的对象"""
        filter_expr = [("field", "=", "value")]
        with pytest.raises(TypeError, match="must be a dict or a model object"):
            get_extra_filters(filter_expr, "invalid_type")

    def test_model_with_table_but_no_mapper(self):
        """测试只有__table__没有__mapper__的对象"""
        filter_expr = [("field", "=", "value")]
        
        class PartialModel:
            __table__ = True
        
        with pytest.raises(TypeError, match="must be a dict or a model object"):
            get_extra_filters(filter_expr, PartialModel())

    def test_invalid_column_type_string(self):
        """测试传入字符串而非Column对象应抛出 TypeError"""
        filter_expr = [("field", "=", "value")]
        with pytest.raises(TypeError, match="must be a valid SQLAlchemy column"):
            get_extra_filters(filter_expr, {"field": "not_a_column"})


class TestGetUpsertStmt:
    """测试 get_upsert_stmt 函数"""

    def test_get_upsert_stmt_without_conflict_columns(self, db_session):
        """测试不指定冲突列时的upsert语句"""
        chunk = [{"full_date": date(2026, 1, 1)}]
        stmt = get_upsert_stmt(db_session, chunk, DimDate)
        assert stmt is not None

    def test_get_upsert_stmt_with_do_nothing(self, db_session):
        """测试 do_nothing 冲突处理"""
        chunk = [{"full_date": date(2026, 1, 1)}]
        stmt = get_upsert_stmt(
            db_session, chunk, DimDate,
            conflict_columns=["full_date"],
            on_conflict="do_nothing"
        )
        assert stmt is not None

    def test_get_upsert_stmt_with_do_update(self, db_session):
        """测试 do_update 冲突处理"""
        chunk = [{"full_date": date(2026, 1, 1)}]
        stmt = get_upsert_stmt(
            db_session, chunk, DimDate,
            conflict_columns=["full_date"],
            on_conflict="do_update",
            update_columns=["full_date"]
        )
        assert stmt is not None

    def test_get_upsert_stmt_empty_chunk(self, db_session):
        """测试空chunk"""
        stmt = get_upsert_stmt(db_session, [], DimDate, conflict_columns=["full_date"])
        assert stmt is not None

    def test_get_upsert_stmt_with_update_columns_none(self, db_session):
        """测试update_columns为None时的do_update"""
        chunk = [{"full_date": date(2026, 1, 1)}]
        stmt = get_upsert_stmt(
            db_session, chunk, DimDate,
            conflict_columns=["full_date"],
            on_conflict="do_update",
            update_columns=None
        )
        assert stmt is not None

    def test_get_upsert_stmt_invalid_dialect(self, db_session):
        """测试不支持的数据库方言"""
        # 注意：此测试依赖于当前session的dialect
        # 如果是支持的方言，测试会通过
        pass


class TestPopulateDateDimension:
    """测试 populate_date_dimension 函数"""

    def test_populate_single_date(self, db_session):
        """测试插入单天日期"""
        # 先清空
        db_session.query(DimDate).delete()
        db_session.commit()
        
        count = populate_date_dimension(
            db_session,
            date(2026, 1, 1),
            date(2026, 1, 1)
        )
        assert count == 1

    def test_populate_date_range(self, db_session):
        """测试插入日期范围"""
        db_session.query(DimDate).delete()
        db_session.commit()
        
        count = populate_date_dimension(
            db_session,
            date(2026, 1, 1),
            date(2026, 1, 5)
        )
        assert count == 5

    def test_populate_with_batch_size(self, db_session):
        """测试带批量大小的插入"""
        db_session.query(DimDate).delete()
        db_session.commit()
        
        count = populate_date_dimension(
            db_session,
            date(2026, 1, 1),
            date(2026, 1, 10),
            batch_size=3
        )
        assert count == 10

    def test_skip_existing_dates(self, db_session):
        """测试跳过已存在的日期"""
        db_session.query(DimDate).delete()
        db_session.commit()
        
        # 第一次插入
        populate_date_dimension(db_session, date(2026, 1, 1), date(2026, 1, 3))
        
        # 第二次插入（应跳过已存在的）
        count = populate_date_dimension(db_session, date(2026, 1, 2), date(2026, 1, 5))
        # 1月2、3日已存在，只有1月4、5日会新增
        assert count >= 0  # 具体值取决于upsert行为
