import asyncio, json, uuid
from unittest.mock import patch
from fastapi.testclient import TestClient
from webapp import main as wm
from webapp.db import _init_db, store_task

def test_design_static_served():
    r = TestClient(wm.app).get("/design/ink.css")
    assert r.status_code == 200 and "--vermilion" in r.text

def test_status_city_field():
    _init_db(); tid = "ink_" + uuid.uuid4().hex[:8]; store_task(tid, "带爸妈去杭州")
    c = TestClient(wm.app)
    assert "city" not in c.get(f"/status/{tid}").json()
    from webapp.task_manager import record_city
    record_city(tid, "杭州")
    assert c.get(f"/status/{tid}").json()["city"] == "杭州"

def test_progress_event_city_optional():
    e = wm._progress_event(3, {"step": "init", "message": "目的地：杭州", "pct": 5, "city": "杭州"})
    assert e.startswith("id: 3\ndata: ") and json.loads(e.split("data: ", 1)[1])["city"] == "杭州"
    assert "city" not in json.loads(wm._progress_event(4, {"step": "geocode", "message": "x", "pct": 9}).split("data: ", 1)[1])

def test_failed_result_page_ink_and_escaped():
    task = {"status": "failed", "error": "<b>坏</b>", "result": {}}
    with patch.object(wm, "_get_task", return_value=task):
        r = asyncio.run(wm.get_result("x"))
    body = r.body.decode()
    assert r.status_code == 400 and "生成失败" in body and "#FBFAF7" in body and "&lt;b&gt;" in body


def test_index_ink_and_features_kept():
    html = TestClient(wm.app).get("/").text
    for s in ["行旅手记", "想去哪里？", "落笔生成", "/design/ink.css", "InkSerif-Regular.woff2",
              'id="goal"', 'id="days"', 'id="people"', 'id="budget"', 'id="startCity"', 'id="hmin"', 'id="hmax"',
              'id="xhsHint"', 'id="brochureFrame"', 'id="cancelBtn"', "tg-theme", "<details"]:
        assert s in html, s
    for step in ["research", "enrich", "distance", "flyai", "tips"]:
        assert f'data-step="{step}"' in html
    for key, label in [("init", "解析"), ("transport_decision", "交通"), ("deliver", "成册")]:
        assert key in html and label in html
    assert "TripGenius" not in html and "fonts.googleapis" not in html
    import re
    sb = re.search(r'<iframe[^>]*id="brochureFrame"[^>]*sandbox="([^"]*)"', html).group(1).split()
    for tok in ["allow-scripts", "allow-popups", "allow-forms", "allow-modals", "allow-downloads",
                "allow-popups-to-escape-sandbox"]:
        assert tok in sb, tok
    assert "allow-same-origin" not in sb


def test_progress_done_only_fills_on_task_done_and_iframe_theme():
    html = TestClient(wm.app).get("/").text
    assert "function markStep(step,final)" in html
    assert "markStep(d.step,d.done===true" in html
    assert "?theme='+theme" in html


def test_result_route_ignores_theme_query():
    _init_db(); tid = "ink_" + uuid.uuid4().hex[:8]
    task = {"status": "completed", "result": {"brochure": "<html>ok</html>", "brochure_path": ""}}
    with patch.object(wm, "_get_task", return_value=task):
        c = TestClient(wm.app)
        for q in ("", "?theme=dark", "?theme=light", "?theme=<script>"):
            r = c.get(f"/result/{tid}{q}")
            assert r.status_code == 200 and r.text == "<html>ok</html>", q


def test_result_route_fills_in_amap_js_key():
    page = '<script>var AMAP_JS_KEY="";</script>'
    task = {"status": "completed", "result": {"brochure": page, "brochure_path": ""}}
    with patch.object(wm, "_get_task", return_value=task):
        with patch.object(wm, "AMAP_JS_KEY", "k1"):
            assert 'AMAP_JS_KEY="k1"' in TestClient(wm.app).get("/result/x").text
        with patch.object(wm, "AMAP_JS_KEY", ""):
            assert TestClient(wm.app).get("/result/x").text == page


def test_index_people_input_has_no_default():
    import re
    html = TestClient(wm.app).get("/").text
    tag = re.search(r'<input id="people"[^>]*>', html).group(0)
    assert 'value="2"' not in tag
    assert 'placeholder="由 AI 判断"' in tag


def test_resolve_people():
    from webapp.task_manager import resolve_people
    assert resolve_people(None, {"people_count": 3}) == 3
    assert resolve_people(4, {"people_count": 3}) == 4
    assert resolve_people(None, {}) == 2
    assert resolve_people(None, {"people_count": "x"}) == 2
    assert resolve_people(None, {"people_count": 0}) == 2
