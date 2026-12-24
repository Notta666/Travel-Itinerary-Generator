# -*- coding: utf-8 -*-
"""手册地图的分段路线：每天相邻两站之间怎么走、多远、多久、实际道路线形。

在生成手册时用高德 Web 服务算好并写进 HTML，浏览器端不再请求路线接口。
任何一段取不到都退回「直线 + 不写距离」，不影响手册生成。
"""
import logging
import math
import re
import threading
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger("travel_pipeline")

# 行程里的交通说明 → 出行方式；同时写了几种时按出现先后取第一个走得通的
_MODE_WORDS = (
    ("ferry", r"轮渡|渡轮|乘船|坐船|搭船|船票"),
    ("transit", r"地铁|公交|巴士|轻轨|BRT"),
    ("ride", r"骑行|骑车|骑电动车|单车|自行车|骑到|骑去"),
    ("walk", r"步行|走路|走到|徒步"),
    ("car", r"打车|出租|网约车|自驾|驾车|开车|包车"),
)
_NEGATED = re.compile(r"(?:不要|不用|不必|不建议|不推荐|无需|别|勿)[^，。；,;]{0,4}$")
MODE_LABELS = {"walk": "步行", "ride": "骑行", "car": "打车", "transit": "公交地铁", "ferry": "轮渡"}
_NAV_MODES = {"walk": "walk", "ride": "ride", "car": "car", "transit": "bus", "ferry": "bus"}

WALK_DEFAULT_KM = 1.2   # 没写怎么走时，直线这么近就按步行
WALK_MAX_KM = 3.0       # 写了步行，但直线超过这个距离就不信
RIDE_MAX_KM = 25.0
SHORT_HOP_KM = 0.6      # 这么近时，即使写了打车 / 地铁也按步行
SAME_PLACE_KM = 0.06
FAR_KM = 150.0          # 跨城大交通：手册另有「交通」一节，这里只连虚线
_SIMPLIFY_DEG = 0.00006  # 约 6 米
_MAX_FAILS = 3          # 连续失败这么多次后不再请求（断网 / 配额用尽）


def distance_km(a, b):
    """两点（经度, 纬度）的直线距离，公里。"""
    dx = (a[0] - b[0]) * math.cos(math.radians((a[1] + b[1]) / 2))
    return math.hypot(dx, a[1] - b[1]) * 111.2


def modes_from_text(text):
    """交通说明里提到的出行方式，按出现先后去重。"""
    found = []
    for mode, words in _MODE_WORDS:
        for m in re.finditer(words, str(text or "")):
            if not _NEGATED.search(text[:m.start()]):
                found.append((m.start(), mode))
                break
    return [mode for _, mode in sorted(found)]


def choose_mode(text, km):
    """按交通说明和直线距离选一种出行方式。"""
    if km <= SAME_PLACE_KM:
        return "walk"
    modes = modes_from_text(text)
    if "ferry" in modes:
        return "ferry"
    if km <= SHORT_HOP_KM and "ride" not in modes:
        return "walk"
    for mode in modes:
        if mode == "walk" and km > (WALK_DEFAULT_KM if len(modes) > 1 else WALK_MAX_KM):
            continue
        if mode == "ride" and km > RIDE_MAX_KM:
            continue
        return mode
    return "walk" if km <= WALK_DEFAULT_KM else "car"


def _simplify(pts, tol=_SIMPLIFY_DEG):
    """道格拉斯-普克抽稀（迭代版），减小手册体积。"""
    if len(pts) < 3:
        return pts
    keep = {0, len(pts) - 1}
    stack = [(0, len(pts) - 1)]
    while stack:
        lo, hi = stack.pop()
        (x1, y1), (x2, y2) = pts[lo], pts[hi]
        dx, dy = x2 - x1, y2 - y1
        norm = math.hypot(dx, dy)
        best, idx = 0.0, None
        for i in range(lo + 1, hi):
            x, y = pts[i]
            d = abs(dy * (x - x1) - dx * (y - y1)) / norm if norm else math.hypot(x - x1, y - y1)
            if d > best:
                best, idx = d, i
        if idx is not None and best > tol:
            keep.add(idx)
            stack += [(lo, idx), (idx, hi)]
    return [pts[i] for i in sorted(keep)]


