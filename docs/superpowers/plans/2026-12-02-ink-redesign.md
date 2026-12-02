# 「行旅手记」水墨留白重设计 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 网页端与图文手册统一改为「水墨留白」风格：手册 HTML 从 Python f-string 搬进 Jinja2 子模板，两端共用设计令牌，字体按需子集内嵌，Leaflet 本地内联，底图换高德。

**Architecture:** 新增 `utils/design/`（共享 `ink.css`、字体、Leaflet、字体内嵌模块）；手册拆成「取数（`__init__.py`，有网络）→ 视图数据（`view.py`，纯函数）→ 渲染（`renderer.py` + `templates/partials/`）」三层；网页端以 `/design` 静态路由引用共享资源，后端只新增可选字段 `city`。

**Tech Stack:** Python 3.13、FastAPI、Jinja2（autoescape 开）、fontTools + brotli、Leaflet 1.9.4、pytest。

**Spec:** `docs/superpowers/specs/2026-12-02-ink-redesign-design.md`（样稿在同目录 `2026-12-02-ink-redesign-mockups/`，`b-dense-sections.html` 右侧“淡彩”手机与 `webapp-b.html` 是视觉准绳）

## Global Constraints

- 运行与测试一律用项目虚拟环境：`$PY = C:/Users/Notta/Documents/Workspace/projects/travel-itinerary-generator/.venv/Scripts/python.exe`；工作目录 = 本 worktree 的 `projects/travel-itinerary-generator`（分支 `redesign/ink-style`）。基线：`$PY -m pytest -q -p no:cacheprovider` → 205 passed。
- 只 `git add` 本任务列出的文件，禁止 `git add -A` / `git add .`。提交信息中文，结尾 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`。
- 不引入 Node / 构建步骤；新增运行依赖仅 `fonttools`、`brotli`。
- 不改流水线逻辑、LLM 提示词、导出格式；网页端 API 请求/返回结构只增不改。
- `generate_brochure` / `generate` 现有参数顺序与默认值不变；唯一允许的新增是末尾关键字参数 `budget_estimated=False`（Task 4）。
- 安全：所有外部 / LLM 文本经 Jinja2 autoescape 输出；`|safe` 只用于 `ink_css`、`leaflet_css`、`leaflet_js`、`map_json`/`hotels_json`（经 `_js_json`）、字体 CSS。视图层不得预先 `html.escape`（否则双重转义）。
- 颜色令牌（精确值）：`--paper #FBFAF7`、`--ink #1C1C1C`、`--ink-2 #555`、`--ink-3 #777`、`--weak #999`、`--weak-2 #B0ABA2`、`--line #E3E0D9`、`--line-2 #EEEBE5`、`--vermilion #C23B22`、`--hill-1 #E6E3DC`、`--hill-2 #DAD6CD`、`--hill-3 #CEC9BF`。
- 字体栈：`--serif: "InkSerif","Noto Serif SC","Source Han Serif SC","Songti SC","STSong","SimSun",serif`；`--sans: "Inter","PingFang SC","Microsoft YaHei",system-ui,sans-serif`。
- 照片淡彩：`filter:saturate(.55) contrast(.95)`，直角。手机正文 ≥ 14px。动效只用淡入 / 墨线推进，并有 `@media (prefers-reduced-motion: reduce)` 关闭。
- 主题 localStorage 键保持 `tg-theme`，深色类 `html.dark`（两端相同）。
- 手册 `<head>` 里只允许**一个** `<style>` 块（`test_provenance` 用第一个 `</style>` 切分正文）；手册 JS 中不得出现字面量 `class="pv`。
- 手册必须保留的字面量（测试依赖）：`window.print()`、`@media print`、`page-break-inside:avoid`（无空格）、`id="data-note"`、导出链接 `href="{{ export_base|urlencode }}.ics|.gpx|.kml"`。
- 高德瓦片：`https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}`，`subdomains:'1234'`，`maxZoom:18`；页脚保留「地理数据 © 高德地图」。
- 品牌「行旅手记」替换所有 “TripGenius”。

## Review Focus

1. **超长 / 多城市名竖排封面**（如 `杭州+苏州+乌镇`、8 字以上城市名）：375px 宽不溢出、不截断。→ Task 3 测 `cities` 拆分，Task 5 测长名触发 `cover-long` 类。
2. **照片地址被拦或加载失败**（`javascript:`、`data:text/html`、404）：不出现空框、不输出危险地址，显示无图文字卡。→ Task 3 测 `clean_url`，Task 5 测 HTML 中无 `javascript:`、无空 `src`。
3. **全缺数据**（`weather=None`、无酒店、无票价、无照片、无 flyai）：不崩溃、无空格子；花费区给一句说明或不出现。→ Task 5「全缺」渲染测试。
4. **生僻字 / 扩展区汉字**（如 `䒩`、`𠀀`）不在预子集里：子集化不报错，CSS 照常生成，该字回落系统字体。→ Task 2 测试。
5. **飞猪与高德酒店名写法不同**（`西湖国宾馆(杨公堤店)` vs `西湖国宾馆`）：按规范化名称包含关系并入；对不上的进「更多可订」，不可点选、不上地图。→ Task 4 测试。

