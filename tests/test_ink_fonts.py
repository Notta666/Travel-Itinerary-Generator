import base64, logging, re
from utils.design import fontembed as fe

SAMPLE = "杭州 第一日 西湖 灵隐寺 楼外楼 步行十五分钟 住处 花费 天气 叮嘱 数据说明 0123456789¥"

def _payloads(css):
    return [base64.b64decode(m) for m in re.findall(r"base64,([A-Za-z0-9+/=]+)", css)]

def test_font_face_two_weights():
    css = fe.font_face_css(SAMPLE, "杭州¥2,860")
    assert css.count("@font-face") == 2
    assert 'font-family:"InkSerif"' in css.replace(" ", "")
    assert "font-weight:400" in css.replace(" ", "") and "font-weight:900" in css.replace(" ", "")
    assert all(p[:4] == b"wOF2" for p in _payloads(css))

def test_empty_heavy_text_skips_black():
    assert fe.font_face_css(SAMPLE, "").count("@font-face") == 1

def test_rare_chars_do_not_crash():
    assert fe.font_face_css("䒩𠀀杭州", "𠀀").count("@font-face") >= 1

def test_fallback_when_font_missing(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(fe, "FONT_REGULAR", tmp_path / "nope.woff2")
    monkeypatch.setattr(fe, "FONT_BLACK", tmp_path / "nope.woff2")
    lg = logging.getLogger("travel_pipeline")  # utils.log 可能令其不向 root 传播，直接挂 caplog handler
    lg.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.WARNING, logger="travel_pipeline"):
            assert fe.font_face_css(SAMPLE, "杭州") == ""
    finally:
        lg.removeHandler(caplog.handler)
    assert "字体" in caplog.text

def test_sample_size_budget():
    regular, black = _payloads(fe.font_face_css(SAMPLE * 3, "杭州¥2,860"))
    print("payload sizes", len(regular), len(black))
    assert len(regular) < 150_000 and len(black) < 150_000
