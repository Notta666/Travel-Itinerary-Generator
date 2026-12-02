"""离线生成「水墨留白」手册样张到 outputs/ink-samples/（single / multi / empty）。

不访问网络：直接构造取数结果 -> build_view -> render_brochure。
用法：python scripts/render_ink_samples.py

需要已安装 requirements.txt（fonttools / brotli / jinja2）：缺少 fonttools 时手册会静默回退系统字体，
本脚本会检测每份样张是否含 @font-face，缺失则向 stderr 报警并以退出码 1 结束。
"""
import base64
import logging
import re
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from utils import provenance as pv  # noqa: E402
from utils.brochure.renderer import render_brochure  # noqa: E402
from utils.brochure.view import build_view  # noqa: E402

OUT_DIR = ROOT / "outputs" / "ink-samples"
BAD_1 = "https://example.invalid/a.jpg"
BAD_2 = "https://example.invalid/b.jpg"
GOOD_1 = "https://upload.wikimedia.org/wikipedia/commons/thumb/6/6b/West_Lake_Hangzhou.jpg/640px-West_Lake_Hangzhou.jpg"
GOOD_2 = "https://upload.wikimedia.org/wikipedia/commons/thumb/4/47/PNG_transparency_demonstration_1.png/280px-PNG_transparency_demonstration_1.png"


def _tiny_png_data_url():
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes([120, 150, 140]) * 8 for _ in range(8))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(png).decode()


def _poi(name, loc, slot, transit="", **kw):
    d = {"name": name, "location": loc, "address": kw.pop("address", ""), "time_slot": slot,
         "geo_status": "resolved", "verified": True, "transit": transit}
    d.update(kw)
    return d


def _stamp(value, src, ttl):
    return pv.stamp(value, src, ttl_hours=ttl)


def _view(itinerary, city, **kw):
    base = dict(photo_cache={}, hotel_cache={}, food_highlights=[], transport="", accommodation="",
                budget="", budget_estimated=False, preference="", tips={}, weather=None, start_city="",
                people_count=2, flyai_prices=None, research_source="", validation_removed=0,
                export_base="sample", generated_ts="2026-12-02")
    base.update(kw)
    return build_view(itinerary, city, **base)


def single():
    itinerary = [
        {"day": 1, "label": "西湖慢行", "accommodation_city": "杭州",
         "pois": [
             _poi("西湖断桥残雪", [120.1506, 30.2589], "09:00-11:00", "步行 15 分钟", address="北山街", cost="免费",
                  rating="4.8", note="清晨人少，沿白堤走到平湖秋月。"),
             _poi("灵隐寺", [120.1010, 30.2406], "14:00-16:30", "地铁 2 号线 20 分钟", address="法云弄1号",
                  cost="75", cost_meta=_stamp("75", "amap", pv.TTL_PRICE_HOURS), rating="4.7"),
             _poi("雷峰塔", [120.1486, 30.2318], "17:00-18:30", "打车 12 分钟", address="南山路15号", cost="40"),
         ],
         "foods": [
             {"name": "楼外楼", "location": [120.1448, 30.2570], "time_slot": "12:00-13:30", "cuisine": "杭帮菜",
              "cost": "人均180", "transit": "步行 8 分钟", "rating": "4.5"},
             {"name": "知味观", "location": [120.1650, 30.2480], "time_slot": "19:00-20:30", "cuisine": "杭帮点心",
              "cost": "人均90", "transit": "步行 10 分钟"},
         ]},
        {"day": 2, "label": "龙井与河坊街", "accommodation_city": "杭州",
         "pois": [
             _poi("龙井村", [120.1100, 30.2270], "09:30-11:30", "公交 27 路 25 分钟", address="龙井路", cost="免费"),
             _poi("河坊街", [120.1690, 30.2430], "15:00-17:30", "地铁 1 号线 18 分钟", address="河坊街", rating="4.3"),
         ],
         "foods": [
             {"name": "外婆家", "location": [120.1630, 30.2460], "time_slot": "12:30-13:30", "cuisine": "杭帮菜",
              "cost": "人均70", "transit": "步行 5 分钟"},
         ]},
    ]
    photos = {
        "西湖断桥残雪": [GOOD_1], "灵隐寺": [BAD_1], "雷峰塔": [_tiny_png_data_url()],
        "龙井村": [BAD_2], "河坊街": [GOOD_2], "楼外楼": [BAD_1],
    }
    hotels = {1: [
        {"name": "杭州西湖亚朵酒店", "location": "120.1580,30.2600", "rating": "4.6", "cost": "498",
         "distance": "850", "tel": "0571-80000000"},
        {"name": "杭州湖滨精品民宿", "location": "120.1620,30.2570", "rating": "4.4", "cost": "328",
         "distance": "1200", "tel": ""},
    ]}
    weather = {
        "success": True, "type": "forecast", "city": "杭州",
        "forecast": [
            {"date": "2026-12-05", "day_weather": "晴", "night_weather": "多云", "temp_range": "4~12°C"},
            {"date": "2026-12-06", "day_weather": "多云", "night_weather": "小雨", "temp_range": "6~11°C"}],
        "suggestions": ["早晚温差大，建议带薄外套", "第二天夜间有小雨，备好雨具"],
        "meta": _stamp("forecast", "weather:amap", pv.TTL_WEATHER_HOURS),
    }
    flyai = {
        "available": True,
        "train": {"items": [{"price": 73.0, "segments": [{"dep_time": "2026-12-05 08:00",
                                                          "arr_time": "2026-12-05 09:05", "duration_min": 65}],
                             "jump_url": ""}],
                  "source": "cache", "cheapest": 73.0, "count": 1,
                  "price_meta": _stamp(73.0, "flyai", pv.TTL_PRICE_HOURS),
                  "schedule_meta": _stamp(1, "flyai", pv.TTL_SCHEDULE_HOURS)},
        "hotel": {"items": [{"name": "杭州西湖亚朵酒店", "price": 468.0, "star": "四星", "main_pic": "",
                             "jump_url": ""}],
                  "source": "live", "cheapest": 468.0, "count": 1,
                  "price_meta": _stamp(468.0, "flyai", pv.TTL_PRICE_HOURS)},
        "tickets": {"灵隐寺": {"price_min": 75, "price_max": 75, "source": "regex",
                              "price_meta": _stamp({"min": 75, "max": 75}, "flyai", pv.TTL_PRICE_HOURS)}},
    }
    tips = {"general": ["西湖周末人多，建议早出门", "灵隐寺需另购香花券"],
            "preference_tips": ["喜欢安静可避开断桥，选苏堤"],
            "daily_tips": ["第一天步行较多，穿舒适的鞋"],
            "emergency": "急救 120 / 报警 110"}
    return _view(itinerary, "杭州", photo_cache=photos, hotel_cache=hotels, weather=weather,
                 flyai_prices=flyai, tips=tips, budget="共3000元", budget_estimated=False,
                 food_highlights=["楼外楼西湖醋鱼", "知味观猫耳朵", "外婆家茶香鸡"],
                 transport="高铁", accommodation="西湖周边", preference="人文 美食",
                 start_city="上海", research_source="xiaohongshu")