---

### Task 1: 共享设计令牌与 Leaflet 资源

**Files:**
- Create: `utils/design/__init__.py`（空）
- Create: `utils/design/assets.py`
- Create: `utils/design/static/ink.css`
- Create: `utils/design/static/vendor/leaflet/leaflet.js`、`leaflet.css`、`LICENSE`（**由主会话预先放好**，见 Step 0）
- Test: `tests/test_ink_design.py`

**Interfaces:**
- Produces:
  - `utils.design.assets.DESIGN_STATIC: pathlib.Path`（= `utils/design/static`）
  - `utils.design.assets.read_text(rel: str) -> str`（`functools.lru_cache`；路径必须落在 `DESIGN_STATIC` 内，否则 `ValueError`；`.js` 内容含 `</script` 时 `ValueError`）
  - 常量 `INK_CSS = "ink.css"`、`LEAFLET_JS = "vendor/leaflet/leaflet.js"`、`LEAFLET_CSS = "vendor/leaflet/leaflet.css"`
  - `ink.css` 公共类：`.sans`、`.seal`（朱红方印）、`.sh`/`.sh .n`/`.sh .t`/`.sh .rule`（分节标题）、`.nophoto`（无图文字卡：细线框 + `--hill-1` 大字水印，子元素 `<span>` 为水印字）、`.ph`（淡彩照片）、`.pv`/`.pv.stale`（溯源小字，stale 用 `--weak-2` 并加删除感灰显）、`.tag`/`.tag.warn`（无衬线小标签；warn 为朱红细框）、`html.dark` 变量覆盖（“夜墨”：墨底 `#141413` 一类、暖白字、朱红提亮，具体值实现者定，正文对比度 ≥ 4.5:1）、`prefers-reduced-motion`。**不含 `@font-face`**（字体由各端自己声明）。

- [ ] **Step 0: 确认 Leaflet 文件已就位**（主会话在派发前已从 npm 官方包 `leaflet-1.9.4.tgz` 解出 `dist/leaflet.js`、`dist/leaflet.css`、`LICENSE`）。缺失则停下回报，不要自行下载。

- [ ] **Step 1: 写失败测试** `tests/test_ink_design.py`

```python
from utils.design import assets

def test_ink_css_tokens():
    css = assets.read_text(assets.INK_CSS)
    for tok in ["--paper:#FBFAF7", "--ink:#1C1C1C", "--vermilion:#C23B22", "--line:#E3E0D9",
                "--hill-1:#E6E3DC", "saturate(.55) contrast(.95)", "html.dark", "prefers-reduced-motion",
                ".nophoto", ".pv.stale", ".seal"]:
        assert tok in css.replace(" ", ""), tok
    assert "@font-face" not in css

def test_leaflet_vendored_and_script_safe():
    js = assets.read_text(assets.LEAFLET_JS)
    assert "1.9.4" in js and "</script" not in js
    assert ".leaflet-container" in assets.read_text(assets.LEAFLET_CSS)

def test_read_text_rejects_escape():
    import pytest
    with pytest.raises(ValueError):
        assets.read_text("../assets.py")
```

（`replace(" ", "")` 让 `--paper: #FBFAF7` 写法也通过。）

- [ ] **Step 2: 运行确认失败** — `$PY -m pytest tests/test_ink_design.py -q` → FAIL（`ModuleNotFoundError: utils.design`）
- [ ] **Step 3: 实现 `assets.py` 与 `ink.css`**（令牌值见 Global Constraints；`.sh` 版式照样稿：朱红 11px 序号 + 19px 宽字距 `.3em` 标题 + 右侧 1px 细线）
- [ ] **Step 4: 运行确认通过** — 同上 → 3 passed；全量 `$PY -m pytest -q -p no:cacheprovider` → 208 passed
- [ ] **Step 5: 提交** — `git add utils/design tests/test_ink_design.py && git commit -m "feat(design): 共享水墨令牌 ink.css 与本地 Leaflet 1.9.4"`

---

### Task 2: 思源宋体预子集与按需内嵌

**Files:**
- Modify: `requirements.txt`（加 `fonttools>=<已装版本>`、`brotli>=<已装版本>`，注释“手册字体子集化与 woff2”）
- Create: `scripts/build_ink_fonts.py`
- Create: `utils/design/static/fonts/InkSerif-Regular.woff2`、`InkSerif-Black.woff2`、`OFL.txt`（脚本产物，提交）
- Create: `utils/design/fontembed.py`
- Test: `tests/test_ink_fonts.py`

**Interfaces:**
- Consumes: `utils.design.assets.DESIGN_STATIC`
- Produces:
  - `utils.design.fontembed.FONT_REGULAR`、`FONT_BLACK: pathlib.Path`
  - `utils.design.fontembed.font_face_css(regular_text: str, heavy_text: str) -> str`：返回 0–2 条 `@font-face{font-family:"InkSerif";font-weight:400|900;font-display:swap;src:url(data:font/woff2;base64,…) format("woff2")}`；某字重文本为空则不输出该条；任何异常（fontTools 缺失、文件缺失、子集失败）→ `logging.getLogger("travel_pipeline").warning(...)` 并返回 `""`。
  - 内部 `subset_woff2(font_path: Path, text: str) -> bytes`

