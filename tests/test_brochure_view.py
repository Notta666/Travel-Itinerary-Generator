from utils.brochure import view as v


def test_cn_num():
    assert [v.cn_num(n) for n in (1, 3, 10, 11, 20, 21)] == ["一", "三", "十", "十一", "二十", "二十一"]


def test_clean_url():
    assert v.clean_url(" javascript:alert(1)") == ""
    assert v.clean_url("data:text/html;base64,AAA") == ""
    assert v.clean_url("data:image/png;base64,iVBOR") == "data:image/png;base64,iVBOR"
    assert v.clean_url("https://a.com/x?a=1&b=2") == "https://a.com/x?a=1&b=2"


def test_pv_view_raw_text_and_stale():
    from tests.test_provenance import _sample_inputs
    it, wx, fly = _sample_inputs()
    p = v.pv_view(fly["hotel"]["price_meta"], "酒店价格", "div")
    assert p["stale"] and p["text"].startswith("酒店价格：飞猪 FlyAI · 更新于") and p["text"].endswith("可能已变化，出行前请核实")
    assert v.pv_view({"foo": 1}) is None


def test_cover_multi_city_long():
    c = v.build_cover("杭州+苏州+乌镇", num_days=3, date_range="", people_count=3, budget="共3000元",
                      budget_estimated=True, start_city="上海", transport="", preference="", accommodation="")
    assert c["cities"] == ["杭州", "苏州", "乌镇"] and c["long"] and c["trip_label"] == "三日深度游"
    assert [m["k"] for m in c["meta"]] == ["同行", "出发"]


def test_days_items_and_map():
    from tests.test_provenance import _sample_inputs
    it, wx, _ = _sample_inputs()
    days, items = v.build_days(it, {"西湖": ["javascript:x"]}, wx)
    d = days[0]
    assert d["cn"] == "一" and d["date_label"] == "12月1日"
    assert [i["name"] for i in d["items"]] == ["西湖", "某小吃店", "幻觉景点甲", "灵隐寺", "恶意来源餐厅"]   # 按时段排序
    assert d["items"][0]["photo"] == "" and d["items"][0]["watermark"] == "西"
    assert "未在地图中检索到，请核实" in d["items"][2]["warn"]
    assert all(m["type"] in ("sight", "food") for m in items)
    assert [m["seq"] for m in items] == list(range(1, len(items) + 1))


def test_weather_missing_note():
    assert v.build_weather(None) is None
    w = v.build_weather({"success": False, "note": "超出预报范围"})
    assert w["missing_note"] == "超出预报范围" and w["days"] == []


def test_transport_and_tickets():
    from tests.test_provenance import _sample_inputs
    it, _, fly = _sample_inputs()
    t = v.build_transport(fly, start_city="上海", city="杭州", accommodation="", transport="")
    assert t["legs"][0]["dep"] == "上海" and t["legs"][0]["price"] == 73.0 and "高铁" in t["legs"][0]["method"]
    tk = v.build_tickets(it, fly)
    assert tk[0]["name"] == "灵隐寺" and tk[0]["price"] == "¥75" and tk[0]["pv"][0]["text"].startswith("门票：飞猪 FlyAI")
