import re
from unittest.mock import patch

def _render(**kw):
    from utils.brochure import generate_brochure
    with patch("utils.brochure._fetch_photos_batch", return_value=kw.pop("photos", {})), \
         patch("utils.brochure._search_hotels", return_value=kw.pop("hotels", [])), \
         patch("utils.amap_api.AMapClient.geocode", return_value=(120.15, 30.25)):
        return generate_brochure(**kw)

def _sample():
    from tests.test_provenance import _sample_inputs
    it, wx, fly = _sample_inputs()
    return dict(itinerary=it, city="杭州", weather=wx, tips={}, flyai_prices=fly, start_city="上海")

def test_single_file_no_foreign_cdn():
    html = _render(**_sample())
    for bad in ("fonts.googleapis", "unpkg.com", "cartocdn", "TripGenius"):
        assert bad not in html
    assert "webrd0{s}.is.autonavi.com" in html and "行旅手记" in html
    assert html.count("<style") == 1 and "@font-face" in html

def test_sections_and_tabs():
    html = _render(**_sample())
    assert "第 一 日" in html and 'data-day="all"' in html
    assert 'onclick="switchMapDay(' in html

def test_blocked_photo_becomes_card():
    s = _sample(); s["photos"] = {"西湖": ["javascript:alert(1)"], "灵隐寺": ["https://img/x.jpg"]}
    html = _render(**s)
    assert "javascript:alert" not in html and 'src=""' not in html
    assert 'class="nophoto"><span>西</span>' in html
    assert 'onerror="inkNoPhoto(this)"' in html and 'data-w="灵"' in html

def test_long_multi_city_cover():
    s = _sample(); s["city"] = "杭州+苏州+乌镇"
    assert "cover-long" in _render(**s)

def test_everything_missing():
    it = [{"day": 1, "pois": [{"name": "外滩", "location": [121.49, 31.24], "time_slot": "09:00-11:00"}], "foods": []}]
    html = _render(itinerary=it, city="上海", tips={})
    body = html.split("</style>", 1)[1]
    assert "外滩" in body and "<img" not in body.split("<script")[0]
    assert "花费" not in body.split("<script")[0]

def test_hotel_select_markup():
    s = _sample()
    s["hotels"] = [{"name": "高德酒店A", "location": "120.1,30.2", "rating": "4.5", "cost": "399", "tel": "", "distance": 100}]
    html = _render(**s)
    assert 'onclick="selectHotel(1,0)"' in html and "更多可订" in html


def test_day_none_renders_clean_numbers():
    it = [{"day": None, "pois": [{"name": "外滩", "location": [121.49, 31.24], "time_slot": "09:00-11:00"}], "foods": []}]
    hotels = [{"name": "某酒店", "location": "121.5,31.2", "rating": "4.5", "cost": "399", "tel": "", "distance": 100}]
    html = _render(itinerary=it, city="上海", tips={}, hotels=hotels)
    assert "第 一 日" in html and 'onclick="selectHotel(1,0)"' in html and 'onclick="switchMapDay(1)"' in html
    assert "None" not in html.split("</style>", 1)[1].split("<script")[0]


def test_font_placeholder_only_replaced_in_style_block():
    s = _sample(); s["city"] = "/*__INK_FONTS__*/杭州"
    html = _render(**s)
    title = re.search(r"<title>(.*?)</title>", html).group(1)
    assert "/*__INK_FONTS__*/" in title and "@font-face" not in title
    style = html.split("<style>", 1)[1].split("</style>", 1)[0]
    assert "@font-face" in style and "/*__INK_FONTS__*/" not in style


def test_script_breakout_in_names_neutralized():
    it = [{"day": 1, "pois": [{"name": "<!--<script>x", "location": [121.49, 31.24], "time_slot": "09:00-11:00"}], "foods": []}]
    html = _render(itinerary=it, city="上海", tips={})
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    js = [x for x in scripts if "MAP_ITEMS" in x][0]
    assert "<!--" not in js and "<script" not in js and "\\u003c!--\\u003cscript>x" in js


def test_topbar_exports_collapsed_with_hrefs():
    html = _render(**_sample(), export_base="杭州_brochure_x")
    assert '<details class="exp">' in html and 'href="%E6%9D%AD%E5%B7%9E_brochure_x.ics"' in html
    assert "window.print()" in html


def test_ink_nophoto_defined_in_head_and_theme_query():
    html = _render(**_sample())
    head = html.split("</head>", 1)[0]
    assert "function inkNoPhoto(" in head and html.count("function inkNoPhoto(") == 1
    assert "theme=(dark|light)" in head and "location.search" in head
