"""
models/registry.py

模型类注册器，用于延迟绑定 schema
"""
class ModelRegistry:
    """存储所有具体模型类，用于延迟绑定 schema"""
    def __init__(self):
        self._models = []   # 存储模型类

    def register(self, model_class):
        """注册一个模型类（非抽象）"""
        if model_class.__tablename__:
            self._models.append(model_class)

    def get_all_models(self):
        """返回所有已注册的模型类"""
        return self._models

# 全局单例
model_registry = ModelRegistry()