- [ ] **Step 1: 安装依赖** — `$PY -m pip install fonttools brotli`；把实际安装版本作为下限写进 `requirements.txt`。
- [ ] **Step 2: 写 `scripts/build_ink_fonts.py`**（可重复执行）
  - 参数 `--src`，默认 `C:/Windows/Fonts/NotoSerifSC-VF.ttf`（本机已有，SIL OFL）。
  - 字表 = GB2312 一级字（行 0xB0–0xD7、列 0xA1–0xFE，逐个 `bytes([r,c]).decode("gb2312")`，失败跳过）+ ASCII 0x20–0x7E + `，。、；：？！“”‘’（）《》〈〉【】—…·￥％～〇` + `壹贰叁肆伍陆柒捌玖拾宿` + `utils/brochure/templates/**/*`、`webapp/templates/index.html`、`utils/brochure/view.py`（若存在）中出现的所有 CJK 字。
  - 用 `fontTools.varLib.instancer.instantiateVariableFont` 取 `wght=400` 与 `wght=900`（超出 `fvar` 轴上限则取上限并打印警告）。
  - 子集选项：`flavor="woff2"`、`hinting=False`、`desubroutinize=True`、`layout_features` 默认集再加 `vert`、`vrt2`（封面竖排标点）、`name_IDs=[0,1,2,3,4,5,6,13,14]`。
  - 输出到 `utils/design/static/fonts/`；`OFL.txt` 写入源字体 name 表 ID 0（版权）、13（许可描述）、14（许可 URL）的文本，并注明“子集化自 Noto Serif SC，保留 OFL”。
  - 结束打印两个文件的字节数。
- [ ] **Step 3: 运行脚本** — `$PY scripts/build_ink_fonts.py` → 两个 woff2 生成，打印大小（记入回报）。
- [ ] **Step 4: 写失败测试** `tests/test_ink_fonts.py`

```python
import base64, re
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
    assert fe.font_face_css(SAMPLE, "杭州") == ""
    assert "字体" in caplog.text

def test_sample_size_budget():
    regular, black = _payloads(fe.font_face_css(SAMPLE * 3, "杭州¥2,860"))
    assert len(regular) < 150_000 and len(black) < 150_000
```

- [ ] **Step 5: 运行确认失败** — `$PY -m pytest tests/test_ink_fonts.py -q` → FAIL（无 `fontembed`）
- [ ] **Step 6: 实现 `fontembed.py`**（`fontTools.subset.Subsetter` + `Options(flavor="woff2")`，输入为预子集 woff2；结果不缓存，预子集字节可 `lru_cache`）
- [ ] **Step 7: 运行确认通过** — 5 passed；全量 → 213 passed
- [ ] **Step 8: 提交** — `git add requirements.txt scripts/build_ink_fonts.py utils/design/static/fonts utils/design/fontembed.py tests/test_ink_fonts.py && git commit -m "feat(design): 思源宋体预子集与手册按需内嵌"`

---

### Task 3: 手册视图数据层（封面 / 每日 / 地图 / 天气 / 交通 / 门票 / 叮嘱）

**Files:**
- Create: `utils/brochure/view.py`
- Test: `tests/test_brochure_view.py`

本任务只新增纯函数（无网络、无 HTML），不接入 `generate_brochure`（Task 5 接入）。逻辑从 `utils/brochure/__init__.py` 现有代码搬来，行为保持：日期区间（`__init__.py:227-240`）、行程按时段排序（`_tk`，`:404-409`）、交通腿解析（`:642-737`）、门票（`:805-835`）、天气缺失说明（`:539-545`）。

