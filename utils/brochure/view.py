# -*- coding: utf-8 -*-
"""手册视图数据层：把行程 / 天气 / 飞猪数据整理成模板可直接消费的纯 dict。

约束：无网络、无 HTML、不做转义（由 Jinja2 autoescape 负责，避免双重转义）。
逻辑搬自 utils/brochure/__init__.py 的旧 f-string 实现。
"""
import datetime
import math
import re
import urllib.parse

from utils import provenance
from utils.exporters import sort_minute

_DATA_IMG = re.compile(r"^data:image/(png|jpeg|webp|gif);base64,", re.I)
_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍]")
_CN_DIGITS = "零一二三四五六七八九"


def cn_num(n):
    """1→一 … 10→十、11→十一、20→二十；n≤0 或 >99 返回 str(n)。"""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return str(n)
    if n <= 0 or n > 99:
        return str(n)
    if n < 10:
        return _CN_DIGITS[n]
    tens, ones = divmod(n, 10)
    return ("" if tens == 1 else _CN_DIGITS[tens]) + "十" + (_CN_DIGITS[ones] if ones else "")


_URL_JUNK = re.compile(r"[\x00-\x20\x7f]")
_URL_SCHEME = re.compile(r"^([a-z][a-z0-9+.\-]*):", re.I)


def clean_url(url):
    """只放行 http/https、相对 / 协议相对地址与 data:image（png/jpeg/webp/gif, base64）；其余返回 ""。

    先去掉全部 ASCII 控制字符与空白（浏览器解析 scheme 时会忽略它们，如开头的 SOH、"java<TAB>script:"）。
    不转义。
    """
    if not url:
        return ""
    raw = str(url)
    probe = _URL_JUNK.sub("", raw)  # 仅用于判定 scheme
    if not probe:
        return ""
    keep = raw.strip()  # 放行时保留原样（只去首尾空白），内部空格不动
    m = _URL_SCHEME.match(probe)
    if not m:
        return keep
    scheme = m.group(1).lower()
    if scheme in ("http", "https"):
        return keep if _URL_SCHEME.match(keep) else probe
    if scheme == "data":
        return probe if _DATA_IMG.match(probe) else ""
    return ""


def _day_num(value, position):
    """行程天号 → int；缺失 / 非法时退回该天的 1 基位置。"""
    try:
        n = int(value)
        return n if n > 0 else position
    except (TypeError, ValueError):
        return position


def normalize_days(itinerary):
    """返回天号已规整为 int 的行程浅拷贝（不改入参）。"""
    out = []
    for i, day in enumerate(itinerary or [], 1):
        d = dict(day)
        d["day"] = _day_num(day.get("day"), i)
        out.append(d)
    return out


def pv_view(meta, lead="", tag="p"):
    """溯源小字：{"text", "stale", "tag"}；非 stamp 结构 → None。"""
    if not provenance.is_stamped(meta):
        return None
    label = provenance.source_label(meta.get("source"))
    ts = provenance.fmt_fetched(meta)
    text = f"{label} · 更新于 {ts}" if ts else label
    if lead:
        text = f"{lead}：{text}"
    stale = bool(provenance.is_stale(meta))
    if stale:
        text += " · 可能已变化，出行前请核实"
    return {"text": text, "stale": stale, "tag": tag}


def _pvs(*views):
    return [v for v in views if v]


def build_cover(city, *, num_days, date_range="", people_count=None, budget="",
                budget_estimated=False, start_city="", transport="", preference="",
                accommodation=""):
    cities = [c.strip() for c in re.split(r"[+,，]", str(city or "")) if c.strip()]
    meta = []

    def add(k, v):
        if v:
            meta.append({"k": k, "v": str(v)})

    add("日期", date_range)
    add("同行", f"{people_count} 人" if people_count else "")
    add("预算", budget if (budget and not budget_estimated) else "")
    add("出发", start_city)
    add("交通", transport)
    add("偏好", preference)
    add("住宿", accommodation)
    return {
        "city": str(city or ""),
        "cities": cities,
        "long": sum(len(c) for c in cities) > 4,
        "trip_label": f"{cn_num(num_days)}日深度游",
        "date_range": date_range,
        "meta": meta,
    }


