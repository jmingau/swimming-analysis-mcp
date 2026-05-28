from pathlib import Path
from typing import Dict, Any
import os


def get_config(path: str) -> Dict[str, Any]:
    """Get configuration from a path"""
    readers = {
        ".yaml": _yaml_reader,
        ".json": _json_reader,
        ".yml": _yaml_reader,
    }
    root_dir = Path(os.getenv("ROOT_DIR", Path(__file__).parent.parent.parent.parent))
    conf_dir = Path(os.getenv("CONF_DIR", root_dir / "conf"))
    path = Path(path)
    if path.is_absolute():
        # Absolute path provided, use as is
        full_path = path
    else:
        # Relative path, resolve against ROOT_DIR or CONF_DIR
        if path.parent == Path("."):
            full_path = conf_dir / path.relative_to(conf_dir)
        else:
            full_path = root_dir / path
    if not full_path.exists():
        raise FileNotFoundError(f"Config file not found: {full_path}")
    ext = full_path.suffix
    if ext in readers:
        return readers[ext](full_path)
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