def _points(*polylines):
    """高德 "经度,纬度;…" 线形 → [[经度, 纬度], …]（去掉相邻重复点）。"""
    out = []
    for line in polylines:
        for pair in str(line or "").split(";"):
            try:
                x, y = pair.split(",")
                p = [round(float(x), 5), round(float(y), 5)]
            except ValueError:
                continue
            if not out or out[-1] != p:
                out.append(p)
    return out


def _seg(mode, *polylines):
    pts = _simplify(_points(*polylines))
    return [{"m": mode, "p": pts}] if len(pts) >= 2 else []


def _crosses_water(steps):
    """高德会把轮渡当成一段路算进驾车 / 步行 / 骑行路线，用时却不是真的过渡时间。"""
    for s in steps or []:
        if str(s.get("walk_type", "")) == "30" or "轮渡" in f"{s.get('assistant_action')}{s.get('instruction')}":
            return True
    return False


def _direct(mode, route):
    steps = route.get("steps") or []
    segs = _seg(mode, *[s.get("polyline") for s in steps])
    if not segs:
        return None
    return {"mode": mode, "dist": route["distance"], "dur": route["duration"], "segs": segs, "via": []}


def _transit(transits, ferry=False):
    """公交 / 地铁 / 轮渡换乘方案 → 分段线形；ferry=True 时只看含轮渡的方案，取换乘最少的。"""
    def is_ferry(line):
        return "轮渡" in str(line.get("type", ""))

    def lines(t):
        out = []
        for s in t.get("segments") or []:
            found = (s.get("bus") or {}).get("buslines") or []
            out += found[:1]
        return out

    options = [t for t in transits or [] if lines(t)]
    if ferry:
        options = sorted((t for t in options if any(is_ferry(x) for x in lines(t))), key=lambda t: len(lines(t)))
    if not options:
        return None
    best = options[0]
    segs, via = [], []
    for s in best.get("segments") or []:
        walking = s.get("walking") or {}
        segs += _seg("walk", *[w.get("polyline") for w in walking.get("steps") or []])
        for line in ((s.get("bus") or {}).get("buslines") or [])[:1]:
            water = is_ferry(line)
            segs += _seg("ferry" if water else "transit", line.get("polyline"))
            name = "轮渡" if water else re.sub(r"[（(].*", "", str(line.get("name") or "")).strip()
            if name and name not in via:
                via.append(name)
    if not segs:
        return None
    return {"mode": "ferry" if "轮渡" in via else "transit", "dist": int(best["distance"]),
            "dur": int(best["duration"]), "segs": segs, "via": via}


def _fetch(amap, a, b, mode, city, city_to, depart=""):
    """取一段路线；取不到返回 None。跨水路段自动改按轮渡 + 公交查询。"""
    if mode in ("transit", "ferry"):
        found = _transit(amap.direction_transit(a, b, city, city_to, depart), ferry=mode == "ferry")
        if found or mode == "ferry":
            return found
        mode = "car"
    call = {"walk": amap.direction_walking, "ride": amap.direction_bicycling, "car": amap.direction_driving}[mode]
    route = call(a, b)
    if not route:
        return None
    if _crosses_water(route.get("steps")):
        return _transit(amap.direction_transit(a, b, city, city_to, depart), ferry=True) or {"mode": "ferry"}
    return _direct(mode, route)


def _fmt_dist(m):
    return f"{m} 米" if m < 1000 else f"{m / 1000:.1f} 公里"


