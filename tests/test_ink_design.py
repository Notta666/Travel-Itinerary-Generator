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


def _rule(css, selector):
    import re
    m = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert m, selector
    return m.group(1)


def _lum(hex_):
    h = hex_.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    ch = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in ch]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_ink3_meets_wcag_aa_and_stale_not_fainter():
    import re
    css = assets.read_text(assets.INK_CSS).replace(" ", "")
    assert "--ink-3:#6B6B6B" in css
    light = re.search(r"--ink-3:(#[0-9A-Fa-f]{3,6})", css).group(1)
    dark = re.search(r"html\.dark\{[^}]*--ink-3:(#[0-9A-Fa-f]{3,6})", css).group(1)
    assert _contrast(light, "#FBFAF7") >= 4.5
    assert _contrast(dark, "#141413") >= 4.5
    assert "var(--ink-3)" in _rule(css, ".pv")
    for sel in (".pv", ".pv.stale", ".pv.stale::before"):
        body = _rule(css, sel)
        assert "--weak" not in body and "line-through" not in body, sel
    assert "var(--vermilion)" in _rule(css, ".pv.stale::before")
