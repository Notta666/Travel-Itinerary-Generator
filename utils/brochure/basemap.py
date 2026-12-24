# -*- coding: utf-8 -*-
"""手册内嵌底图：每天一张 + 全程一张高德静态地图，直接写进 HTML。

聊天软件、文件预览之类的查看器会拦掉外部请求，地图脚本和瓦片都加载不出来；
有了内嵌底图，这些地方打开也能看到完整地图。能联网时，清晰的在线底图会盖在上面。
"""
import base64
import logging
import math

from utils.brochure.routes import distance_km

logger = logging.getLogger("travel_pipeline")

SIZE = 640              # 图片覆盖的边长（网页地图像素）；scale=2 时实际像素翻倍
FIT_W, FIT_H = 235, 300  # 手机上地图去掉边距后的可用范围，与 brochure.js 的 fit 边距对应
MAX_ZOOM = 16
MAIN_AREA_KM = 9.0      # 与 brochure.js 的 mainArea 一致


def _project(lng, lat, zoom):
    """经纬度 → Web 墨卡托像素。"""
    n = 256 * 2 ** zoom
    return (lng + 180) / 360 * n, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n


def _unproject(x, y, zoom):
    n = 256 * 2 ** zoom
    return x / n * 360 - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))


def _main_area(points):
    """去掉离其余地点很远的机场 / 车站（同 brochure.js 的 mainArea）。"""
    if len(points) < 4:
        return points
    mid = [sorted(p[k] for p in points)[len(points) // 2] for k in (0, 1)]
    near = [p for p in points if distance_km(p, mid) < MAIN_AREA_KM]
    return near if len(near) >= 3 else points


def _frame(points):
    """能装下这些点的（中心经度, 中心纬度, 缩放级别）。"""
    lngs, lats = [p[0] for p in points], [p[1] for p in points]
    for zoom in range(MAX_ZOOM, 3, -1):
        x1, y1 = _project(min(lngs), max(lats), zoom)
        x2, y2 = _project(max(lngs), min(lats), zoom)
        if x2 - x1 <= FIT_W and y2 - y1 <= FIT_H:
            break
    return (*_unproject((x1 + x2) / 2, (y1 + y2) / 2, zoom), zoom)


def _bounds(lng, lat, zoom):
    """图片四至 [西, 南, 东, 北]。"""
    x, y = _project(lng, lat, zoom)
    west, north = _unproject(x - SIZE / 2, y - SIZE / 2, zoom)
    east, south = _unproject(x + SIZE / 2, y + SIZE / 2, zoom)
    return [round(v, 6) for v in (west, south, east, north)]


def _view_points(day, map_items, legs):
    """某天（或 "all"）默认画面里的点：主要地点 + 两头都在画面里的路段。"""
    items = [i for i in map_items if i.get("loc") and (day == "all" or i["day"] == day)
             and (i["type"] != "hotel" or not i.get("hIdx"))]
    pts = [tuple(i["loc"]) for i in items]
    if day == "all":
        shown = pts
    else:
        shown = _main_area(pts)
    seen = {(i["day"], i["seq"]) for i in items if i["type"] != "hotel" and tuple(i["loc"]) in set(shown)}
    out = list(shown)
    for leg in legs or []:
        if (leg["day"], leg["a"]) in seen and (leg["day"], leg["b"]) in seen:
            out += [tuple(p) for s in leg["segs"] for p in s["p"]]
    return out


def bake_basemaps(map_items, legs, amap):
    """→ [{"day": 天号或 "all", "b": [西, 南, 东, 北], "u": data URI}]；取不到的那张跳过。"""
    days = sorted({i["day"] for i in map_items or [] if i.get("loc")})
    views = (["all"] if len(days) > 1 else []) + days

    def one(day):
        points = _view_points(day, map_items, legs)
        if not points:
            return None
        lng, lat, zoom = _frame(points)
        # 静态地图的 zoom 比网页地图小一级时，画面范围正好对应（已与在线瓦片逐像素比对）
        png = amap.static_map((round(lng, 6), round(lat, 6)), zoom - 1, SIZE)
        if not png:
            logger.warning(f"  ⚠️ 内嵌底图获取失败: {day}")
            return None
        return {"day": day, "b": _bounds(lng, lat, zoom),
                "u": "data:image/png;base64," + base64.b64encode(png).decode("ascii")}

    return [m for m in map(one, views) if m]
