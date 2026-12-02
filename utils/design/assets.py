"""共享设计资源：ink.css 与本地 Leaflet，供手册内联与网页端静态服务。"""
from functools import lru_cache
from pathlib import Path

DESIGN_STATIC = Path(__file__).resolve().parent / "static"

INK_CSS = "ink.css"
LEAFLET_JS = "vendor/leaflet/leaflet.js"
LEAFLET_CSS = "vendor/leaflet/leaflet.css"


@lru_cache(maxsize=None)
def read_text(rel: str) -> str:
    base = DESIGN_STATIC.resolve()
    path = (base / rel).resolve()
    if base != path and base not in path.parents:
        raise ValueError(f"路径越界: {rel}")
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".js" and "</script" in text.lower():
        raise ValueError(f"脚本含 </script，无法安全内联: {rel}")
    return text
