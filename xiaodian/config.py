"""配置加载：config.yaml + .env（不依赖 python-dotenv）。"""
from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def _load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


def load(config_path: str | Path | None = None) -> dict:
    _load_env(ROOT / ".env")
    path = Path(config_path) if config_path else ROOT / "config.yaml"
    with path.open("r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    paths = cfg.setdefault("paths", {})
    for key in ("db", "raw", "out"):
        paths[key] = str((ROOT / paths.get(key, f"data/{key}")).resolve())
    return cfg