def date_range_label(weather):
    """天气预报首末日期 → "12月1日—3日"；无预报返回 ""（旧逻辑 :227-240）。"""
    if not (weather and weather.get("forecast")):
        return ""
    fc = weather["forecast"]
    try:
        d1 = datetime.datetime.strptime(fc[0]["date"], "%Y-%m-%d")
        d2 = datetime.datetime.strptime(fc[-1]["date"], "%Y-%m-%d")
        if d1 == d2:
            return f"{d1.month}月{d1.day}日"
        if d1.month == d2.month:
            return f"{d1.month}月{d1.day}日—{d2.day}日"
        return f"{d1.month}月{d1.day}日—{d2.month}月{d2.day}日"
    except Exception:
        return f"{fc[0].get('date', '')}—{fc[-1].get('date', '')}"


def _slot_key(slot):
    """当天排序键：与 .ics 导出共用 exporters.sort_minute，保证手册与日历顺序一致（sorted 稳定）。"""
    return sort_minute(slot["data"].get("time_slot"))


_WM_CHAR = re.compile(r"[A-Za-z一-鿿]")


def _split_cities(*values):
    out = []
    for v_ in values:
        for c in re.split(r"[+,，、/\s]+", str(v_ or "")):
            c = c.strip()
            if c:
                out.append(c)
                if c.endswith("市") and len(c) > 1:
                    out.append(c[:-1])
    return sorted(set(out), key=len, reverse=True)


def _watermark(name, cities=()):
    """无图文字卡的单字水印：去掉开头的城市名，再跳过开头的标点 / 括号 / 数字；取不到则回退原名首个字。"""
    raw = str(name or "").strip()
    rest = raw
    for c in cities or ():
        if c and rest.startswith(c) and len(rest) > len(c):
            rest = rest[len(c):]
            break
    m = _WM_CHAR.search(rest)
    if m:
        return m.group(0)
    m = _WM_CHAR.search(raw)
    return m.group(0) if m else raw[:1]


def _item(slot, photos, cities=()):
    d, is_food = slot["data"], slot["type"] == "food"
    tags = []
    if d.get("rating"):
        tags.append(f"★{d['rating']}")
    if d.get("cost"):
        tags.append(str(d["cost"]))
    if is_food and d.get("cuisine"):
        tags.append(str(d["cuisine"]))
    warn = []
    if not d.get("location"):
        warn.append("位置待核实")
    if d.get("verified") is False:
        warn.append("未在地图中检索到，请核实")
    pv = _pvs(pv_view(d.get("cost_meta"), "价格"))
    if d.get("opening_hours"):
        pv += _pvs(pv_view(d.get("opening_hours_meta"), f"营业时间 {d['opening_hours']}"))
    return {
        "kind": "food" if is_food else "sight",
        "name": d["name"],
        "time": d.get("time_slot", "") or "",
        "photo": clean_url(photos[0]) if photos else "",
        "watermark": _watermark(d["name"], cities),
        "tags": tags,
        "warn": warn,
        "transit": d.get("transit", "") or "",
        "city": str(d.get("city", "") or ""),
        "address": str(d.get("address", "") or "")[:45],
        "note": d.get("note", "") or "",
        "pv": pv,
    }


def build_days(itinerary, photo_cache, weather, cities=()):
    days, map_items = [], []
    photo_cache = photo_cache or {}
    forecast = (weather or {}).get("forecast") or []
    for di, day in enumerate(normalize_days(itinerary)):
        slots = [{"type": "sight", "data": p} for p in day.get("pois") or []]
        slots += [{"type": "food", "data": f} for f in day.get("foods") or []]
        slots.sort(key=_slot_key)
        date_label = ""
        if di < len(forecast):
            try:
                dt = datetime.datetime.strptime(forecast[di]["date"], "%Y-%m-%d")
                date_label = f"{dt.month}月{dt.day}日"
            except Exception:
                pass
        items = []
        for seq, s in enumerate(slots, 1):
            it = _item(s, photo_cache.get(s["data"]["name"], []), cities)
            items.append(it)
            loc = s["data"].get("location")
            map_items.append({
                "name": s["data"]["name"],
                "loc": list(loc) if loc else None,
                "type": it["kind"],
                "day": day["day"],
                "seq": seq,
                "time": it["time"],
                "unresolved": not loc,
            })
        days.append({
            "num": day["day"],
            "cn": cn_num(day["day"]),
            "title": day.get("label", "") or "",
            "date_label": date_label,
            "summary": day.get("summary", "") or "",
            "items": items,
        })
    return days, map_items


