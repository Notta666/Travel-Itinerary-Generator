# -*- coding: utf-8 -*-
"""手册地图：出行方式判断、跨水路段改走轮渡、取不到路线时的退路、JS Key 的写入。全部 mock，不联网。"""
import re
from unittest.mock import patch

import pytest

from utils.brochure import routes
from utils.brochure.routes import choose_mode, modes_from_text, plan_legs

A, B = [118.0716, 24.4835], [118.0673, 24.4422]


class FakeAmap:
    """记录调用；每种接口返回预设结果。"""

    def __init__(self, **answers):
        self.answers, self.calls = answers, []

    def _get(self, kind, *args):
        self.calls.append((kind, args))
        got = self.answers.get(kind)
        if isinstance(got, Exception):
            raise got
        return got

    def direction_walking(self, a, b):
        return self._get("walk", a, b)

    def direction_bicycling(self, a, b):
        return self._get("ride", a, b)

    def direction_driving(self, a, b):
        return self._get("car", a, b)

    def direction_transit(self, a, b, city, city_to="", depart=""):
        return self._get("transit", a, b, city, city_to, depart) or []


def _path(dist=1000, dur=600, **step):
    return {"distance": dist, "duration": dur, "steps": [{"polyline": "118.07,24.48;118.08,24.47;118.09,24.44", **step}]}


def _line(name, kind):
    return {"bus": {"buslines": [{"name": name, "type": kind, "polyline": "118.07,24.48;118.06,24.45"}]}}


def _trip(transit="", locs=(A, B), **extra):
    stops = [{"name": f"站{n}", "loc": loc, "type": "sight", "day": 1, "seq": n, "time": "09:00-10:30"}
             for n, loc in enumerate(locs, 1)]
    items = [{"name": s["name"], "transit": transit if n else "", "city": "", **extra} for n, s in enumerate(stops)]
    return [{"num": 1, "items": items}], stops


@pytest.mark.parametrize("text,km,mode", [
    ("步行约 10 分钟", 0.9, "walk"),
    ("步行或打车前往", 2.0, "car"),
    ("步行前往", 2.0, "walk"),
    ("步行前往", 8.0, "car"),
    ("坐地铁 1 号线；打车约 12 公里", 10, "transit"),
    ("坐地铁 1 号线", 0.3, "walk"),
    ("不建议步行，打车过去", 1.0, "car"),
    ("沿海边骑行到沙滩", 6, "ride"),
    ("乘船上岛后步行", 4, "ferry"),
    ("", 0.8, "walk"),
    ("", 5, "car"),
])
def test_choose_mode(text, km, mode):
    assert choose_mode(text, km) == mode


def test_modes_keep_order_of_mention():
    assert modes_from_text("打车到码头，再步行") == ["car", "walk"]
    assert modes_from_text(None) == []


def test_road_leg_has_real_path_and_label():
    days, items = _trip("打车过去")
    leg = plan_legs(days, items, "厦门", amap=FakeAmap(car=_path(7494, 960)))[0]
    assert leg["label"] == "打车 · 7.5 公里 · 约 16 分钟"
    assert leg["segs"][0]["m"] == "car" and len(leg["segs"][0]["p"]) == 3
    assert "mode=car" in leg["nav"] and leg["nav"].startswith("https://uri.amap.com/navigation?from=118.0716%2C24.4835")
    assert plan_legs(days, items, "厦门", transport="自驾", amap=FakeAmap(car=_path()))[0]["label"].startswith("驾车")


def test_driving_onto_a_ferry_switches_to_ferry_plan():
    """高德把上鼓浪屿算成 69 分钟车程；应改用含轮渡的换乘方案，并取换乘最少的。"""
    many = {"distance": "7000", "duration": "3000",
            "segments": [_line("M1路(甲--乙)", "普通公交线路"), _line("市民专线(甲--乙)", "轮渡")]}
    one = {"distance": "6000", "duration": "4000", "segments": [_line("东渡-三丘田(甲--乙)", "轮渡")]}
    amap = FakeAmap(car=_path(assistant_action="进入轮渡"), transit=[many, one])
    days, items = _trip("打车过去")
    leg = plan_legs(days, items, "厦门", amap=amap)[0]
    assert leg["mode"] == "ferry" and leg["via"] == ["轮渡"] and leg["dist"] == 6000
    assert [s["m"] for s in leg["segs"]] == ["ferry"]
    assert "以船票为准" in leg["label"]
    assert amap.calls[-1][1][2:] == ("厦门", "厦门", "10:30")  # 按上一站结束时刻查班次


