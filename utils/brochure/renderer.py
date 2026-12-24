"""
手册渲染：视图 dict（utils.brochure.view.build_view 产出）→ 单文件 HTML（Jinja2 子模板）。

- 所有外部 / LLM 文本经 Jinja2 autoescape 输出；`|safe` 只用于内联 CSS / Leaflet / 经 _js_json 的地图数据与 Key。
- 字体：模板里的 `/*__INK_FONTS__*/` 占位在渲染后替换为「按本手册实际用字」子集化的 @font-face。
"""
import copy
import html as _html
import json
import re
from functools import lru_cache
from pathlib import Path

try:
    from jinja2 import Environment, FileSystemLoader, select_autoescape
    HAS_JINJA2 = True
except ImportError:
    HAS_JINJA2 = False

from utils.brochure.view import cn_num
from utils.design import assets
from utils.design.fontembed import font_face_css

_TEMPLATE_DIR = Path(__file__).parent / "templates"
_FONT_PLACEHOLDER = "/*__INK_FONTS__*/"
# 脚本里画进地图标记 / 弹层的固定字符（不在 HTML 文本里，需另行并入字体子集）
_SCRIPT_CHARS = "宿住处"
# 地图上每天一色（白字对比度 ≥ 4.5），超过 7 天循环使用
_DAY_COLORS = ("#1565D8", "#C2410C", "#237032", "#8E2FB0", "#C2255C", "#0B7285", "#5F3DC4")
_BIG_NUM = "零壹贰叁肆伍陆柒捌玖拾"

_VIEW_DEFAULTS = {
    "cover": {"city": "", "cities": [], "long": False, "trip_label": "", "date_range": "", "meta": []},
    "days": [],
    "map_items": [],
    "map_days": [],
    "map_legs": [],
    "map_legs_pv": None,
    "basemaps": [],
    "hotels": {"days": [], "more": []},
    "tickets": [],
    "budget": None,
    "weather": None,
    "transport": {"legs": [], "pv": [], "lines": []},
    "food_highlights": [],
    "tips": [],
    "research_source": "",
    "validation_removed": 0,
    "export_base": "",
    "generated_ts": "",
    "heavy_text": "",
}

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<script\b.*?</script>", re.S | re.I)
_STYLE_RE = re.compile(r"<style\b.*?</style>", re.S | re.I)
_LEG_DAY_RE = re.compile(r"^\s*Day\s*(\d+)\s*$", re.I)


def _fmt_ttl(hours):
    if hours % 24 == 0 and hours >= 24:
        return f"{int(hours // 24)} 天"
    return f"{int(hours)} 小时"


def _data_notes():
    """手册页脚「数据说明」：数据源与时效规则（TTL 取自 utils.provenance，保持单一事实来源）。"""
    from utils import provenance as pv
    return [
        "数据来源：高德地图（POI、地址、营业时间、周边酒店价格）；飞猪 FlyAI（机票/高铁/酒店/门票价格）；"
        "高德天气与 Open-Meteo（天气，超出预报范围时为往年同期参考）。",
        "每条价格、营业时间、天气与交通时刻旁标注「来源 · 更新于 MM-DD HH:mm」，时间为数据实际取得时间（缓存命中则为缓存写入时间）。",
        f"时效规则：价格/门票 {_fmt_ttl(pv.TTL_PRICE_HOURS)}、交通时刻 {_fmt_ttl(pv.TTL_SCHEDULE_HOURS)}、"
        f"营业时间 {_fmt_ttl(pv.TTL_OPENING_HOURS)}、天气 {_fmt_ttl(pv.TTL_WEATHER_HOURS)}；"
        "超过时效的数据会灰显并提示「可能已变化，出行前请核实」。",
        "标注「AI 估算，请核实」的数值由大模型生成，并非实时报价，请以商家或官方渠道为准。",
        "标注「未在地图中检索到，请核实」的地点未能在高德地图中找到同名 POI，请出行前自行确认其是否存在。",
    ]


def _js_json(obj):
    r"""Serialize object to JSON safe for embedding in <script> tag.

    Every "<" becomes \u003c (still valid JSON), which neutralizes </script, <script and <!-- alike.
    """
    return json.dumps(obj, ensure_ascii=False).replace("<", "\\u003c")


def _visible_text(html):
    """HTML 中用户可见的文字：去掉 <script>/<style>/标签并还原实体，用于字体子集化取字。"""
    text = _SCRIPT_RE.sub("", html)
    text = _STYLE_RE.sub("", text)
    text = _TAG_RE.sub("", text)
    return _html.unescape(text)


def _big_num(n):
    """1→壹 … 10→拾（分节序号）；超出范围回落为阿拉伯数字。"""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return str(n)
    return _BIG_NUM[n] if 0 < n < len(_BIG_NUM) else str(n)


def _day_color(n):
    return _DAY_COLORS[(int(n) - 1) % len(_DAY_COLORS)]


def _leg_day(label):
    """交通段的 "Day 1" → "第 一 日"；其他文本原样返回。"""
    m = _LEG_DAY_RE.match(str(label or ""))
    return f"第 {cn_num(int(m.group(1)))} 日" if m else str(label or "")


@lru_cache(maxsize=1)
def _get_env():
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        autoescape=select_autoescape(["html", "htm"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["cn"] = cn_num
    env.filters["big"] = _big_num
    env.filters["daycolor"] = _day_color
    env.filters["legday"] = _leg_day
    return env


def render_brochure(view):
    """视图 dict → 完整手册 HTML。缺省键按 _VIEW_DEFAULTS 补空值。"""
    if not HAS_JINJA2:
        raise RuntimeError(
            "Jinja2 is required for brochure rendering. "
            "Install it with: pip install jinja2>=3.0.0"
        )
    ctx = copy.deepcopy(_VIEW_DEFAULTS)
    view = view or {}
    for key, value in view.items():
        ctx[key] = {**ctx[key], **value} if key == "cover" and isinstance(value, dict) else value
    ctx.update(
        data_notes=_data_notes(),
        map_json=_js_json(ctx["map_items"]),
        legs_json=_js_json([{k: leg[k] for k in ("day", "a", "b", "segs")} for leg in ctx["map_legs"]]),
        basemaps_json=_js_json(ctx["basemaps"]),
        colors_json=_js_json({i["day"]: _day_color(i["day"]) for i in ctx["map_items"]}),
        ink_css=assets.read_text(assets.INK_CSS),
        leaflet_css=assets.read_text(assets.LEAFLET_CSS),
        leaflet_js=assets.read_text(assets.LEAFLET_JS),
    )
    page = _get_env().get_template("brochure.html").render(**ctx)
    fonts = font_face_css(_visible_text(page) + _SCRIPT_CHARS, ctx["heavy_text"])
    # 只在 <style> 块内替换占位，避免城市名等用户文本里出现同样的字面量时被误替换
    start = page.index("<style")
    end = page.index("</style>", start)
    block = page[start:end].replace(_FONT_PLACEHOLDER, fonts, 1)
    return page[:start] + block + page[end:]


_NO_KEY = 'var AMAP_JS_KEY="";'


def with_amap_js_key(html, key):
    """网页端打开手册时临时填入高德 JS Key（启用高德原生地图）。手册文件本身始终不含 Key。"""
    return html.replace(_NO_KEY, f'var AMAP_JS_KEY={_js_json(key)};', 1) if key else html