**Interfaces:**
- Consumes: `utils.provenance`（`is_stamped`、`source_label`、`fmt_fetched`、`is_stale`）
- Produces（字段名为后续任务的契约）：
  - `cn_num(n: int) -> str`：1→`一` … 10→`十`、11→`十一`、20→`二十`、21→`二十一`；n≤0 或 >99 返回 `str(n)`。
  - `clean_url(url) -> str`：去空白；scheme 为 `javascript`/`vbscript` → `""`；`data:` 仅当匹配 `^data:image/(png|jpeg|webp|gif);base64,` 时原样返回，否则 `""`；其余原样返回（**不转义**）。
  - `pv_view(meta, lead: str = "", tag: str = "p") -> dict | None`：`{"text": str, "stale": bool, "tag": tag}`；`text` 规则与旧 `_pv_html` 完全一致（`{lead}：{来源} · 更新于 {ts}`，过期追加 ` · 可能已变化，出行前请核实`）；非 stamp → `None`；**不转义**。
  - `build_cover(city, *, date_range, people_count, budget, budget_estimated, start_city, transport, preference, accommodation) -> dict`：`{"city", "cities": [str], "long": bool, "trip_label", "date_range", "meta": [{"k","v"}]}`；`cities` 按 `+ , ，` 拆分去空；`long` = `sum(len(c) for c in cities) > 4`；`meta` 依次为 日期 / 同行（`{n} 人`）/ 预算（仅 `budget` 非空且非 `budget_estimated`）/ 出发 / 交通 / 偏好 / 住宿，值为空的项省略。`trip_label` 由 Task 5 填入前先在此按 `{cn_num(天数)}日深度游` 生成——此函数参数加 `num_days: int`。
  - `build_days(itinerary, photo_cache, weather) -> tuple[list[Day], list[MapItem]]`
    - `Day = {"num": int, "cn": str, "title": str, "date_label": str, "summary": str, "items": [Item]}`；`date_label` 来自第 i 天天气预报日期（`"12月1日"`），无则 `""`。
    - `Item = {"kind": "sight"|"food", "name", "time", "photo": clean_url(首图) , "watermark": name 去括号后首字, "tags": [str], "warn": [str], "transit": str, "address": str[:45], "note": str, "pv": [PV]}`；`tags` 顺序：`★{rating}`、`{cost}`、`{cuisine}`（仅 food）；`warn`：无坐标 → `"位置待核实"`，`verified is False` → `"未在地图中检索到，请核实"`；`pv`：`pv_view(cost_meta, "价格")`、有 `opening_hours` 时 `pv_view(opening_hours_meta, f"营业时间 {opening_hours}")`，去掉 None。
    - `MapItem = {"name", "loc": [lng, lat] | None, "type": "sight"|"food"|"hotel", "day": int, "seq": int, "unresolved": bool}`；`seq` 为当天排序后 1 起序号（hotel 由 Task 4 追加，带 `"hIdx": int`、`seq: 0`）。
  - `build_weather(weather) -> dict | None`：`weather` 为假 → `None`；`success` → `{"title": f"{city} 天气", "days": [{"date": "MM-DD", "weather", "temp"}] (≤7), "suggestions": [str] (≤3), "pv": [pv_view(meta,"天气","div")], "missing_note": ""}`；否则 `{"title": "天气", "days": [], "suggestions": [], "pv": [], "missing_note": weather.get("note") or "天气数据暂缺"}`。
  - `build_transport(flyai_prices, *, start_city, city, accommodation, transport) -> dict`：`{"legs": [Leg], "pv": [PV], "lines": [str]}`；`Leg = {"day", "dep_time", "dep", "arr_time", "arr", "method", "price": float | None, "book_url": clean_url}`；`method` 去掉 emoji（如 `高铁 (约1小时)`）；无腿时 `lines` = 起点 / 住宿 / 交通文字（同旧 `tg_parts`，无 emoji），全空则 `["各景点间交通便利，地铁 / 步行可达"]`。
  - `build_tickets(itinerary, flyai_prices) -> list[Ticket]`：`Ticket = {"name", "price_min": number, "price": "¥75", "open_hours", "note", "book_url", "pv": [PV]}`；`pv` 依次 `pv_view(opening_hours_meta,"开放时间","div")`（有开放时间时）、`pv_view(price_meta,"门票","div")`。
  - `build_tips(tips) -> list[dict]`：`{"label", "text"}`；general≤5 → `提示`，preference_tips≤3 → `偏好`，daily_tips≤3 → `每日`，emergency → `应急`。

- [ ] **Step 1: 写失败测试** `tests/test_brochure_view.py`（夹具复用 `tests/test_provenance.py` 的 `_sample_inputs()`：`from tests.test_provenance import _sample_inputs`）

```python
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
```

- [ ] **Step 2: 运行确认失败** — `$PY -m pytest tests/test_brochure_view.py -q` → FAIL
- [ ] **Step 3: 实现 `view.py` 上述函数**
- [ ] **Step 4: 运行确认通过** — 7 passed；全量 → 220 passed
- [ ] **Step 5: 提交** — `git add utils/brochure/view.py tests/test_brochure_view.py && git commit -m "feat(brochure): 视图数据层（封面/每日/地图/天气/交通/门票/叮嘱）"`

---

### Task 4: 住处合并、花费汇总与“预算是否用户填写”

**Files:**
- Modify: `utils/brochure/view.py`（新增函数）
- Modify: `webapp/task_manager.py:126-136`（自动估算分支设 `prefs["budget_estimated"] = True`）
- Modify: `pipeline/steps/deliver.py:53-66`（多传 `budget_estimated=prefs.get("budget_estimated", False)`）
- Modify: `utils/brochure/__init__.py`：`generate` 与 `generate_brochure` 签名末尾加 `budget_estimated=False`，`generate` 原样透传（Task 5 前暂不使用）
- Test: `tests/test_brochure_view.py`（追加）

