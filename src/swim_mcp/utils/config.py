from pathlib import Path
from typing import Dict, Any


def get_config(path: str) -> Dict[str, Any]:
    """Get configuration from a path"""
    readers = {
        ".yaml": _yaml_reader,
        ".json": _json_reader,
        ".yml": _yaml_reader,
    }
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")
    ext = path.suffix
    if ext in readers:
        return readers[ext](path)
    else:
        raise ValueError(f"Unsupported file type: {ext}! Supported types: {list(readers.keys())}")


def _yaml_reader(path: Path) -> Dict[str, Any]:
    """Read a YAML file"""
    import yaml

    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)
    

def _json_reader(path: Path) -> Dict[str, Any]:
    """Read a JSON file"""
    import json

    with path.open("r", encoding="utf-8") as f:
        return json.load(f)