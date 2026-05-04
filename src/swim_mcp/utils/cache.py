from pathlib import Path
import json


class JsonFileCache:
    def __init__(self, cache_file_path: str):
        self._cache_file_path = Path(cache_file_path)
        self._check_cache_file(".json")
        self._cache = None
        self._need_flush = False

    def _check_cache_file(self, suffix: str):
        path = self._cache_file_path
        if path.suffix != suffix:
            raise ValueError(f"Invalid json file: {path}")
        if not path.exists():
            path.touch()
            path.write_text("{}")

    def load_data(self):
        if not self._cache:
            with self._cache_file_path.open("r", encoding="utf-8") as f:
                self._cache = json.load(f)

    def get(self, key: str) -> str:
        if not self._cache:
            self.load_data()
        return self._cache.get(key)
    
    def set(self, key: str, value: str):
        if not self._cache:
            self.load_data()
        self._cache[key] = value
        self._need_flush = True

    def flush(self):
        if self._need_flush:
            with self._cache_file_path.open("w", encoding="utf-8") as f:
                json.dump(self._cache, f, ensure_ascii=False)