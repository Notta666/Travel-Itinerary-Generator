# -*- coding: utf-8 -*-
"""手册内嵌底图：范围计算、远处机场不影响画面、失败跳过、写进 HTML。不联网。"""
import json
import re
from unittest.mock import patch

from utils.brochure import basemap
from utils.brochure.basemap import bake_basemaps

PNG = b"\x89PNG\r\n\x1a\nfake"
CITY = [[118.088, 24.439], [118.157, 24.437], [118.102, 24.460], [118.075, 24.455]]
AIRPORT = [118.3626, 24.5407]


def _items(locs, day=1):
    return [{"name": f"p{n}", "loc": loc, "type": "sight", "day": day, "seq": n} for n, loc in enumerate(locs, 1)]


class FakeAmap:
    def __init__(self, png=PNG):
        self.png, self.calls = png, []

    def static_map(self, center, zoom, size):
        self.calls.append((center, zoom, size))
        return self.png


def test_projection_round_trip():
    x, y = basemap._project(118.1, 24.46, 13)
    lng, lat = basemap._unproject(x, y, 13)
    assert abs(lng - 118.1) < 1e-9 and abs(lat - 24.46) < 1e-9


def test_day_map_covers_city_not_airport():
    got = bake_basemaps(_items([AIRPORT] + CITY), [], FakeAmap())
    assert [m["day"] for m in got] == [1]
    west, south, east, north = got[0]["b"]
    assert all(west < x < east and south < y < north for x, y in CITY)
    assert not west < AIRPORT[0] < east


def test_all_view_added_for_several_days_and_covers_everything():
    amap = FakeAmap()
    got = bake_basemaps(_items([AIRPORT] + CITY) + _items(CITY, day=2), [], amap)
    assert [m["day"] for m in got] == ["all", 1, 2]
    west, south, east, north = got[0]["b"]
    assert west < CITY[3][0] and AIRPORT[0] < east and south < CITY[1][1] and AIRPORT[1] < north
    assert amap.calls[0][1] < amap.calls[1][1] or amap.calls[1][1] < amap.calls[0][1]


def test_visible_leg_path_is_framed():
    items = _items(CITY[:2])
    leg = {"day": 1, "a": 1, "b": 2, "segs": [{"m": "car", "p": [CITY[0], [118.12, 24.52], CITY[1]]}]}
    north = bake_basemaps(items, [leg], FakeAmap())[0]["b"][3]
    assert north > 24.52


def test_failed_image_is_skipped():
    assert bake_basemaps(_items(CITY), [], FakeAmap(png=None)) == []
    assert bake_basemaps([], [], FakeAmap()) == []


def test_static_map_rejects_error_json():
    from utils.amap_api import AMapClient

    class Resp:
        def __init__(self, body):
            self.body = body

        def read(self):
            return self.body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    with patch("utils.amap_api.urllib.request.urlopen", return_value=Resp(b'{"status":"0"}')):
        assert AMapClient("k").static_map((118.1, 24.4), 12, 640) is None
    with patch("utils.amap_api.urllib.request.urlopen", return_value=Resp(PNG)):
        assert AMapClient("k").static_map((118.1, 24.4), 12, 640) == PNG


def test_page_embeds_basemap():
    from utils.brochure import generate_brochure
    it = [{"day": 1, "foods": [], "pois": [{"name": f"p{n}", "location": loc, "time_slot": f"{9 + n}:00-{9 + n}:30"}
                                           for n, loc in enumerate(CITY)]}]
    with patch("utils.brochure._search_hotels", return_value=[]), \
         patch("utils.amap_api.AMapClient.geocode", return_value=(118.1, 24.4)), \
         patch("utils.amap_api.AMapClient.static_map", return_value=PNG):
        html = generate_brochure(it, "厦门", tips={})
    maps = json.loads(re.search(r"var BASEMAPS=(.*?);\r?\n", html).group(1))
    assert len(maps) == 1 and maps[0]["u"].startswith("data:image/png;base64,")
