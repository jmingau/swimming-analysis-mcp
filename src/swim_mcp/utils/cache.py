from pathlib import Path
import json


class JsonFileCache:
    def __init__(self, cache_file_path: str):
        self._cache_file_path = Path(cache_file_path)
        self._check_cache_file(".json")

    def _check_cache_file(self, suffix: str):
        path = self._cache_file_path
        if path.suffix != suffix:
            raise ValueError(f"Invalid json file: {path}")
        if not path.exists():
            path.touch()
            path.write_text("{}")

    def get(self, key: str) -> str:
        with self._cache_file_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
            return data.get(key)
        return None
    
    def set(self, key: str, value: str):
        with self._cache_file_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        data[key] = value
        with self._cache_file_path.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)