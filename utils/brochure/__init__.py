"""
旅游手册生成器 — 图文并茂 + 交互地图
========================================
一本包含: 封面 → 每日行程(图片卡片) → 交互式Leaflet地图 → 必吃推荐 → 交通指南
"""
import os, json, time, urllib.request, urllib.parse, re, datetime, logging, threading, html
from utils.config import AMAP_KEY, BASE_DIR, OUTPUTS_DIR
from utils import provenance

# HTML 转义辅助：所有注入进手册 HTML 的外部/LLM 派生文本必须经此转义，防 XSS
_esc = html.escape

def _safe_url(url):
    """Escape URL for HTML attribute, refusing dangerous protocols (e.g. javascript:)."""
    if not url:
        return ""
    u = str(url).strip()
    scheme = u.split(":", 1)[0].lower() if ":" in u else ""
    if scheme in ("javascript", "vbscript", "data"):
        return "#"
    return html.escape(u, quote=True)


def _pv_html(meta, lead="", tag="p"):
    """溯源小字行：「{lead}：来源 · 更新于 MM-DD HH:mm」。

    - meta 不是 stamp 结构（旧数据/无溯源）→ 返回空串；
    - source=llm → 来源处显示「AI 估算，请核实」；
    - 已超过 TTL → 整行灰显（class="pv stale"）并追加「可能已变化，出行前请核实」；
    - 所有动态文本（lead / 来源 / 时间）一律 HTML 转义。
    """
    if not provenance.is_stamped(meta):
        return ""
    label = _esc(provenance.source_label(meta.get("source")))
    ts = _esc(provenance.fmt_fetched(meta))
    text = f"{label} · 更新于 {ts}" if ts else label
    if lead:
        text = f"{_esc(str(lead))}：{text}"
    stale = provenance.is_stale(meta)
    if stale:
        text += " · 可能已变化，出行前请核实"
    cls = "pv stale" if stale else "pv"
    return f'<{tag} class="{cls}">{text}</{tag}>'


def _js_json(obj):
    """Serialize object to JSON safe for embedding in <script> tag (neutralizes </)."""
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


logger = logging.getLogger("travel_pipeline")
_photo_cache = {}
_last_fetch_time = 0
_fetch_lock = threading.Lock()


def _get_single_city(name, overall_city):
    if not overall_city:
        return "上海"
    overall_city = overall_city.replace("+", ",").replace("_", ",")
    cities = [c.strip() for c in overall_city.replace("，", ",").split(",") if c.strip()]
    if len(cities) <= 1:
        return overall_city
    for c in cities:
        if c in name:
            return c
    return cities[0] if cities else "上海"


def _fetch_photos(name, city="上海", category=""):
    """线程安全获取 POI 照片：调用全局图片库获取"""
    global _last_fetch_time
    with _fetch_lock:
        if name in _photo_cache:
            return _photo_cache[name]

    urls = []
    cleaned = re.sub(r'[\uff08(].*?[\uff09)]', '', name).strip()
    single_city = _get_single_city(cleaned, city)
    if single_city == "顺德":
        single_city = "佛山"

    # 全局线程安全限流
    with _fetch_lock:
        elapsed = time.time() - _last_fetch_time
        if elapsed < 0.2:
            time.sleep(0.2 - elapsed)
        _last_fetch_time = time.time()

    from utils.image_fetcher import get_photos
    try:
        urls = get_photos(cleaned, single_city, category)
    except Exception as e:
        urls = []

    with _fetch_lock:
        _photo_cache[name] = urls
    return urls
def _fetch_photos_batch(poi_items, default_city="上海", max_workers=4):
    """批量并行获取POI照片"""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    results = {}
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {}
        for item in poi_items:
            if isinstance(item, tuple) and len(item) >= 3:
                name, single_city, category = item[:3]
            elif isinstance(item, tuple):
                name, single_city = item[:2]
                category = ""
            else:
                name, single_city = item, default_city
                category = ""
            if not single_city:
                single_city = default_city
            futures[ex.submit(_fetch_photos, name, single_city, category)] = name
        for f in as_completed(futures):
            name = futures[f]
            try:
                results[name] = f.result()
            except Exception:
                results[name] = []
    return results

def _search_hotels(location, city="上海", radius=1500):
    """高德搜索附近酒店(types=100000)，带限流与城市越界过滤"""
    global _last_fetch_time
    with _fetch_lock:
        now = time.time()
        if now - _last_fetch_time < 1.0:
            return []
        _last_fetch_time = now
    try:
        loc = f"{location[0]},{location[1]}" if isinstance(location, (list,tuple)) else location
        url = f"https://restapi.amap.com/v5/place/around?key={AMAP_KEY}&location={loc}&radius={radius}&types=100000&sortrule=weight&page_size=10&show_fields=business,rating,cost,tel"
        req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
        results = []
        for p in data.get("pois", []):
            name = p.get("name", "")
            address = p.get("address", "")
            if city == "珠海" and any(x in name or x in address for x in ["澳门", "特别行政区", "Macau", "MACAU"]):
                continue
            if city == "广州" and any(x in name or x in address for x in ["佛山", "顺德"]):
                continue
            biz = p.get("business", {})
            results.append({
                "name": name,
                "location": p.get("location", ""),
                "address": address,
                "rating": biz.get("rating", ""),
                "cost": biz.get("cost", ""),
                "tel": biz.get("tel", ""),
                "distance": p.get("distance", 0),
            })
        return results[:5]
    except Exception as e:
        print(f"  ⚠️ 酒店查询异常: {e}")
        return []