def multi():
    itinerary = [
        {"day": 1, "label": "杭州", "accommodation_city": "杭州",
         "pois": [_poi("西湖", [120.15, 30.25], "09:00-12:00", "步行 15 分钟"),
                  _poi("中国杭州低碳科技馆与西湖博览会博物馆联合展示中心", [120.16, 30.26], "14:00-16:00",
                       "地铁 1 号线 30 分钟")],
         "foods": [{"name": "知味观", "location": [120.165, 30.248], "time_slot": "12:30-13:30",
                    "cuisine": "杭帮菜", "cost": "人均90"}]},
        {"day": 2, "label": "苏州", "accommodation_city": "苏州",
         "pois": [_poi("拙政园", [120.629, 31.324], "09:00-11:30", "步行 10 分钟", cost="80"),
                  _poi("平江路", [120.636, 31.317], "14:00-17:00", "打车 8 分钟")],
         "foods": [{"name": "松鹤楼", "location": [120.620, 31.312], "time_slot": "12:00-13:00",
                    "cuisine": "苏帮菜", "cost": "人均150"}]},
        {"day": 3, "label": "乌镇", "accommodation_city": "乌镇",
         "pois": [_poi("乌镇西栅", [120.485, 30.640], "09:30-16:30", "步行 20 分钟", cost="150")],
         "foods": []},
    ]
    photos = {"西湖": [BAD_1], "拙政园": [GOOD_1], "平江路": [BAD_2], "乌镇西栅": [GOOD_2]}
    weather = {"success": False, "note": "天气服务暂不可用，出行前请查看实时预报。"}
    return _view(itinerary, "杭州+苏州+乌镇", photo_cache=photos, weather=weather, start_city="上海",
                 people_count=3, tips={"general": ["三城跨度大，建议高铁串联"]})


def empty():
    itinerary = [{"day": 1, "label": "", "accommodation_city": "",
                  "pois": [_poi("某某公园", [121.45, 31.22], "10:00-12:00"),
                           _poi("某某老街", None, "14:00-16:00")], "foods": []}]
    return _view(itinerary, "上海", tips={})


def main():
    # travel_pipeline 日志器可能不向 root 传播：直接挂 handler，保证字体内嵌失败的 warning 可见
    lg = logging.getLogger("travel_pipeline")
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
    lg.addHandler(handler)
    if lg.level == logging.NOTSET or lg.level > logging.WARNING:
        lg.setLevel(logging.WARNING)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    missing = []
    for name, fn in (("single", single), ("multi", multi), ("empty", empty)):
        path = OUT_DIR / f"{name}.html"
        html = render_brochure(fn())
        path.write_text(html, encoding="utf-8")
        faces = len(re.findall(r"@font-face\s*\{", html))  # 只数真正的规则，不数 CSS 注释里的字样
        print(f"{path}  {path.stat().st_size} 字节  @font-face x{faces}")
        if faces == 0:
            missing.append(name)
    if missing:
        print("警告：以下样张没有内嵌字体（@font-face），已回退系统字体：" + "、".join(missing)
              + "\n请先执行 pip install -r requirements.txt（需要 fonttools、brotli），再重新生成。",
              file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
