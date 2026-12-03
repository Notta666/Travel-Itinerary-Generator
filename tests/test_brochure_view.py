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


AMAP = {1: [{"name": "西湖国宾馆(杨公堤店)", "location": "120.1,30.2", "rating": "4.8", "cost": "980", "distance": 300, "tel": ""},
            {"name": "湖滨28酒店", "location": "120.2,30.3", "rating": "", "cost": "", "distance": 0, "tel": ""}]}
FLY = {"hotel": {"items": [{"name": "西湖国宾馆", "price": 900.0, "main_pic": "https://p/1.jpg", "jump_url": "https://f/1"},
                           {"name": "某民宿", "price": 300.0, "main_pic": "", "jump_url": ""}],
                 "price_meta": None}}


def test_hotels_merge_and_more():
    h, items = v.build_hotels(AMAP, FLY, city="杭州", accommodation="")
    opts = h["days"][0]["options"]
    assert opts[0]["price"] == "¥900/晚" and opts[0]["book_url"] == "https://f/1" and opts[0]["selected"]
    assert opts[1]["price"] == "暂无报价" and opts[1]["rating"] == ""
    assert [i["name"] for i in h["more"][0]["items"]] == ["某民宿"]
    # 飞猪 jump_url 被 clean_url 拦成空串时，保留默认飞猪搜索链接
    fly_bad = {"hotel": {"items": [{"name": "西湖国宾馆", "price": 900.0, "main_pic": "", "jump_url": "javascript:alert(1)"}],
                         "price_meta": None}}
    h2, _ = v.build_hotels(AMAP, fly_bad, city="杭州", accommodation="")
    assert h2["days"][0]["options"][0]["book_url"].startswith("https://hotel.fliggy.com/")
    assert {(i["type"], i["hIdx"]) for i in items} == {("hotel", 0), ("hotel", 1)}


def test_budget_user_vs_estimated():
    h, _ = v.build_hotels(AMAP, FLY, city="杭州", accommodation="")
    legs = [{"price": 73.0}]
    tickets = [{"price_min": 75}]
    days = [{"items": [{"kind": "food", "tags": ["人均60"]}]}]
    b = v.build_budget(hotels=h, legs=legs, tickets=tickets, days=days, people_count=3,
                       budget="共3000元", budget_estimated=False)
    assert [p["key"] for p in b["parts"]] == ["住宿", "交通", "门票", "餐饮"]
    assert b["total"] == 900 * 2 + 73 * 3 + 75 * 3 + 60 * 3
    assert b["user_budget_str"] == "¥3,000" and b["has_estimate"] and "含 AI 估算，请核实" in b["basis"]
    b2 = v.build_budget(hotels=h, legs=legs, tickets=tickets, days=days, people_count=3,
                        budget="共3000元", budget_estimated=True)
    assert b2["user_budget_str"] == ""
    assert v.build_budget(hotels={"days": [], "more": []}, legs=[], tickets=[], days=[], people_count=2,
                          budget="", budget_estimated=False) is None


def test_budget_estimated_plumbing():
    import inspect
    from utils import brochure
    assert inspect.signature(brochure.generate).parameters["budget_estimated"].default is False
    assert inspect.signature(brochure.generate_brochure).parameters["budget_estimated"].default is False


def test_none_inputs_do_not_crash():
    days, _ = v.build_days([{"day": 1, "pois": None, "foods": None}], {}, None)
    assert days[0]["items"] == []
    t = v.build_transport({"available": True, "flight": None, "train": None, "hotel": None,
                           "transport_legs": [{"label": None, "type": "train",
                                               "items": [{"price": 10}]}]})
    assert t["legs"]
    assert v.build_tickets([{"day": 1, "pois": [{"name": "A"}]}], {"tickets": {"A": "bad"}}) == []
    assert v.build_weather({"success": True, "forecast": []})["title"] == "天气"
    h, _ = v.build_hotels({1: [{"name": "X", "location": "1,2"}]}, {"hotel": None}, city="杭州", accommodation="")
    assert h["more"] == []


def test_clean_url_blocks_obfuscated_schemes():
    for bad in ("\x01javascript:alert(3)", "java\tscript:alert(2)", "java\nscript:alert(2)",
                "  \x00JaVaScRiPt:alert(1)", "vbscript:x", "file:///etc/passwd", "data:text/html,<b>"):
        assert v.clean_url(bad) == "", repr(bad)
    assert v.clean_url("  https://a.com/x y.jpg ") == "https://a.com/x y.jpg"
    assert v.clean_url("//cdn.a.com/x.jpg") == "//cdn.a.com/x.jpg"
    assert v.clean_url("/rel/x.jpg") == "/rel/x.jpg"
    assert v.clean_url("data:image/webp;base64,AAAA") == "data:image/webp;base64,AAAA"