_POI_GRADIENTS = [
    "linear-gradient(135deg,#667eea,#764ba2)", "linear-gradient(135deg,#f093fb,#f5576c)",
    "linear-gradient(135deg,#4facfe,#00f2fe)", "linear-gradient(135deg,#fa709a,#fee140)",
    "linear-gradient(135deg,#a18cd1,#fbc2eb)", "linear-gradient(135deg,#fccb90,#d57eeb)",
    "linear-gradient(135deg,#e0c3fc,#8ec5fc)", "linear-gradient(135deg,#43e97b,#38f9d7)",
]
_FOOD_GRADIENTS = [
    "linear-gradient(135deg,#ff6b35,#f7c948)", "linear-gradient(135deg,#e17055,#fd9a6e)",
    "linear-gradient(135deg,#ff7675,#fdcb6e)", "linear-gradient(135deg,#e84393,#fd79a8)",
]

def _color_for(name, is_food):
    pool = _FOOD_GRADIENTS if is_food else _POI_GRADIENTS
    return pool[hash(name) % len(pool)]


def _normalize_name(name):
    if not name:
        return ""
    cleaned = re.sub(r'[（(].*?[）)]', '', name)
    return re.sub(r'[^\w\u4e00-\u9fa5]', '', cleaned).lower()


def _deduplicate_itinerary(itinerary):
    if not itinerary:
        return itinerary
    seen_sights = set()
    seen_foods = set()
    deduped_itinerary = []
    for day in itinerary:
        new_day = dict(day)
        new_pois = []
        for p in day.get("pois", []):
            norm = _normalize_name(p.get("name", ""))
            if norm not in seen_sights:
                seen_sights.add(norm)
                new_pois.append(p)
            else:
                logger.warning(f"⚠️ 手册渲染去重跳过重复景点: {p.get('name')}")
        new_foods = []
        for f in day.get("foods", []):
            norm = _normalize_name(f.get("name", ""))
            if norm not in seen_foods:
                seen_foods.add(norm)
                new_foods.append(f)
            else:
                logger.warning(f"⚠️ 手册渲染去重跳过重复美食: {f.get('name')}")
        new_day["pois"] = new_pois
        new_day["foods"] = new_foods
        deduped_itinerary.append(new_day)
    return deduped_itinerary


def _validation_removed(validation):
    """planner 防幻觉校验结果 {removed, issues} → 被移除的未验证地点数（异常输入按 0）。"""
    try:
        return max(0, int((validation or {}).get("removed", 0)))
    except (TypeError, ValueError, AttributeError):
        return 0