**Interfaces:**
- Consumes: Task 3 的 `clean_url`、`pv_view`、`cn_num`、`Ticket`、`Leg`、`Item`
- Produces:
  - `build_hotels(hotel_cache: dict[int, list[dict]], flyai_prices, *, city, accommodation) -> tuple[dict, list[MapItem]]`
    - 返回 `{"days": [HotelDay], "more": [MoreGroup]}` 与酒店 MapItem（`type "hotel"`、`hIdx`、`seq 0`）。
    - `HotelDay = {"day": int, "cn": str, "options": [Opt]}`，每天最多 3 个，按 `hotel_cache` 键升序；`Opt = {"idx", "name", "photo", "rating": str ("" 表示无), "distance": "100m"|"", "tel", "price": str, "pv": [PV], "book_url", "selected": idx == 0, "has_loc": bool}`。
    - 高德价格：`cost` 有效时 `price = f"¥{cost}"`，`pv = [pv_view(cost_meta or provenance.stamp(cost, SOURCE_AMAP, ttl_hours=TTL_PRICE_HOURS), "价格", "div")]`；无效 → `"暂无报价"`、`pv=[]`。
    - 飞猪合并：遍历 `hotel_groups`（无则由 `flyai["hotel"]` 构造，同旧代码 `__init__.py:766-773`），对每个飞猪酒店，若其 `_normalize_name` 与某高德选项的规范名相等或互为包含（较短者 ≥ 2 字），则把 `price=f"¥{price:.0f}/晚"`、`pv=[pv_view(group price_meta, "酒店价格", "div")]`、`photo`（高德无图时）、`book_url=jump_url` 并入该选项；否则进入该组 `MoreGroup = {"city", "pv": [pv_view(price_meta,"酒店价格","div")], "items": [{"name","photo","price","star","book_url"}]}`（组内无条目则不产出该组）。
    - `book_url` 默认 `https://hotel.fliggy.com/hotel_detail2.htm?keywords={quote(name)}`。
  - `parse_user_budget_total(budget: str, days: int, people: int) -> int | None`：沿用 `__init__.py:549-578` 的解析，返回 `daily * days * people`；解析不出 → `None`。
  - `build_budget(*, hotels, legs, tickets, days, people_count, budget, budget_estimated) -> dict | None`
    - 份数 `rooms = max(1, ceil(people/2))`。各项：住宿 = Σ 每天 selected 选项价格首个数字 × rooms（real）；交通 = Σ `leg["price"]` × 人数（real）；门票 = Σ `price_min` × 人数（real）；餐饮 = Σ 每个 food Item 的 `tags` 中第一个不以 `★` 开头且含数字的标签的首个数字 × 人数（estimate=True；跳过评分标签）——为此函数再收 `days` 参数（Task 3 的 `Day` 列表）。金额为 0 的项省略。
    - 返回 `{"total": int, "total_str": "¥2,860", "user_budget_str": "¥3,000"|"", "parts": [{"key","amount","amount_str","estimate","pct"}], "has_estimate": bool, "basis": str}`；`basis = f"按首选住处、{people} 人计"`，`has_estimate` 时追加 ` · 含 AI 估算，请核实`；`user_budget_str` 仅当非 `budget_estimated` 且解析成功。
    - 全部为 0 → `None`（模板不渲染花费区）。
  - `generate(..., budget_estimated=False)`、`generate_brochure(..., budget_estimated=False)`

- [ ] **Step 1: 追加失败测试**

```python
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
```

（`parse_user_budget_total("共3000元", days=1, people=3)` 需返回 3000：总额非“每天/人均”时 `daily = 3000 // (3*1)`，`total = daily*1*3 = 3000`。测试中 `build_budget` 的天数取 `len(days)` = 1。）

- [ ] **Step 2: 运行确认失败**
- [ ] **Step 3: 实现**（含 task_manager / deliver / 签名透传三处小改）
- [ ] **Step 4: 运行确认通过** — 新增 3 passed；全量 → 223 passed
- [ ] **Step 5: 提交** — `git add utils/brochure/view.py utils/brochure/__init__.py webapp/task_manager.py pipeline/steps/deliver.py tests/test_brochure_view.py && git commit -m "feat(brochure): 住处合并、花费汇总与预算来源标记"`

---

### Task 5: 手册模板重写与接线

**Files:**
- Rewrite: `utils/brochure/templates/brochure.html`（骨架）
- Create: `utils/brochure/templates/brochure.css`、`brochure.js`
- Create: `utils/brochure/templates/partials/_macros.html`、`cover.html`、`notice.html`、`days.html`、`map.html`、`hotels.html`、`tickets.html`、`budget.html`、`weather.html`、`transport.html`、`food.html`、`tips.html`、`footer.html`
- Rewrite: `utils/brochure/renderer.py`
- Modify: `utils/brochure/__init__.py`：`generate_brochure` = 取数（保留现有照片批量、酒店检索、酒店主图兜底 `get_photos`）→ `view.build_view(...)` → `render_brochure(view)`；删除旧 f-string 拼接、`_POI_GRADIENTS`、`_color_for`、`_pv_html`、`_safe_url`
- Modify: `utils/brochure/view.py`：新增 `build_view(...)`
- Modify tests（只改标记，行为断言保留）：`tests/test_brochure_unresolved.py:43,58`、`tests/test_provenance.py:396`、`tests/test_exporters.py:209-220`
- Test: `tests/test_brochure_render.py`