def test_ticket_book_url_falls_back_when_cleaned_empty():
    it = [{"day": 1, "pois": [{"name": "灵隐寺"}]}]
    fly = {"tickets": {"灵隐寺": {"price_min": 75, "booking_url": "java\tscript:alert(1)"}}}
    tk = v.build_tickets(it, fly)
    assert tk[0]["book_url"].startswith("https://www.fliggy.com/?q=")


def test_day_numbers_are_coerced_ints():
    it = [{"day": None, "pois": [], "foods": []}, {"day": "2", "pois": [], "foods": []},
          {"day": "x'];alert(1)//", "pois": [], "foods": []}]
    days, _ = v.build_days(it, {}, None)
    assert [d["num"] for d in days] == [1, 2, 3]
    assert [d["cn"] for d in days] == ["一", "二", "三"]
    h, items = v.build_hotels({None: [{"name": "X", "location": "1,2"}]}, {}, city="杭州", accommodation="")
    assert h["days"][0]["day"] == 1 and items[0]["day"] == 1


def test_day_items_sorted_chronologically_and_seq_follows():
    day = {"day": 1, "pois": [{"name": "晚间", "time_slot": "19:00", "location": [120.1, 30.1]},
                              {"name": "傍晚前", "time_slot": "16:10", "location": [120.2, 30.2]},
                              {"name": "清晨", "time_slot": "07:30", "location": [120.3, 30.3]},
                              {"name": "午后", "time_slot": "14:00", "location": [120.4, 30.4]}],
           "foods": [{"name": "午餐", "time_slot": "12:00", "location": [120.5, 30.5]},
                     {"name": "早点", "time_slot": "09:00", "location": [120.6, 30.6]}]}
    days, items = v.build_days([day], {}, None)
    assert [i["name"] for i in days[0]["items"]] == ["清晨", "早点", "午餐", "午后", "傍晚前", "晚间"]
    assert [m["name"] for m in items] == ["清晨", "早点", "午餐", "午后", "傍晚前", "晚间"]
    assert [m["seq"] for m in items] == [1, 2, 3, 4, 5, 6]


def test_day_items_order_matches_ics_export():
    from utils import exporters
    day = {"day": 1, "pois": [{"name": "A", "time_slot": "下午"}, {"name": "B", "time_slot": "08:30-10:00"},
                              {"name": "C", "time_slot": ""}],
           "foods": [{"name": "D", "time_slot": "晚上"}, {"name": "E", "time_slot": "11:00"}]}
    days, _ = v.build_days([day], {}, None)
    exp = [s["name"] for s in exporters._day_slots(day, {})]
    assert [i["name"] for i in days[0]["items"]] == exp


def test_parse_user_budget_total_returns_typed_total():
    assert v.parse_user_budget_total("共2500元", 3, 2) == 2500
    assert v.parse_user_budget_total("共1000元", 3, 2) == 1000
    assert v.parse_user_budget_total("人均每天500", 2, 3) == 3000


def test_watermark_strips_city_and_brackets():
    assert v._watermark("杭州西湖亚朵酒店", ["杭州"]) == "西"
    assert v._watermark("（新）楼外楼") == "新"
    assert v._watermark("杭州", ["杭州"]) == "杭"
    assert v._watermark("西湖") == "西"
    assert v._watermark("") == ""


def test_weather_success_without_forecast_is_missing():
    w = v.build_weather({"success": True, "city": "杭州", "forecast": []})
    assert w["missing_note"] == "天气数据暂缺" and w["days"] == []
    w = v.build_weather({"success": True, "forecast": [], "note": "暂无预报"})
    assert w["missing_note"] == "暂无预报"


def test_period_words_sort_specific_before_single_char():
    from utils.exporters import sort_minute
    labels = ["夜间小吃/甜品", "下午", "晚餐", "早餐", "傍晚", "午餐", "上午"]
    assert sorted(labels, key=sort_minute) == ["早餐", "上午", "午餐", "下午", "傍晚", "晚餐", "夜间小吃/甜品"]


def test_build_days_interleaves_period_words():
    day = {"day": 1,
           "pois": [{"name": "P下午", "time_slot": "下午"}, {"name": "P傍晚", "time_slot": "傍晚"},
                    {"name": "P上午", "time_slot": "上午"}],
           "foods": [{"name": "F晚餐", "time_slot": "晚餐"}, {"name": "F早餐", "time_slot": "早餐"},
                     {"name": "F午餐", "time_slot": "午餐"}]}
    days, _ = v.build_days([day], {}, None)
    assert [i["name"] for i in days[0]["items"]] == ["F早餐", "P上午", "F午餐", "P下午", "P傍晚", "F晚餐"]