def generate_brochure(itinerary, city, food_highlights=None, overall_note="",
                       transport="", accommodation="", budget="", preference="", tips=None, weather=None, start_city="", people_count=2, flyai_prices=None, research_source="", validation=None, export_base="", budget_estimated=False):
    """生成「图文手册+交互地图」单文件HTML，含交通/住宿/预算等"""
    itinerary = _deduplicate_itinerary(itinerary)
    date_range_str = ""
    if weather and weather.get("forecast"):
        forecasts = weather["forecast"]
        try:
            d1 = datetime.datetime.strptime(forecasts[0]["date"], "%Y-%m-%d")
            d2 = datetime.datetime.strptime(forecasts[-1]["date"], "%Y-%m-%d")
            if d1.month == d2.month:
                date_range_str = f"{d1.month}月{d1.day}日—{d2.day}日"
            else:
                date_range_str = f"{d1.month}月{d1.day}日—{d2.month}月{d2.day}日"
        except Exception:
            date_range_str = f"{forecasts[0]['date']}—{forecasts[-1]['date']}"
    if not date_range_str:
        date_range_str = "出行日期"

    num_days = len(itinerary) if itinerary else 2
    day_label_map = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七"}
    trip_label = f"{day_label_map.get(num_days, str(num_days))}日深度游"

    day_html_parts = []
    all_items_flat = []
    hotel_html_parts = []
    all_hotels_data = []

    # 预批量获取所有照片
    all_poi_items = []
    for day in itinerary:
        for poi in day.get("pois", []):
            all_poi_items.append((poi["name"], poi.get("city", ""), "sight"))
        for food in day.get("foods", []):
            all_poi_items.append((food["name"], food.get("city", ""), "food"))
    photo_cache = _fetch_photos_batch(all_poi_items, city) if all_poi_items else {}

    # 预批量搜索酒店
    from concurrent.futures import ThreadPoolExecutor
    from utils.amap_api import AMapClient
    amap = AMapClient()
    hotel_locations = []
    dest_cities = [c.strip() for c in city.replace("，", ",").split(",") if c.strip()]

    for day in itinerary:
        stay_city = day.get("accommodation_city", "").strip()
        if not stay_city:
            if day["day"] in [1, 2] and len(dest_cities) >= 1:
                stay_city = dest_cities[0]
            elif day["day"] in [3, 4] and len(dest_cities) >= 3:
                stay_city = dest_cities[2]
            elif day["day"] < num_days and dest_cities:
                stay_city = dest_cities[0]
            else:
                stay_city = ""
        if not stay_city:
            hotel_locations.append((day["day"], None, ""))
            continue
        city_center = amap.geocode(stay_city)
        day_locs = []
        for s in (day.get("pois", []) + day.get("foods", [])):
            loc = s.get("location")
            if loc and city_center:
                dist = ((loc[0] - city_center[0])**2 + (loc[1] - city_center[1])**2)**0.5 * 111
                if dist < 45:
                    day_locs.append(loc)
        if not day_locs:
            for other_day in itinerary:
                other_stay_city = other_day.get("accommodation_city", "").strip()
                if other_stay_city == stay_city:
                    for s in (other_day.get("pois", []) + other_day.get("foods", [])):
                        loc = s.get("location")
                        if loc and city_center:
                            dist = ((loc[0] - city_center[0])**2 + (loc[1] - city_center[1])**2)**0.5 * 111
                            if dist < 45:
                                day_locs.append(loc)
                    if day_locs:
                        break
        if day_locs:
            clng = sum(l[0] for l in day_locs) / len(day_locs)
            clat = sum(l[1] for l in day_locs) / len(day_locs)
            hotel_locations.append((day["day"], [clng, clat], stay_city))
        else:
            hotel_locations.append((day["day"], city_center, stay_city))

    hotel_cache = {}
    def _search_one(args):
        day_num, loc, s_city = args
        if loc and s_city:
            return day_num, _search_hotels(loc, s_city)
        return day_num, []
    with ThreadPoolExecutor(max_workers=3) as ex:
        for day_num, hotels in ex.map(_search_one, hotel_locations):
            hotel_cache[day_num] = hotels

    for di, day in enumerate(itinerary):
        slots = []
        for poi in day.get("pois", []):
            photos = photo_cache.get(poi["name"], [])
            slots.append({"type":"sight","data":poi,"photos":photos})
        for food in day.get("foods", []):
            photos = photo_cache.get(food["name"], [])
            slots.append({"type":"food","data":food,"photos":photos})

        hotels = hotel_cache.get(day["day"], [])
        if hotels:
            day_num = day["day"]
            hc = ""
            for hi, h in enumerate(hotels[:3]):
                # 检查并设置 _main_pic 字段
                main_pic = h.get("_main_pic") or h.get("main_pic") or ""
                if not main_pic:
                    try:
                        from utils.image_fetcher import get_photos
                        fallback_photos = get_photos(h["name"], day.get("accommodation_city", city), category="")
                        if fallback_photos:
                            main_pic = fallback_photos[0]
                    except Exception:
                        pass
                h["_main_pic"] = main_pic

                cost_val = h.get("cost", "")
                if not cost_val or cost_val == "?" or cost_val == "[]":
                    cost_display = "暂无报价"
                    hotel_pv = ""
                else:
                    cost_display = f"¥{cost_val}"
                    # 酒店价格由本次高德检索取得：来源 amap，更新时间=本次生成时间
                    hotel_pv = _pv_html(
                        h.get("cost_meta") or provenance.stamp(
                            cost_val, provenance.SOURCE_AMAP, ttl_hours=provenance.TTL_PRICE_HOURS),
                        "价格", tag="div")
                cost_class = "hpr"
                rating_val = str(h.get("rating", ""))
                rating_display = rating_val if rating_val and rating_val != "?" else "--"
                dist_val = str(h.get("distance", ""))
                dist_display = f"{dist_val}m" if dist_val else ""
                tel_val = str(h.get("tel", ""))
                tel_html = f'<span class="htel">📞 {_esc(tel_val)}</span>' if tel_val else ""
                selected_class = "selected" if hi == 0 else ""
                
                # 酒店主图
                pic_html = f'<img class="hpic" src="{_safe_url(main_pic)}" alt="" onerror="this.style.display=\'none\'">' if main_pic else ""
                
                is_selected = (hi == 0)
                label_tag = "首选" if is_selected else f"备选{hi}"
                # 飞猪预订链接兜底
                burl = f"https://hotel.fliggy.com/hotel_detail2.htm?keywords={urllib.parse.quote(str(h.get('name', '')))}"
                book_btn = f'<a class="btn-book" href="{_safe_url(burl)}" target="_blank" onclick="event.stopPropagation()" style="margin-left:auto; padding:4px 10px; font-size:11px;">飞猪预订</a>'
                
                hc += (
                    f'<div class="hc {selected_class}" data-day="{day_num}" data-idx="{hi}" onclick="selectHotel({day_num},{hi})">'
                    f'<div class="hc-check">{"✓" if hi == 0 else ""}</div>'
                    f'{pic_html}'
                    f'<div class="hc-info">'
                    f'<div class="hc-row1"><span class="hn"><span class="hdy">{label_tag}</span> {_esc(str(h.get("name", "")))}</span><span class="hsg">⭐{_esc(rating_display)}</span></div>'
                    f'<div class="hc-row2"><span class="{cost_class}">{_esc(cost_display)}</span>'
                    f'{f"<span class=hdi>{_esc(dist_display)}</span>" if dist_display else ""}'
                    f'{tel_html}{book_btn}</div>'
                    f'{hotel_pv}'
                    f'</div>'
                    f'</div>'
                )
                hloc = h.get("location", "")
                if isinstance(hloc, str) and "," in hloc:
                    try:
                        parts = hloc.split(",", 1)
                        hlng, hlat = float(parts[0]), float(parts[1])
                        all_items_flat.append({"name":h["name"],"loc":[hlng,hlat],"type":"hotel","day":day_num,"time":"","hIdx":hi})
                        all_hotels_data.append({"name":h["name"],"loc":[hlng,hlat],"day":day_num,"idx":hi,"rating":rating_display,"cost":cost_display})
                    except (ValueError, TypeError, IndexError):
                        pass
                elif isinstance(hloc, (list, tuple)) and len(hloc) >= 2:
                    try:
                        hlng, hlat = float(hloc[0]), float(hloc[1])
                        all_items_flat.append({"name":h["name"],"loc":[hlng,hlat],"type":"hotel","day":day_num,"time":"","hIdx":hi})
                        all_hotels_data.append({"name":h["name"],"loc":[hlng,hlat],"day":day_num,"idx":hi,"rating":rating_display,"cost":cost_display})
                    except (ValueError, TypeError, IndexError):
                        pass
            hotel_html_parts.append(f'<div class="hs"><div class="ht">Day {day_num} 推荐住宿 <span class="ht-hint">点击选择 · 联动地图</span></div><div class="hw">{hc}</div></div>')

        def _tk(s):
            t = s["data"].get("time_slot","")
            for p in ["09","10","11","12","13","14","15","16","17","18"]:
                if p in t: return int(p)
            return 12
        slots.sort(key=_tk)

        day_html = ""
        for si, s in enumerate(slots):
            d, is_food = s["data"], s["type"]=="food"
            d_loc = d.get("location")
            photos = s["photos"]
            has_photo = bool(photos)
            photo_url = photos[0] if has_photo else ""
            clean_photo_url = _safe_url(photo_url) if photo_url else ""
            if clean_photo_url == "#": clean_photo_url = ""
            grad = _color_for(d["name"], is_food)
            bg = f'style="background-image:url(\'{clean_photo_url}\');background-size:cover;background-position:center;"' if clean_photo_url else f'style="background:{grad};"'
            side = "l" if si%2==0 else "r"
            icon, badge = ("🍴","🍴") if is_food else ("📍","🏛")
            name_short = d["name"][:10]+".." if len(d["name"])>10 else d["name"]
            tags = []
            if d.get("rating"):
                try:
                    r = float(d["rating"])
                except (ValueError, TypeError):
                    r = 0
                tags.append(f'<span class="t {"g" if r>=4 else "m"}">★ {_esc(str(d["rating"]))}</span>')
            if d.get("cost"): tags.append(f'<span class="t b">{_esc(str(d["cost"]))}</span>')
            if is_food and d.get("cuisine"): tags.append(f'<span class="t o">🍳 {_esc(str(d["cuisine"]))}</span>')
            if d.get("time_slot"): tags.append(f'<span class="t ti">🕐 {_esc(str(d["time_slot"]))}</span>')
            transit_text = d.get("transit", "")
            if transit_text:
                if "步行" in transit_text or "走" in transit_text:
                    t_icon = "🚶"
                elif "地铁" in transit_text:
                    t_icon = "🚇"
                elif "公交" in transit_text or "巴士" in transit_text:
                    t_icon = "🚌"
                elif "骑" in transit_text:
                    t_icon = "🚲"
                elif "出发" in transit_text:
                    t_icon = "🏁"
                else:
                    t_icon = "🚗"
                tags.append(f'<span class="t tr">{t_icon} {_esc(str(transit_text))}</span>')
            if not d_loc:
                tags.append('<span class="t tr">📍 位置待核实</span>')
            if d.get("verified") is False:
                tags.append('<span class="t tr">⚠️ 未在地图中检索到，请核实</span>')
            pv_lines = _pv_html(d.get("cost_meta"), "价格")
            if d.get("opening_hours"):
                pv_lines += _pv_html(d.get("opening_hours_meta"), f"营业时间 {d['opening_hours']}")
            overlay = f'<div class="po">{_esc(name_short)}</div>' if not has_photo else ""
            all_items_flat.append({"name":d["name"],"loc":list(d_loc) if d_loc else None,"unresolved": not d_loc,"type":is_food,"day":day["day"],"time":d.get("time_slot","")})
            day_html += f"""
            <div class="cr {side}">
                <div class="cp" {bg}>{overlay}<div class="cb">{badge}</div></div>
                <div class="cc">
                    <h3>{icon} {_esc(d['name'])}</h3>
                    <div class="tw">{' '.join(tags)}</div>
                    {pv_lines}
                    {f'<p class="ad">{_esc(d.get("address",""))[:45]}</p>' if d.get("address") else ''}
                    {f'<p class="nt">{_esc(d.get("note",""))}</p>' if d.get("note") else ''}
                </div>
            </div>"""

        d_label = f'第{day["day"]}天'
        if weather and weather.get("forecast") and di < len(weather["forecast"]):
            try:
                date_str = weather["forecast"][di]["date"]
                dt_obj = datetime.datetime.strptime(date_str, "%Y-%m-%d")
                d_label = f"{dt_obj.month}月{dt_obj.day}日"
            except Exception:
                pass
        _hue = 172 + di * 10
        day_html_parts.append(f"""
        <div class="ds">
            <div class="dh" style="background:linear-gradient(135deg,hsl({_hue},70%,50%),hsl({_hue},70%,30%));">
                <div class="dn">Day {day['day']}</div>
                <div class="dt">{_esc(day.get('label',''))}</div>
                <div class="dd">{d_label}</div>
            </div>
            {f'<div class="dsm">{_esc(day.get("summary","") )}</div>' if day.get("summary") else ''}
            <div class="ccont">{day_html}</div>
        </div>""")

    map_items_json = _js_json(all_items_flat)

    thtml = ""
    if tips:
        general = tips.get("general", [])
        pref_tips = tips.get("preference_tips", [])
        daily = tips.get("daily_tips", [])
        emergency = tips.get("emergency", "")
        items = []
        for g in general[:5]:
            items.append(f'<li>{_esc(str(g))}</li>')
        if pref_tips:
            for p in pref_tips[:3]:
                items.append(f'<li class="pt">🎯 {_esc(str(p))}</li>')
        if daily:
            for d in daily[:3]:
                items.append(f'<li class="tip-day">📅 {_esc(str(d))}</li>')
        if emergency:
            items.append(f'<li class="em">⚠️ {_esc(str(emergency))}</li>')
        if items:
            thtml = f"""
    <div class="sec ts">
        <h2>💡 出行建议与注意事项</h2>
        <ul class="tl">{''.join(items)}</ul>
    </div>"""

    whtml = ""
    if weather and weather.get("success"):
        forecast = weather.get("forecast", [])
        wx_suggestions = weather.get("suggestions", [])
        cards = ""
        for d in forecast[:3]:
            d_date = _esc(str(d.get("date", ""))[5:])
            d_weather = _esc(str(d.get("day_weather", "")))
            d_temp = _esc(str(d.get("temp_range", "")))
            cards += f'<div class="wf"><div class="wd">{d_date}</div><div class="ww">{d_weather}</div><div class="wt">{d_temp}</div></div>'
        wx_sug = ""
        for s in wx_suggestions[:3]:
            wx_sug += f'<div class="ws">{_esc(str(s))}</div>'
        w_city = _esc(str(weather.get("city", "")))
        wx_pv = _pv_html(weather.get("meta"), "天气", tag="div")
        whtml = f"""
    <div class="sec wx">
        <h2>🌤️ {w_city} 天气预报</h2>
        <div class="wf-row">{cards}</div>
        <div class="ws-row">{wx_sug}</div>
        {wx_pv}
    </div>"""
    elif weather:
        # 天气源全部失败：诚实标注缺失，不展示伪造数据（数据诚信铁律）
        whtml = f"""
    <div class="sec wx">
        <h2>🌤️ 天气预报</h2>
        <div class="note-box">⚠️ {_esc(weather.get('note', '天气数据暂缺'))}</div>
    </div>"""

    budget_html = ""
    if budget:
        days_n = len(itinerary) if itinerary else 2
        daily = None
        nums = re.findall(r'\d+', budget.replace(',', ''))
        if nums:
            budget_vals = [int(n) for n in nums if int(n) >= 100]
            if budget_vals:
                val = max(budget_vals)
                is_daily = any(x in budget for x in ['天', '日', 'daily', '每天', '每日'])
                is_per_person = any(x in budget for x in ['人均', '每人', '每人每天', '人均每天', '单人', '/人'])
                specified_people = people_count
                match_people = re.search(r'(\d+|两|三|四|五|六)人', budget)
                if match_people:
                    p_word = match_people.group(1)
                    if p_word == '两': specified_people = 2
                    elif p_word == '三': specified_people = 3
                    elif p_word == '四': specified_people = 4
                    elif p_word.isdigit(): specified_people = int(p_word)
                if is_daily:
                    if is_per_person:
                        daily = val
                    else:
                        daily = val // max(specified_people, 1)
                else:
                    if is_per_person:
                        daily = val // max(days_n, 1)
                    else:
                        daily = val // (max(specified_people, 1) * max(days_n, 1))

        if daily is not None and daily > 0:
            total_budget = daily * days_n * people_count
            tr_lower = str(transport or "").lower()
            if any(k in tr_lower for k in ["飞机", "机票", "flight", "航空"]):
                acc_r, food_r, trans_r, tick_r = 0.25, 0.18, 0.25, 0.17
            elif any(k in tr_lower for k in ["高铁", "动车", "火车", "train"]):
                acc_r, food_r, trans_r, tick_r = 0.25, 0.20, 0.18, 0.22
            else:
                acc_r, food_r, trans_r, tick_r = 0.28, 0.22, 0.12, 0.23

            accommodation_est = int(daily * acc_r)
            food_est = int(daily * food_r)
            transport_est = int(daily * trans_r)
            ticket_est = int(daily * tick_r)
            shopping_est = max(0, daily - accommodation_est - food_est - transport_est - ticket_est)
            budget_html = f"""
    <div class="sec bs">
        <h2>💰 预算概览（{days_n}天 · {people_count}人 · 约¥{daily}/天/人）</h2>
        <div class="bg">
            <div class="bi"><div class="bn">🏨 住宿</div><div class="bv">¥{accommodation_est*days_n*people_count}</div><div class="bp">{(accommodation_est/daily*100):.0f}%</div><div class="bb" style="width:{(accommodation_est/daily*100):.0f}%"></div></div>
            <div class="bi"><div class="bn">🎫 门票</div><div class="bv">¥{ticket_est*days_n*people_count}</div><div class="bp">{(ticket_est/daily*100):.0f}%</div><div class="bb" style="width:{(ticket_est/daily*100):.0f}%"></div></div>
            <div class="bi"><div class="bn">🍽️ 餐饮</div><div class="bv">¥{food_est*days_n*people_count}</div><div class="bp">{(food_est/daily*100):.0f}%</div><div class="bb" style="width:{(food_est/daily*100):.0f}%"></div></div>
            <div class="bi"><div class="bn">🚗 交通</div><div class="bv">¥{transport_est*days_n*people_count}</div><div class="bp">{(transport_est/daily*100):.0f}%</div><div class="bb" style="width:{(transport_est/daily*100):.0f}%"></div></div>
            <div class="bi"><div class="bn">🛍️ 其他</div><div class="bv">¥{shopping_est*days_n*people_count}</div><div class="bp">{(shopping_est/daily*100):.0f}%</div><div class="bb" style="width:{(shopping_est/daily*100):.0f}%"></div></div>
        </div>
        <div class="bt">预算合计 ≈ ¥{total_budget}（{_esc(str(transport or '出行方式'))} · {people_count}人）</div>
    </div>"""
        else:
            budget_html = f"""
    <div class="sec bs">
        <h2>💰 预算概览</h2>
        <div class="note-box">暂无预算明细数据</div>
    </div>"""

    fh_html = ""
    if food_highlights:
        chips = "".join(f'<div class="fc">{_esc(str(h))}</div>' for h in food_highlights[:6])
        fh_html = f'<div class="sec fh"><h2>🏆 必吃推荐</h2><div class="fg">{chips}</div></div>'

    tg_parts = []
    if start_city:
        tg_parts.append(f'📍 起点：{_esc(str(start_city))}')
    if accommodation:
        tg_parts.append(f'🏠 住宿：{_esc(str(accommodation))}')
    if transport:
        tg_parts.append(f'🚗 {_esc(str(transport))}')
    if not tg_parts:
        tg_parts = ['各景点间交通便利，地铁/步行可达']
    tg_html = f"""
    <div class="sec tg">
        <h2>🚇 出行信息</h2>
        <p>{" | ".join(tg_parts)}</p>
    </div>"""

    # ─── 一键预订总览 ───────────────────────────
    _bk = flyai_prices or {}
    _booking_items = []
    
    # 飞猪 API 无返回时跳过——不做假数据（数据诚信铁律）

    has_bk_data = _bk.get("available") or any(k in _bk for k in ("flight", "train", "transport_legs", "hotel_groups", "tickets"))
    # 酒店/门票渲染变量在分支外（函数级）初始化，避免无预订数据时未定义导致渲染崩溃
    ticket_items = []
    tickets_html = ""
    if has_bk_data:
        # 交通行程安排
        _tlegs = _bk.get("transport_legs", [])
        if not _tlegs:
            _leg_type = "flight" if _bk.get("flight", {}).get("items") else ("train" if _bk.get("train", {}).get("items") else "")
            if _leg_type:
                items = _bk[_leg_type]["items"]
                # 简单构造一个 leg
                route_str = f"{start_city}-{city.split(',')[0]}" if start_city else "出发地-目的地"
                _tlegs.append({
                    "label": f"Day 1 {route_str}",
                    "type": _leg_type,
                    "items": [items[0]] if items else []
                })
        transport_rows = []
        transport_pv = []
        for leg in _tlegs:
            if not leg.get("items"): continue
            _leg_bucket = _bk.get(leg.get("type", ""), {}) if isinstance(_bk.get(leg.get("type", ""), {}), dict) else {}
            _leg_pv = _pv_html(leg.get("schedule_meta") or _leg_bucket.get("schedule_meta"),
                               f"{leg.get('label', '交通')} 班次与价格", tag="div")
            if _leg_pv:
                transport_pv.append(_leg_pv)
            _bi = leg["items"][0]
            _pt = _bi["price"]
            _jt = _bi.get("jump_url","")
            
            _segs = _bi.get("segments") or _bi.get("journeys") or []
            _duration_min = ""
            _dep_time = "-"
            _arr_time = "-"
            if _segs:
                _s = _segs[0]
                _duration_min = _s.get("duration_min") or _s.get("duration") or ""
                dt = _s.get("dep_time", "")
                at = _s.get("arr_time", "")
                if dt:
                    _dep_time = dt.split(" ")[1][:5] if " " in dt else dt
                if at:
                    _arr_time = at.split(" ")[1][:5] if " " in at else at
            
            # 提取天数、出发地、目的地
            _label = leg.get("label", "")
            day_str = "-"
            if _label.lower().startswith("day"):
                parts = _label.split(" ", 2)
                if len(parts) >= 3:
                    day_str = parts[0] + " " + parts[1]
                    _route = parts[2]
                else:
                    _route = _label
            else:
                _route = _label
            
            _route = _route.replace("→", "-")
            r_parts = [p.strip() for p in _route.split("-")]
            dep_city = r_parts[0] if len(r_parts) > 0 else "-"
            arr_city = r_parts[1] if len(r_parts) > 1 else "-"
            
            # 决定交通方式文本
            l_type = leg.get("type", "train")
            if l_type == "flight":
                _method = "✈️ 飞机"
            elif l_type == "train":
                _method = "🚄 高铁"
            else:
                _method = "🚌 大巴/自驾"
            
            # 如果是舟山，由于通常没有直达高铁，可能是高铁转大巴，这里做简单规则替换或者保留原意
            if l_type == "train" and (arr_city == "舟山" or dep_city == "舟山"):
                _method = "🚄 高铁转🚌大巴"
            
            if _duration_min:
                try:
                    dur_val = float(_duration_min)
                    if dur_val >= 60:
                        dur_h = round(dur_val / 60.0, 1)
                        if dur_h.is_integer(): dur_h = int(dur_h)
                        _method += f" (约{dur_h}小时)"
                    else:
                        _method += f" (约{int(dur_val)}分钟)"
                except (ValueError, TypeError):
                    pass
                    
            _book_btn = f'<a class="btn-booking" href="{_safe_url(_jt)}" target="_blank" rel="noopener" style="background:linear-gradient(135deg,#3b82f6,#2563eb); padding:4px 8px; color:white; border-radius:4px; text-decoration:none; font-size:11px;">✈️ 预定</a>' if _jt else "-"
            
            tr = f"""
            <tr style="border-bottom: 1px solid var(--border2); text-align: left;">
                <td style="padding: 10px 8px; color: var(--text1); font-weight: 500;">{_esc(str(day_str))}</td>
                <td style="padding: 10px 8px; color: var(--text1); font-weight: 500;">{_esc(str(_dep_time))}</td>
                <td style="padding: 10px 8px; color: var(--text2);">{_esc(str(dep_city))}</td>
                <td style="padding: 10px 8px; color: var(--text1); font-weight: 500;">{_esc(str(_arr_time))}</td>
                <td style="padding: 10px 8px; color: var(--text2);">{_esc(str(arr_city))}</td>
                <td style="padding: 10px 8px; color: var(--text1);">{_esc(str(_method))}</td>
                <td style="padding: 10px 8px;">{_book_btn}</td>
            </tr>"""
            transport_rows.append(tr)
            
        tg_html = ""
        if transport_rows:
            tg_html = f"""
    <div class="sec booking-section">
        <h2>🚄 交通行程安排</h2>
        <div style="overflow-x: auto;">
            <table style="width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 8px;">
                <thead>
                    <tr style="background: var(--bg2); color: var(--text2); text-align: left;">
                        <th style="padding: 10px 8px; font-weight: 600;">日期</th>
                        <th style="padding: 10px 8px; font-weight: 600;">出发时间</th>
                        <th style="padding: 10px 8px; font-weight: 600;">出发站或出发机场</th>
                        <th style="padding: 10px 8px; font-weight: 600;">到达时间</th>
                        <th style="padding: 10px 8px; font-weight: 600;">到达站或到达机场</th>
                        <th style="padding: 10px 8px; font-weight: 600;">交通方式</th>
                        <th style="padding: 10px 8px; font-weight: 600;">飞猪预定</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(transport_rows)}
                </tbody>
            </table>
        </div>
        {''.join(transport_pv)}
    </div>"""

        # 酒店备选
        hotel_groups = _bk.get("hotel_groups", [])
        if not hotel_groups and _bk.get("hotel", {}).get("items"):
            _city = accommodation or "目的地"
            if len(city.split(",")) > 0:
                _city = city.split(",")[0]
            _source = _bk["hotel"].get("source", "实时查询")
            hotel_groups = [{"city": _city, "source": _source, "items": _bk["hotel"]["items"],
                             "price_meta": _bk["hotel"].get("price_meta")}]
        hotel_items_html = []
        for hg in hotel_groups:
            c = hg["city"]
            hlist = hg["items"]
            hotel_items_html.append(f'<h3 style="font-size:14px; margin: 10px 0 5px; color: var(--text1);">📍 {_esc(str(c))} 住宿备选</h3>')
            _hotel_meta = hg.get("price_meta") or _bk.get("hotel", {}).get("price_meta")
            hotel_items_html.append(_pv_html(_hotel_meta, "酒店价格", tag="div"))
            for i, _bh in enumerate(hlist):
                _name = _bh.get("name", "酒店")
                _price = _bh.get("price")
                if isinstance(_price, (int, float)):
                    _price_str = f"¥{_price:.0f}/晚"
                elif _price:
                    _price_str = f"¥{_esc(str(_price))}/晚"
                else:
                    _price_str = "暂无报价"
                _hbtn = f'<a class="btn-booking" href="{_safe_url(_bh.get("jump_url",""))}" target="_blank" rel="noopener" style="background:linear-gradient(135deg,#f97316,#ea580c)">🏨 预订</a>' if _bh.get("jump_url") else ""
                tag = f'<span style="background:var(--primary);color:#fff;padding:2px 4px;border-radius:4px;font-size:10px;margin-right:6px;">推荐 {i+1}</span>'
                _star = _esc(str(_bh.get("star", "星级")))
                _src = _esc(str(hg.get("source", "飞猪实时")))
                _dec = _esc(str(_bh.get("decoration_time", "未知")))
                hotel_items_html.append(f'<div class="bi-row"><div class="bi-icon" style="overflow:hidden; border-radius:8px;"><img src="{_safe_url(_bh.get("main_pic", ""))}" style="width:100%; height:100%; object-fit:cover;"></div><div class="bi-info"><div class="bi-name">{tag}{_esc(str(_name))}</div><div class="bi-meta">{_price_str} · {_star} · {_src} · 开业/装修: {_dec}</div></div><div class="bi-action">{_hbtn}</div></div>')

        # 覆盖 LLM 生成的酒店，替换为强化的备选列表
        if hotel_items_html:
            hotel_html_parts = [f"""
    <div class="sec booking-section">
        <h2>🏨 住宿推荐 (每日备选)</h2>
        <div class="booking-list">{''.join(hotel_items_html)}</div>
    </div>"""]
        # 门票
        _tks = _bk.get("tickets", {})
        if _tks:
            for _day in (itinerary or []):
                for _poi in _day.get("pois", []):
                    _n = _poi["name"]; _tdi = _tks.get(_n, {})
                    if _tdi and _tdi.get("source") != "fail":
                        _pm = _tdi.get("price_min")
                        if _pm:
                            _bu = _tdi.get("booking_url","") or f"https://www.fliggy.com/?q={urllib.parse.quote(_n+'门票')}"
                            
                            # 开放时间与门票详情（仅当飞猪返回真实数据时显示）
                            open_hours = _tdi.get("open_hours", "")
                            note_text = _tdi.get("note", "")
                            open_hours_esc = _esc(str(open_hours))
                            note_text_esc = _esc(str(note_text))
                            
                            ticket_details = ""
                            if open_hours or _pm:
                                ticket_details = f"""
                            <details style="margin-top:6px; cursor:pointer;">
                                <summary style="font-size:11px; font-weight:600; color:#3b82f6;">查看门票详情 ▾</summary>
                                <div style="margin-top:6px; padding:8px; background:var(--tbg); border-radius:6px; font-size:11px;">
                                    {f'<div style="margin-bottom:6px; color:var(--text2);">🕒 开放时间: {open_hours_esc}</div>' if open_hours else ''}
                                    {_pv_html(_tdi.get("opening_hours_meta"), "开放时间", tag="div") if open_hours else ''}
                                    {f'<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;"><span>🎟️ 门票</span><div><span style="color:#f59e0b; margin-right:8px; font-weight:bold;">¥{_pm}</span><a class="btn-booking" href="{_safe_url(_bu)}" target="_blank" style="padding:2px 8px;">飞猪预订</a></div></div>' if _pm else ''}
                                    {_pv_html(_tdi.get("price_meta"), "门票", tag="div")}
                                    {f'<div style="margin-top:4px; color:var(--text2); font-size:10px;">{note_text_esc}</div>' if note_text else ''}
                                </div>
                            </details>
                            """
                            ticket_items.append(f'<div class="bi-row" style="flex-direction:column; align-items:stretch;"><div style="display:flex; gap:12px; align-items:center;"><div class="bi-icon">🎫</div><div class="bi-info"><div class="bi-name">{_esc(str(_n))}</div></div></div>{ticket_details}</div>')
        
        if ticket_items:
            tickets_html = f"""
    <div class="sec booking-section">
        <h2>🎫 景区门票预订</h2>
        <div class="booking-list">{''.join(ticket_items)}</div>
    </div>"""

    ts = time.strftime("%Y-%m-%d")

    cover_extra = []
    if "+" in city:
        cover_extra.append(f"🗺️ {_esc(city.replace('+', '→'))}")
    if start_city: cover_extra.append(f'📍 起点：{_esc(str(start_city))}')
    if transport: cover_extra.append(f'🚗 {_esc(str(transport))}')
    if budget: cover_extra.append(f'💰 {_esc(str(budget))}')
    if preference: cover_extra.append(f'🎯 {_esc(str(preference))}')
    cover_extra_html = ' · '.join(cover_extra)

    day_map_labels = [{"day": day["day"]} for day in itinerary]

    from utils.brochure.renderer import render_brochure
    html = render_brochure(
        city=city,
        trip_label=trip_label,
        date_range_str=date_range_str,
        accommodation=accommodation or '市中心',
        cover_extra_html=cover_extra_html,
        day_html=''.join(day_html_parts),
        hotel_html=''.join(hotel_html_parts),
        tips_html=thtml,
        weather_html=whtml,
        budget_html=budget_html,
        tickets_html=tickets_html,
        food_highlights_html=fh_html,
        transport_html=tg_html,
        day_map_labels=day_map_labels,
        map_items_json=map_items_json,
        all_hotels_json=_js_json(all_hotels_data).replace("</", "<\\/"),
        research_source=research_source,
        generated_ts=ts,
        validation_removed=_validation_removed(validation),
        export_base=export_base,
    )
    return html


def generate(city="上海", itinerary=None, food_highlights=None, overall_note="", transport="", accommodation="", budget="", preference="", tips=None, weather=None, start_city="", people_count=2, start_date="", flyai_prices=None, research_source="", validation=None, budget_estimated=False):
    if not itinerary:
        print("⚠️ 无行程数据")
        return None
    outputs_dir = OUTPUTS_DIR
    os.makedirs(outputs_dir, exist_ok=True)
    safe_city = re.sub(r'[^\w\u4e00-\u9fa5\-\.]', '_', city)
    ts = time.strftime("%Y%m%d_%H%M%S")
    path = os.path.join(outputs_dir, f"{safe_city}_brochure_{ts}.html")
    # 导出文件（.ics/.gpx/.kml）与手册同名同目录，手册内用相对链接指向它们
    export_base = os.path.splitext(os.path.basename(path))[0]
    html = generate_brochure(itinerary, city, food_highlights, overall_note,
                            transport, accommodation, budget, preference, tips, weather, start_city, people_count, flyai_prices=flyai_prices, research_source=research_source, validation=validation, export_base=export_base, budget_estimated=budget_estimated)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ 旅游手册(含地图)已生成: {path}")
    return path
