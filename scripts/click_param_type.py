"""
scripts/click_param_type.py

Click自定义参数类型
"""
import click
import re
from datetime import datetime
from typing import Tuple, Optional

class YearWeekParamType(click.ParamType):
    """
    自定义类型：年-周 (YYYY-W)
    返回格式: (year, week)
    """
    name = "YEAR_WEEK"
    
    def __init__(self, validate_week_exists: bool = True):
        """
        初始化参数类型
        
        Args:
            validate_week_exists: 是否验证周数在年份中实际存在
        """
        self.validate_week_exists = validate_week_exists
        
    def convert(self, value: str, param: Optional[click.Parameter], ctx: Optional[click.Context]) -> Tuple[int, int]:
        # 使用正则表达式验证格式
        pattern = r'^(\d{4})-(\d{1,2})$'
        match = re.match(pattern, value)
        
        if not match:
            self.fail(f"格式错误: '{value}'。请使用 'YYYY-W' 格式，例如 '2023-52'", param, ctx)
        
        year_str, week_str = match.groups()
        year = int(year_str)
        week = int(week_str)
        
        # 验证年份范围（datetime支持的范围）
        if not 1 <= year <= 9999:
            self.fail(f"年份 {year} 超出有效范围 (1-9999)", param, ctx)
        
        # 验证周数基本范围
        if week < 1 or week > 53:
            self.fail(f"周数 {week} 超出有效范围 (1-53)", param, ctx)
        
        # 如果开启了周数存在性验证
        if self.validate_week_exists and not self._week_exists(year, week):
            self.fail(f"年份 {year} 不存在第 {week} 周", param, ctx)
        
        return (year, week)
    
    def _week_exists(self, year: int, week: int) -> bool:
        """
        检查指定年份是否存在指定的周数
        
        使用ISO周日期标准：
        一年有52或53周
        第1周是包含该年第一个星期四的那一周
        """
        try:
            # 尝试创建指定年份和周的日期
            # 计算该周的第一天（星期一）
            # ISO周日期：1月4日总是在第1周
            
            # 方法1：使用date的isocalendar
            # 查找该年份中任意一天的第1周
            jan4 = datetime(year, 1, 4)
            jan4_year, jan4_week, jan4_weekday = jan4.isocalendar()
            
            # 计算目标周的日期
            # 如果我们要找的周是第1周，但1月4日不是第1周，说明目标周可能不存在
            if week == 1:
                # 检查1月1日到1月7日之间是否有星期四是第1周
                for day in range(1, 8):
                    test_date = datetime(year, 1, day)
                    test_year, test_week, _ = test_date.isocalendar()
                    if test_week == 1:
                        return True
                return False
            
            # 计算该年最后一周
            dec28 = datetime(year, 12, 28)
            last_week = dec28.isocalendar()[1]
            
            # 如果周数在1到最后一周之间，则存在
            return 1 <= week <= last_week
            
        except ValueError:
            return False
    
    def __repr__(self) -> str:
        return "YEAR_WEEK"