def _fmt_dur(sec):
    mins = max(1, round(sec / 60))
    return f"{mins} 分钟" if mins < 60 else f"{mins // 60} 小时" + (f" {mins % 60} 分" if mins % 60 else "")


def _label(leg, self_drive=False):
    if leg["mode"] == "far":
        return "跨城路段，见「交通」一节"
    head = " → ".join(leg["via"]) or MODE_LABELS[leg["mode"]]
    if self_drive and leg["mode"] == "car":
        head = "驾车"
    if leg.get("near"):
        return "就在旁边，步行即到"
    if leg["dist"] is None:
        return f"{head} · 路程以导航为准"
    text = f"{head} · {_fmt_dist(leg['dist'])} · 约 {_fmt_dur(leg['dur'])}"
    return text + " · 码头与班次以船票为准" if leg["mode"] == "ferry" else text


def _uri_point(loc, name):
    return f"{loc[0]},{loc[1]},{str(name).replace(',', ' ')}"


def navigation_url(a, b, mode):
    """高德 URI API 路径规划链接（手机装了高德 App 时直接唤起；不需要 Key）。"""
    return "https://uri.amap.com/navigation?" + urllib.parse.urlencode({
        "from": _uri_point(a["loc"], a["name"]), "to": _uri_point(b["loc"], b["name"]),
        "mode": _NAV_MODES.get(mode, "car"), "src": "travel-brochure", "callnative": "1"})


def place_url(item):
    """高德 URI API 地点标注链接。"""
    return "https://uri.amap.com/marker?" + urllib.parse.urlencode({
        "position": f"{item['loc'][0]},{item['loc'][1]}", "name": item["name"],
        "src": "travel-brochure", "callnative": "1"})


def plan_legs(days, map_items, city="", transport="", amap=None, max_workers=3):
    """每天相邻两站一段：[{day, a, b, from, to, mode, dist, dur, segs, via, label, nav}]。

    days / map_items 为 view.build_days 的产出；没有坐标的站点跳过，前后两站直接相连。
    """
    if amap is None:
        from utils.amap_api import AMapClient
        amap = AMapClient()
    texts = {(d["num"], n): it for d in days or [] for n, it in enumerate(d["items"], 1)}
    pairs = []
    for d in days or []:
        stops = [i for i in map_items or [] if i["day"] == d["num"] and i["type"] != "hotel" and i.get("loc")]
        pairs += list(zip(stops, stops[1:]))

    fails, lock = [0], threading.Lock()

    def one(pair):
        a, b = pair
        ia, ib = texts.get((a["day"], a["seq"]), {}), texts.get((b["day"], b["seq"]), {})
        km = distance_km(a["loc"], b["loc"])
        leg = {"day": a["day"], "a": a["seq"], "b": b["seq"], "from": a["name"], "to": b["name"],
               "mode": "far" if km > FAR_KM else choose_mode(ib.get("transit"), km),
               "dist": None, "dur": None, "via": [], "near": km <= SAME_PLACE_KM,
               "segs": [{"m": "line", "p": [list(a["loc"]), list(b["loc"])]}]}
        if leg["mode"] != "far" and not leg["near"] and fails[0] < _MAX_FAILS:
            found = None
            try:
                city_a, city_b = ia.get("city") or city, ib.get("city") or city
                clock = re.findall(r"\d{1,2}:\d{2}", str(a.get("time") or ""))
                found = _fetch(amap, a["loc"], b["loc"], leg["mode"], city_a, city_b, clock[-1] if clock else "")
            except Exception as e:
                logger.warning(f"  ⚠️ 路线查询失败 {a['name']} → {b['name']}: {type(e).__name__}")
            with lock:
                fails[0] = 0 if found else fails[0] + 1
            leg.update(found or {})
        leg["label"] = _label(leg, self_drive="自驾" in str(transport or ""))
        leg["nav"] = navigation_url(a, b, leg["mode"])
        return leg

    if not pairs:
        return []
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        return list(ex.map(one, pairs))