def test_ferry_without_plan_does_not_claim_a_drive_time():
    days, items = _trip("打车过去")
    leg = plan_legs(days, items, "厦门", amap=FakeAmap(car=_path(assistant_action="进入轮渡")))[0]
    assert leg["mode"] == "ferry" and leg["dist"] is None and leg["segs"][0]["m"] == "line"
    assert leg["label"] == "轮渡 · 路程以导航为准"


def test_transit_lines_listed_and_missing_transit_falls_back_to_car():
    plan = [{"distance": "9000", "duration": "3900", "segments": [_line("地铁1号线(镇海路--岩内)", "地铁线路")]}]
    days, items = _trip("坐地铁")
    leg = plan_legs(days, items, "厦门", amap=FakeAmap(transit=plan))[0]
    assert leg["label"] == "地铁1号线 · 9.0 公里 · 约 1 小时 5 分"
    assert plan_legs(days, items, "厦门", amap=FakeAmap(car=_path()))[0]["mode"] == "car"


def test_failures_keep_straight_line_and_stop_after_three():
    locs = [[118.0 + i * 0.05, 24.4] for i in range(9)]
    days, items = _trip("打车", locs)
    amap = FakeAmap(car=RuntimeError("down"))
    legs = plan_legs(days, items, "厦门", amap=amap, max_workers=1)
    assert len(legs) == 8 and len(amap.calls) == 3
    assert all(x["dist"] is None and x["segs"][0]["m"] == "line" for x in legs)


def test_same_place_far_apart_and_missing_location():
    amap = FakeAmap()
    days, items = _trip("", (A, [A[0] + 0.0002, A[1]]))
    assert plan_legs(days, items, "厦门", amap=amap)[0]["label"] == "就在旁边，步行即到"
    days, items = _trip("", (A, [121.47, 31.23]))
    assert plan_legs(days, items, "厦门", amap=amap)[0]["mode"] == "far"
    days, items = _trip("", (A, None))
    assert plan_legs(days, items, "厦门", amap=amap) == []
    assert amap.calls == []


def test_simplify_keeps_ends_and_corners():
    line = [[0, 0], [0.001, 0.0000001], [0.002, 0], [0.002, 0.002]]
    assert routes._simplify(line) == [[0, 0], [0.002, 0], [0.002, 0.002]]


def _render(name="沙坡尾"):
    from utils.brochure import generate_brochure
    it = [{"day": 1, "foods": [], "pois": [
        {"name": "南普陀寺", "location": A, "time_slot": "09:00-10:00"},
        {"name": name, "location": B, "time_slot": "11:00-12:00", "transit": "打车"}]}]
    with patch("utils.brochure._search_hotels", return_value=[]), \
         patch("utils.amap_api.AMapClient.geocode", return_value=(118.1, 24.4)), \
         patch("utils.amap_api.AMapClient.direction_driving", return_value=_path(5000, 900)), \
         patch("utils.config.AMAP_JS_KEY", "js-key-secret"), patch("utils.config.AMAP_KEY", "server-key-secret"), \
         patch("utils.amap_api.AMapClient.static_map", return_value=None), \
         patch("utils.brochure.AMAP_KEY", "server-key-secret"):
        return generate_brochure(it, "厦门", tips={})


def test_page_has_legs_and_no_key():
    html = _render()
    assert "打车 · 5.0 公里 · 约 15 分钟" in html and 'onclick="focusLeg(0)"' in html
    assert 'var AMAP_JS_KEY="";' in html
    assert "js-key-secret" not in html and "server-key-secret" not in html
    assert "路线与用时：" in html


def test_key_is_filled_in_only_when_served():
    from utils.brochure.renderer import with_amap_js_key
    html = _render()
    assert 'var AMAP_JS_KEY="k1";' in with_amap_js_key(html, "k1")
    assert with_amap_js_key(html, "") == html
    assert "</script><b>" not in with_amap_js_key(html, "</script><b>")


def test_leg_names_are_escaped():
    html = _render(name='</script><img src=x onerror=alert(1)>"')
    assert "<img src=x" not in html
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert any("MAP_LEGS=" in s and "function useLeaflet" in s for s in scripts)