**Interfaces:**
- Consumes: Task 1 `assets.read_text`/常量；Task 2 `font_face_css`；Task 3/4 全部 `build_*`
- Produces:
  - `view.build_view(itinerary, city, *, photo_cache, hotel_cache, food_highlights, transport, accommodation, budget, budget_estimated, preference, tips, weather, start_city, people_count, flyai_prices, research_source, validation_removed: int, export_base, generated_ts) -> dict`，键：`cover, days, map_items, map_days: [int], hotels, tickets, budget, weather, transport, food_highlights: [str] (≤6), tips, research_source, validation_removed, export_base, generated_ts, heavy_text`；`map_items` = 每日项 + 酒店项；`heavy_text` = 封面城市字 + `budget.total_str` + `"0123456789¥,"`。
  - `renderer.render_brochure(view: dict) -> str`：先与 `_VIEW_DEFAULTS`（所有键的空值，`cover` 默认 `{"city":"","cities":[],"long":False,"trip_label":"","date_range":"","meta":[]}`）浅合并；注入 `data_notes=_data_notes()`、`map_json=_js_json(map_items)`、`ink_css`、`leaflet_css`、`leaflet_js`；渲染后把模板中的字面占位 `/*__INK_FONTS__*/` 替换为 `font_face_css(_visible_text(html), heavy_text)`。`_js_json` 移到 `renderer.py`（`__init__.py` 改为从此导入）。
  - `_visible_text(html: str) -> str`：去掉 `<script>…</script>`、`<style>…</style>`、标签，`html.unescape`。
  - JS 全局函数（模板内 `onclick` 依赖）：`toggleT()`、`switchMapDay(day)`（day 为数字或 `'all'`）、`selectHotel(day, idx)`、`inkNoPhoto(img)`。

模板要点（版式照样稿 B；子模板拆分与 class 命名实现者定，以下为必须项）：
- `brochure.html`：`<html lang="zh-CN">`；`<title>{{ cover.city }} · 行旅手记</title>`；唯一 `<style>`：`/*__INK_FONTS__*/{{ ink_css|safe }}{{ leaflet_css|safe }}{% include "brochure.css" %}`；顶栏：「行旅手记」朱红印、`浅色 · 深色` 切换（`onclick="toggleT()"`）、`打印`（`onclick="window.print()"`）、导出三链接（仅 `export_base` 非空时）。区块顺序：封面 → 提示（`research_source=='default_pois'` 时「景点数据来源：内置推荐库（未连接小红书）」；`validation_removed` 时「已移除 {{ n }} 项未经验证的地点」）→ 每日 → 地图 → 住处 → 门票 → 花费 → 天气 → 交通 → 必吃 → 叮嘱 → 页脚。分节序号按实际出现的区块顺序取 `壹贰叁…`（`loop` 计数在 Jinja 中用 `namespace`）。
- `_macros.html`：`pv(p)` 输出 `<{{p.tag}} class="pv{{ ' stale' if p.stale }}">{{ p.text }}</{{p.tag}}>`（开标签与文本之间不得有空白，保证 `class="pv">价格：…</p>` 正则命中）；`photo(url, watermark, name)`：有 `url` → `<img class="ph" src="{{ url }}" alt="" loading="lazy" data-w="{{ watermark }}" onerror="inkNoPhoto(this)">`，无 → `<div class="nophoto"><span>{{ watermark }}</span></div>`；`warn(text)` → `<span class="tag warn">{{ text }}</span>`。
- 封面：竖排 `cities`（`cover.long` 时加类 `cover-long` 缩字号，多城以「·」分隔）、竖排 `trip_label`、朱红印、底部远山（`--hill-*` 径向渐变）、左下 `meta`。
- 每日：标题「第 {{ cn }} 日」+ `title` + `date_label`；单栏；项之间若下一项有 `transit`，在其上方显示细字交通提示；项内 名称（宋体宽字距）+ 右侧 `time` + 照片 / 文字卡 + `tags`（无衬线小字）+ `warn` + `pv` + 地址 + 备注。
- 地图：`<div id="map">`；下方文字标签 `第一日 / 第二日 / … / 全部`（`<button class="mt" data-day=…>`），当前项朱红下划线；默认选中第 1 日（无日则全部）。
- 住处：每天一组「第 一 日 · 住处」，细线列表，左方形淡彩小图（无图用小号文字卡），右侧朱红圆点；`onclick="selectHotel({{ day }},{{ idx }})"`，`data-day`/`data-idx`；`more` 组标题「更多可订」，无点选、无圆点。
- 花费：`total_str` 大号 + 有 `user_budget_str` 时 `<small>/ 预算 {{ … }}</small>`；分段比例条颜色依次 `--ink`、`#7A766F`、`--vermilion`、`--hill-3`；两列明细；`basis` 小字。
- 天气：按日横排竖细线分隔；`missing_note` 时只显示该句。
- 叮嘱：左朱红两字 `label` + 右 `text`。
- 页脚：`<footer id="data-note">` 标题「数据说明」+ `data_notes` 列表 + 「行旅手记 · 地理数据 © 高德地图 · 生成于 {{ generated_ts }}」。
- `brochure.css`：`@media print`（隐藏顶栏 / 地图标签 / 按钮，纸底纯白，`.day{page-break-inside:avoid}`）；375px 下封面城市字号保证 `cover-long` 不溢出。
- `brochure.js`：`var MAP_ITEMS={{ map_json|safe }};`；`{{ leaflet_js|safe }}` 置于 `brochure.js` 之前的 `<script>`；高德瓦片（Global Constraints）；瓦片层浅色 `filter:saturate(.25) sepia(.12) brightness(1.03)`、深色 `invert(1) hue-rotate(180deg) saturate(.3) brightness(.8)`；景点 / 美食为黑圆白字中文序号（`seq` → 一二三，`divIcon`），住处为朱红方块「宿」，只画每天 selected 的那家；路线为墨色虚线（`weight:1.5,dashArray:'4 6'`），按天连线（全部视图每天一条）；`inkNoPhoto(img)` 用 `document.createElement` + `textContent = img.dataset.w` 替换为文字卡（不得拼接 HTML 字符串）；主题切换后重绘标记颜色。