def build_weather(weather):
    if not weather:
        return None
    if weather.get("success") and weather.get("forecast"):
        return {
            "title": f"{weather['city']} 天气" if weather.get("city") else "天气",
            "days": [{"date": str(d.get("date", ""))[5:], "weather": str(d.get("day_weather", "")),
                      "temp": str(d.get("temp_range", ""))}
                     for d in (weather.get("forecast") or [])[:7]],
            "suggestions": [str(s) for s in (weather.get("suggestions") or [])[:3]],
            "pv": _pvs(pv_view(weather.get("meta"), "天气", "div")),
            "missing_note": "",
        }
    return {"title": "天气", "days": [], "suggestions": [], "pv": [],
            "missing_note": weather.get("note") or "天气数据暂缺"}


def _leg(leg, bk):
    items = leg.get("items") or []
    if not items:
        return None, None
    bucket = bk.get(leg.get("type", ""), {})
    bucket = bucket if isinstance(bucket, dict) else {}
    pv = pv_view(leg.get("schedule_meta") or bucket.get("schedule_meta"),
                 f"{leg.get('label') or '交通'} 班次与价格", "div")
    bi = items[0]
    segs = bi.get("segments") or bi.get("journeys") or []
    duration, dep_time, arr_time = "", "-", "-"
    if segs:
        s = segs[0]
        duration = s.get("duration_min") or s.get("duration") or ""
        dt, at = s.get("dep_time", ""), s.get("arr_time", "")
        if dt:
            dep_time = dt.split(" ")[1][:5] if " " in dt else dt
        if at:
            arr_time = at.split(" ")[1][:5] if " " in at else at
    label = leg.get("label") or ""
    day_str, route = "-", label
    if label.lower().startswith("day"):
        parts = label.split(" ", 2)
        if len(parts) >= 3:
            day_str, route = parts[0] + " " + parts[1], parts[2]
    rp = [p.strip() for p in route.replace("→", "-").split("-")]
    dep = rp[0] if len(rp) > 0 else "-"
    arr = rp[1] if len(rp) > 1 else "-"
    l_type = leg.get("type", "train")
    method = "飞机" if l_type == "flight" else ("高铁" if l_type == "train" else "大巴/自驾")
    if l_type == "train" and "舟山" in (arr, dep):
        method = "高铁转大巴"
    if duration:
        try:
            val = float(duration)
            if val >= 60:
                h = round(val / 60.0, 1)
                h = int(h) if float(h).is_integer() else h
                method += f" (约{h}小时)"
            else:
                method += f" (约{int(val)}分钟)"
        except (ValueError, TypeError):
            pass
    price = bi.get("price")
    try:
        price = float(price) if price is not None else None
    except (ValueError, TypeError):
        price = None
    return {"day": day_str, "dep_time": dep_time, "dep": dep, "arr_time": arr_time, "arr": arr,
            "method": _EMOJI.sub("", method).strip(), "price": price,
            "book_url": clean_url(bi.get("jump_url", ""))}, pv


def build_transport(flyai_prices, *, start_city="", city="", accommodation="", transport=""):
    bk = flyai_prices or {}
    has_bk = bk.get("available") or any(
        k in bk for k in ("flight", "train", "transport_legs", "hotel_groups", "tickets"))
    legs, pvs = [], []
    if has_bk:
        tlegs = list(bk.get("transport_legs") or [])
        if not tlegs:
            lt = "flight" if (bk.get("flight") or {}).get("items") else (
                "train" if (bk.get("train") or {}).get("items") else "")
            if lt:
                first = str(city or "").replace("，", ",").split(",")[0]
                route = f"{start_city}-{first}" if start_city else "出发地-目的地"
                tlegs.append({"label": f"Day 1 {route}", "type": lt, "items": bk[lt]["items"][:1]})
        for leg in tlegs:
            row, pv = _leg(leg, bk)
            if row:
                legs.append(row)
                if pv:
                    pvs.append(pv)
    lines = []
    if not legs:
        if start_city:
            lines.append(f"起点：{start_city}")
        if accommodation:
            lines.append(f"住宿：{accommodation}")
        if transport:
            lines.append(str(transport))
        if not lines:
            lines = ["各景点间交通便利，地铁 / 步行可达"]
    return {"legs": legs, "pv": pvs, "lines": lines}


