"""
旅游手册生成器 — 图文并茂 + 交互地图
========================================
一本包含: 封面 → 每日行程(图片卡片) → 交互式高德地图 → 必吃推荐 → 交通指南
"""
import os, json, time, urllib.request, urllib.parse, re, datetime, logging, threading
from utils.config import AMAP_KEY, BASE_DIR, OUTPUTS_DIR
from utils import provenance
from utils.brochure.basemap import bake_basemaps
from utils.brochure.routes import plan_legs
from utils.brochure.renderer import _js_json, render_brochure  # noqa: F401  (_js_json 供外部沿用旧路径导入)
from utils.brochure.view import build_view, normalize_days, pv_view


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
    itinerary = normalize_days(_deduplicate_itinerary(itinerary))
    num_days = len(itinerary) if itinerary else 2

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
    # 酒店主图兜底：高德检索结果无图时按名称取图（只对每天展示的前 3 家）
    stay_city_by_day = {day["day"]: day.get("accommodation_city", city) for day in itinerary}
    for day_num, hotels in hotel_cache.items():
        for h in hotels[:3]:
            if h.get("_main_pic") or h.get("main_pic"):
                continue
            try:
                from utils.image_fetcher import get_photos
                fallback_photos = get_photos(h["name"], stay_city_by_day.get(day_num, city), category="")
                if fallback_photos:
                    h["_main_pic"] = fallback_photos[0]
            except Exception:
                pass

    view = build_view(
        itinerary, city,
        photo_cache=photo_cache, hotel_cache=hotel_cache, food_highlights=food_highlights,
        transport=transport, accommodation=accommodation, budget=budget,
        budget_estimated=budget_estimated, preference=preference, tips=tips, weather=weather,
        start_city=start_city, people_count=people_count, flyai_prices=flyai_prices,
        research_source=research_source, validation_removed=_validation_removed(validation),
        export_base=export_base, generated_ts=time.strftime("%Y-%m-%d"),
    )
    view["map_legs"] = plan_legs(view["days"], view["map_items"], dest_cities[0] if dest_cities else city,
                                 transport=transport, amap=amap)
    view["basemaps"] = bake_basemaps(view["map_items"], view["map_legs"], amap)
    view["map_legs_pv"] = pv_view(provenance.stamp(True, provenance.SOURCE_AMAP), "路线与用时")
    return render_brochure(view)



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