- [ ] **Step 1: 写失败测试** `tests/test_brochure_render.py`

```python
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
```

- [ ] **Step 2: 运行确认失败** — `$PY -m pytest tests/test_brochure_render.py -q` → FAIL
- [ ] **Step 3: 改旧测试标记**
  - `test_brochure_unresolved.py:43,58`：`'<span class="t tr">📍 位置待核实</span>'` → `'<span class="tag warn">位置待核实</span>'`
  - `test_provenance.py:396`：`'<span class="t tr">⚠️ 未在地图中检索到，请核实</span>'` → `'<span class="tag warn">未在地图中检索到，请核实</span>'`
  - `test_exporters.py:209-220`：改为 `render_brochure({"cover": {"city": "上海", "cities": ["上海"], "long": False, "trip_label": "二日深度游", "date_range": "", "meta": []}, "export_base": "上海_brochure_x"})`，其余 5 条断言不变。
- [ ] **Step 4: 实现模板、`renderer.py`、`build_view` 与 `generate_brochure` 接线**
- [ ] **Step 5: 运行确认通过** — `$PY -m pytest tests/test_brochure_render.py tests/test_provenance.py tests/test_audit_fixes.py tests/test_brochure_unresolved.py tests/test_exporters.py tests/test_schema_validation.py tests/test_pipeline_robustness.py tests/test_e2e.py -q` → 全过；全量 → 229 passed
- [ ] **Step 6: 体积检查** — 用 `_sample()` 渲染写到 `outputs/ink-check.html`，打印文件大小；> 900KB 时在回报中写明各部分（字体 / Leaflet / 其余）字节数。
- [ ] **Step 7: 提交** — `git add utils/brochure tests/test_brochure_render.py tests/test_brochure_unresolved.py tests/test_provenance.py tests/test_exporters.py && git commit -m "feat(brochure): 水墨留白模板重写，HTML 迁入 Jinja2 子模板"`

---

### Task 6: 网页端后端（共享资源路由、城市字段、提示页）

**Files:**
- Modify: `webapp/config.py`（加 `DESIGN_STATIC_DIR = <project>/utils/design/static`）
- Modify: `webapp/main.py`（`app.mount("/design", StaticFiles(directory=DESIGN_STATIC_DIR), name="design")`；`/status` 加 `city`；SSE 进度事件抽出 `_progress_event`；`/result` 内联 HTML 改用 `_ink_message_page`）
- Modify: `webapp/task_manager.py`（新增 `record_city`，在 `_parse_goal` 后调用）
- Test: `tests/test_ink_webapp.py`

**Interfaces:**
- Produces:
  - `webapp.task_manager.record_city(task_id: str, city: str) -> None`：向任务 progress 追加 `{"step": "init", "message": f"目的地：{city}", "pct": <上一条 pct 或 0>, "city": city}`；city 为空不写。
  - `webapp.main._progress_event(idx: int, p: dict) -> str`：返回 `f"id: {idx}\ndata: {json}\n\n"`，`json` 含 `message`、`step`、`pct`、`done: False`，`p` 有 `city` 时再含 `city`。
  - `/status/{id}` 响应：progress 中最后一个非空 `city` 存在时加 `"city": str`。
  - `webapp.main._ink_message_page(title: str, detail: str = "", *, tone: str = "info", status_code: int = 200) -> HTMLResponse`：完整小页面，米白底 `#FBFAF7`、宋体栈、标题 `tone=="error"` 时朱红；`title`/`detail` 经 `html.escape`。四处调用：任务不存在（404）、生成失败（400，error）、任务未完成（400，含状态）、手册生成中（200）。

- [ ] **Step 1: 写失败测试** `tests/test_ink_webapp.py`

```python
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
```

- [ ] **Step 2: 运行确认失败**
- [ ] **Step 3: 实现**（`_stream` 中原 `yield f"id: {idx}\ndata: …"` 改为 `yield _progress_event(idx, p)`）
- [ ] **Step 4: 运行确认通过** — 4 passed；全量 → 233 passed
- [ ] **Step 5: 提交** — `git add webapp/config.py webapp/main.py webapp/task_manager.py tests/test_ink_webapp.py && git commit -m "feat(webapp): /design 共享资源、进度城市字段与水墨提示页"`

---

### Task 7: 网页端前端重写

**Files:**
- Rewrite: `webapp/templates/index.html`
- Test: `tests/test_ink_webapp.py`（追加）