def build_tickets(itinerary, flyai_prices):
    tks = (flyai_prices or {}).get("tickets") or {}
    out = []
    for day in itinerary or []:
        for poi in day.get("pois") or []:
            n = poi["name"]
            t = tks.get(n) or {}
            if not isinstance(t, dict) or not t or t.get("source") == "fail" or not t.get("price_min"):
                continue
            pm = t["price_min"]
            hours = t.get("open_hours", "")
            fliggy = f"https://www.fliggy.com/?q={urllib.parse.quote(n + '门票')}"
            book = clean_url(t.get("booking_url", "")) or fliggy
            pv = _pvs(pv_view(t.get("opening_hours_meta"), "开放时间", "div")) if hours else []
            pv += _pvs(pv_view(t.get("price_meta"), "门票", "div"))
            out.append({
                "name": n,
                "price_min": pm,
                "price": f"¥{pm}",
                "open_hours": hours,
                "note": t.get("note", "") or "",
                "book_url": book,
                "pv": pv,
            })
    return out


def build_tips(tips):
    if not tips:
        return []
    out = [{"label": "提示", "text": str(g)} for g in (tips.get("general") or [])[:5]]
    out += [{"label": "偏好", "text": str(p)} for p in (tips.get("preference_tips") or [])[:3]]
    out += [{"label": "每日", "text": str(d)} for d in (tips.get("daily_tips") or [])[:3]]
    if tips.get("emergency"):
        out.append({"label": "应急", "text": str(tips["emergency"])})
    return out


# ---------------------------------------------------------------- 住处 / 花费
_NUM = re.compile(r"\d+(?:\.\d+)?")


def _first_num(text):
    m = _NUM.search(str(text or "").replace(",", ""))
    return float(m.group()) if m else None


