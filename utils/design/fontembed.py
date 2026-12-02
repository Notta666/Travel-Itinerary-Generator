"""手册字体按需内嵌：把预子集的思源宋体再子集到实际用字，输出 base64 @font-face。"""
import base64
import io
import logging
from functools import lru_cache
from pathlib import Path

from utils.design.assets import DESIGN_STATIC

FONT_REGULAR = DESIGN_STATIC / "fonts" / "InkSerif-Regular.woff2"
FONT_BLACK = DESIGN_STATIC / "fonts" / "InkSerif-Black.woff2"

_log = logging.getLogger("travel_pipeline")


@lru_cache(maxsize=4)
def _font_bytes(path_str: str) -> bytes:
    return Path(path_str).read_bytes()


def subset_woff2(font_path: Path, text: str) -> bytes:
    from fontTools.subset import Options, Subsetter
    from fontTools.ttLib import TTFont

    font = TTFont(io.BytesIO(_font_bytes(str(font_path))))
    opts = Options()
    opts.flavor = "woff2"
    opts.hinting = False
    opts.desubroutinize = True
    opts.layout_features = list(opts.layout_features) + ["vert", "vrt2"]
    opts.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]
    sub = Subsetter(options=opts)
    sub.populate(text=text)
    sub.subset(font)
    font.flavor = "woff2"
    buf = io.BytesIO()
    font.save(buf)
    return buf.getvalue()


def _face(font_path: Path, weight: int, text: str) -> str:
    data = subset_woff2(font_path, text)
    b64 = base64.b64encode(data).decode("ascii")
    return (
        '@font-face{font-family:"InkSerif";font-style:normal;'
        f"font-weight:{weight};font-display:swap;"
        f'src:url(data:font/woff2;base64,{b64}) format("woff2")}}'
    )


def font_face_css(regular_text: str, heavy_text: str) -> str:
    try:
        parts = []
        if regular_text:
            parts.append(_face(FONT_REGULAR, 400, regular_text))
        if heavy_text:
            parts.append(_face(FONT_BLACK, 900, heavy_text))
        return "\n".join(parts)
    except Exception as e:  # fontTools 缺失、文件缺失、子集失败一律降级为系统字体
        _log.warning("字体内嵌失败，降级为系统字体: %s", e)
        return ""
