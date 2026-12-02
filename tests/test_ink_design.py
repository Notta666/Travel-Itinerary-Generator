from utils.design import assets


def test_ink_css_tokens():
    css = assets.read_text(assets.INK_CSS)
    for tok in ["--paper:#FBFAF7", "--ink:#1C1C1C", "--vermilion:#C23B22", "--line:#E3E0D9",
                "--hill-1:#E6E3DC", "saturate(.55) contrast(.95)", "html.dark", "prefers-reduced-motion",
                ".nophoto", ".pv.stale", ".seal"]:
        assert tok.replace(" ", "") in css.replace(" ", ""), tok
    assert "@font-face" not in css


def test_leaflet_vendored_and_script_safe():
    js = assets.read_text(assets.LEAFLET_JS)
    assert "1.9.4" in js and "</script" not in js
    assert ".leaflet-container" in assets.read_text(assets.LEAFLET_CSS)


def test_read_text_rejects_escape():
    import pytest
    with pytest.raises(ValueError):
        assets.read_text("../assets.py")