def _name_match(a, b):
    from utils.brochure import _normalize_name
    na, nb = _normalize_name(a), _normalize_name(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    short, long_ = (na, nb) if len(na) <= len(nb) else (nb, na)
    return len(short) >= 2 and short in long_


def _hotel_loc(loc):
    try:
        if isinstance(loc, str) and "," in loc:
            a, b = loc.split(",", 1)
            return [float(a), float(b)]
        if isinstance(loc, (list, tuple)) and len(loc) >= 2:
            return [float(loc[0]), float(loc[1])]
    except (ValueError, TypeError):
        pass
    return None


def _fliggy_url(name):
    return f"https://hotel.fliggy.com/hotel_detail2.htm?keywords={urllib.parse.quote(str(name or ''))}"


def build_hotels(hotel_cache, flyai_prices, *, city, accommodation):
    bk = flyai_prices or {}
    days, map_items, flat = [], [], []
    hotel_cache = hotel_cache or {}
    cities = _split_cities(city)
    for dnum in sorted(hotel_cache, key=lambda k: (_day_num(k, 10 ** 6), str(k))):
        hs = (hotel_cache.get(dnum) or [])[:3]
        if not hs:
            continue
        day_n = _day_num(dnum, len(days) + 1)
        options = []
        for hi, h in enumerate(hs):
            cost = h.get("cost")
            cost = "" if cost is None else str(cost).strip()
            if not cost or cost in ("?", "[]"):
                price, pv = "暂无报价", []
            else:
                price = f"¥{cost}"
                pv = _pvs(pv_view(h.get("cost_meta") or provenance.stamp(
                    cost, provenance.SOURCE_AMAP, ttl_hours=provenance.TTL_PRICE_HOURS), "价格", "div"))
            rating = str(h.get("rating") or "")
            dist = h.get("distance")
            loc = _hotel_loc(h.get("location"))
            name = str(h.get("name", ""))
            opt = {
                "idx": hi, "name": name,
                "photo": clean_url(h.get("_main_pic") or h.get("main_pic") or ""),
                "rating": "" if rating == "?" else rating,
                "distance": f"{dist}m" if dist else "",
                "tel": str(h.get("tel") or ""),
                "price": price, "pv": pv,
                "book_url": _fliggy_url(name),
                "selected": hi == 0, "has_loc": loc is not None,
                "watermark": _watermark(name, cities),
            }
            options.append(opt)
            flat.append(opt)
            if loc:
                map_items.append({"name": name, "loc": loc, "type": "hotel", "day": day_n,
                                  "seq": 0, "unresolved": False, "hIdx": hi})
        days.append({"day": day_n, "cn": cn_num(day_n), "options": options})

    groups = list(bk.get("hotel_groups") or [])
    hotel = bk.get("hotel") or {}
    if not groups and hotel.get("items"):
        _city = accommodation or "目的地"
        first = str(city or "").replace("，", ",").split(",")[0]
        if first:
            _city = first
        groups = [{"city": _city, "items": hotel["items"], "price_meta": hotel.get("price_meta")}]
    more = []
    for hg in groups:
        meta = hg.get("price_meta") or hotel.get("price_meta")
        gpv = _pvs(pv_view(meta, "酒店价格", "div"))
        rest = []
        for fh in hg.get("items") or []:
            fname = fh.get("name") or ""
            raw = fh.get("price")
            if isinstance(raw, (int, float)):
                pstr = f"¥{raw:.0f}/晚"
            elif raw:
                pstr = f"¥{raw}/晚"
            else:
                pstr = "暂无报价"
            matched = [o for o in flat if _name_match(fname, o["name"])]
            if matched:
                for o in matched:
                    if pstr != "暂无报价":
                        o["price"], o["pv"] = pstr, list(gpv)
                    if not o["photo"]:
                        o["photo"] = clean_url(fh.get("main_pic") or "")
                    if fh.get("jump_url"):
                        o["book_url"] = clean_url(fh["jump_url"]) or o["book_url"]
            else:
                rest.append({"name": str(fname or "酒店"), "watermark": _watermark(fname or "酒店", _split_cities(city, hg.get("city"))),
                             "photo": clean_url(fh.get("main_pic") or ""),
                             "price": pstr, "star": str(fh.get("star") or ""),
                             "book_url": clean_url(fh.get("jump_url") or "") or _fliggy_url(fname)})
        if rest:
            more.append({"city": str(hg.get("city", "")), "pv": list(gpv), "items": rest})
    return {"days": days, "more": more}, map_items


def parse_user_budget_total(budget, days, people):
    """用户填写的预算 → 总额（daily * days * people）；解析不出返回 None。"""
    budget = str(budget or "")
    days_n, ppl = max(int(days or 1), 1), max(int(people or 1), 1)
    nums = [int(n) for n in re.findall(r"\d+", budget.replace(",", "")) if int(n) >= 100]
    if not nums:
        return None
    val = max(nums)
    is_daily = any(x in budget for x in ["天", "日", "daily", "每天", "每日"])
    is_pp = any(x in budget for x in ["人均", "每人", "每人每天", "人均每天", "单人", "/人"])
    sp = ppl
    m = re.search(r"(\d+|两|三|四|五|六)人", budget)
    if m:
        w = m.group(1)
        sp = {"两": 2, "三": 3, "四": 4, "五": 5, "六": 6}.get(w) or (int(w) if w.isdigit() else sp)
    if not is_daily and not is_pp:
        return val  # 用户填的就是总额：原样返回，不做除法再乘回（避免 2500→2496）
    if is_daily:
        daily = val if is_pp else val // max(sp, 1)
    else:
        daily = val // days_n
    if daily <= 0:
        return None
    return daily * days_n * ppl


def _food_price(tags):
    for t in tags or []:
        t = str(t)
        if t.startswith("★"):
            continue
        n = _first_num(t)
        if n is not None:
            return n
    return None


def build_budget(*, hotels, legs, tickets, days, people_count, budget, budget_estimated):
    people = max(int(people_count or 1), 1)
    rooms = max(1, math.ceil(people / 2))
    lodging = 0.0
    for d in (hotels or {}).get("days") or []:
        sel = next((o for o in d.get("options") or [] if o.get("selected")), None)
        n = _first_num(sel.get("price")) if sel else None
        if n:
            lodging += n * rooms
    transport = sum(float(lg["price"]) for lg in legs or [] if lg.get("price")) * people
    tix = 0.0
    for t in tickets or []:
        try:
            tix += float(t.get("price_min") or 0)
        except (TypeError, ValueError):
            pass
    tix *= people
    food = 0.0
    for d in days or []:
        for it in d.get("items") or []:
            if it.get("kind") == "food":
                food += _food_price(it.get("tags")) or 0
    food *= people
    raw = [("住宿", lodging, False), ("交通", transport, False), ("门票", tix, False), ("餐饮", food, True)]
    raw = [(k, int(round(a)), e) for k, a, e in raw if a > 0]
    total = sum(a for _, a, _ in raw)
    if total <= 0:
        return None
    parts = [{"key": k, "amount": a, "amount_str": f"¥{a:,}", "estimate": e,
              "pct": round(a * 100 / total)} for k, a, e in raw]
    has_est = any(p["estimate"] for p in parts)
    basis = f"按首选住处、{people} 人计" + (" · 含 AI 估算，请核实" if has_est else "")
    ub = "" if budget_estimated else parse_user_budget_total(budget, len(days or []), people)
    return {"total": total, "total_str": f"¥{total:,}", "user_budget_str": f"¥{ub:,}" if ub else "",
            "parts": parts, "has_estimate": has_est, "basis": basis}


# ---------------------------------------------------------------- 总装
_NUMERALS = "0123456789¥,"


def build_view(itinerary, city, *, photo_cache, hotel_cache, food_highlights, transport,
               accommodation, budget, budget_estimated, preference, tips, weather, start_city,
               people_count, flyai_prices, research_source, validation_removed, export_base,
               generated_ts):
    """把取数结果整理成模板视图 dict（纯数据，无网络、无 HTML、不转义）。"""
    itinerary = itinerary or []
    days, day_map_items = build_days(itinerary, photo_cache, weather, _split_cities(city))
    hotels, hotel_map_items = build_hotels(hotel_cache, flyai_prices, city=city,
                                           accommodation=accommodation)
    transport_view = build_transport(flyai_prices, start_city=start_city, city=city,
                                     accommodation=accommodation, transport=transport)
    tickets = build_tickets(itinerary, flyai_prices)
    budget_view = build_budget(hotels=hotels, legs=transport_view["legs"], tickets=tickets,
                               days=days, people_count=people_count, budget=budget,
                               budget_estimated=budget_estimated)
    cover = build_cover(
        city, num_days=len(itinerary) if itinerary else 2, date_range=date_range_label(weather),
        people_count=people_count, budget=budget, budget_estimated=budget_estimated,
        start_city=start_city, transport=transport, preference=preference,
        accommodation=accommodation)
    # 粗体（Black 字重）用字：封面城市、总额、无图文字卡水印（含图片加载失败时由脚本换上的那一个字）
    heavy = [cover["city"], "·".join(cover["cities"]), _NUMERALS]
    if budget_view:
        heavy.append(budget_view["total_str"])
    heavy += [it["watermark"] for d in days for it in d["items"]]
    heavy += [o["watermark"] for d in hotels["days"] for o in d["options"]]
    heavy += [it["watermark"] for g in hotels["more"] for it in g["items"]]
    return {
        "cover": cover,
        "days": days,
        "map_items": day_map_items + hotel_map_items,
        "map_days": [d["num"] for d in days],
        "hotels": hotels,
        "tickets": tickets,
        "budget": budget_view,
        "weather": build_weather(weather),
        "transport": transport_view,
        "food_highlights": [str(h) for h in (food_highlights or []) if h][:6],
        "tips": build_tips(tips),
        "research_source": research_source or "",
        "validation_removed": validation_removed or 0,
        "export_base": export_base or "",
        "generated_ts": generated_ts or "",
        "heavy_text": "".join(heavy),
    }