**Interfaces:**
- Consumes: `/design/ink.css`、`/design/fonts/InkSerif-Regular.woff2`、`InkSerif-Black.woff2`（页内 `<style>` 声明 `@font-face`，`font-display:swap`）；Task 6 的 `city` 字段；现有 API 不变。
- 保留的元素 id（JS 与测试依赖）：`goal`、`days`、`people`、`budget`、`startCity`、`hmin`、`hmax`、`optToggles`（内含 5 个 `data-step`：research / enrich / distance / flyai / tips，默认开）、`xhsHint`、`genBtn`、`cancelBtn`、`brochureFrame`（保留 `sandbox="allow-scripts allow-popups allow-forms"`）、`themeTxt`。

页面要点（照 `webapp-b.html`）：
- 顶栏：朱红印「行<br>旅」+「行旅手记」；右侧 `浅色 · 深色`（`toggleT()`，`tg-theme`）。
- 输入视图：远山背景；`<h1>想去哪里？</h1>`；说明「说一句心里的想法，剩下的交给我：去哪、怎么走、住哪、吃什么、花多少。」；`goal` 为下边框墨线输入（`<textarea rows="1">` 自动增高，朱红 `caret-color`）+ 黑底 `genBtn`「落笔生成」；示例「浙江周末自驾 · 成都美食三日 · 北京亲子游 · 大理洱海环线」点击填入；`<details>` 摘要「＋ 细节（可不填，AI 会从你的话里读出来）」默认收起，内含细线表格式字段（天数 / 人数 / 总预算 / 出发城市 / 酒店价位下限 / 上限）、5 个步骤开关、`xhsHint`（去掉 emoji，用朱红 / 灰色小字区分状态）。
- 生成中视图：城市大字 `#progCity`（先显示 `goal` 前 4 个字，收到 `city` 后替换）；`#liveMsg` 当前动作；墨线时间轴 10 个点（`left = i/9*100%`），标签依次 `解析 调研 定位 美食 测距 交通 排程 报价 成文 成册` 对应 step `init research geocode enrich distance transport_decision plan_itinerary pricing report deliver`；完成黑点、当前朱红点带浅晕、未到空心；墨线宽度随当前点推进（`transition`，reduced-motion 时无过渡）；`#stepLog` 列已完成步骤「<b>标签</b> · 最后一条消息」（用 `textContent` 组装，禁止 `innerHTML` 拼消息）；`cancelBtn` 为细字「取消」。未知 step 只更新 `liveMsg`。
- 完成视图：`brochureFrame` `position:fixed; inset:0` 铺满；右上角细字链接「下载」（`window.open('/download/'+id)`）「新行程」（回输入视图）。
- 失败 / 取消：回到生成中视图下方显示朱红一句错误（`textContent`），并出现「重新填写」链接。
- 三个视图用 `hidden` 切换，同一时间只显示一个。

- [ ] **Step 1: 追加失败测试**

```python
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
```

- [ ] **Step 2: 运行确认失败**
- [ ] **Step 3: 重写 `index.html`**
- [ ] **Step 4: 运行确认通过** — 全量 → 234 passed
- [ ] **Step 5: 手动冒烟**（实现者）：`$PY -m uvicorn webapp.main:app --port 8080` 启动，`curl -s localhost:8080/ | findstr 行旅手记`、`curl -sI localhost:8080/design/fonts/InkSerif-Regular.woff2` 返回 200；停止服务。
- [ ] **Step 6: 提交** — `git add webapp/templates/index.html tests/test_ink_webapp.py && git commit -m "feat(webapp): 水墨留白输入 / 生成中 / 结果页"`

---

### Task 8: 样张、视觉核对与文档

**Files:**
- Create: `scripts/render_ink_samples.py`
- Modify: `README.md`（品牌名、字体与地图说明、`scripts/build_ink_fonts.py` 用法）、`CHANGELOG.md`（新条目）

**Interfaces:**
- Consumes: `view.build_view`、`renderer.render_brochure`（直接构造数据，不走网络）

- [ ] **Step 1: 写 `scripts/render_ink_samples.py`**：离线生成三份手册到 `outputs/ink-samples/`：`single.html`（杭州 2 日，有照片 URL、酒店、飞猪、天气）、`multi.html`（`杭州+苏州+乌镇` 3 日）、`empty.html`（无照片 / 无天气 / 无酒店 / 无价格）；照片用两个必定 404 的地址 + 两个正常外链，验证文字卡替换。
- [ ] **Step 2: 运行** — `$PY scripts/render_ink_samples.py` → 打印三文件路径与大小。
- [ ] **Step 3: 视觉核对**（主会话 Opus 执行，不派给执行者）：浏览器面板 375×812 与桌面宽度各截图三份手册 + 网页端三个视图，深浅色各一次，对照样稿 B / `webapp-b.html`；检查封面不溢出、无空框、地图标记与「宿」、选中酒店联动、打印预览。
- [ ] **Step 4: 更新 README / CHANGELOG**
- [ ] **Step 5: 全量测试** — `$PY -m pytest -q -p no:cacheprovider` → 全过（≥ 234）
- [ ] **Step 6: 提交** — `git add scripts/render_ink_samples.py README.md CHANGELOG.md && git commit -m "docs: 水墨留白样张脚本与说明"`
