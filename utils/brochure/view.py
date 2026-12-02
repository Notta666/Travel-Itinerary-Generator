# -*- coding: utf-8 -*-
"""手册视图数据层：把行程 / 天气 / 飞猪数据整理成模板可直接消费的纯 dict。

约束：无网络、无 HTML、不做转义（由 Jinja2 autoescape 负责，避免双重转义）。
逻辑搬自 utils/brochure/__init__.py 的旧 f-string 实现。
"""
import datetime
import re
import urllib.parse

from utils import provenance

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


def clean_url(url):
    """去空白并拦截危险协议；不转义。"""
    if not url:
        return ""
    u = str(url).strip()
    scheme = u.split(":", 1)[0].lower() if ":" in u else ""
    if scheme in ("javascript", "vbscript"):
        return ""
    if scheme == "data":
        return u if _DATA_IMG.match(u) else ""
    return u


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
        if d1.month == d2.month:
            return f"{d1.month}月{d1.day}日—{d2.day}日"
        return f"{d1.month}月{d1.day}日—{d2.month}月{d2.day}日"
    except Exception:
        return f"{fc[0].get('date', '')}—{fc[-1].get('date', '')}"


def _slot_key(slot):
    t = slot["data"].get("time_slot", "") or ""
    for p in ("09", "10", "11", "12", "13", "14", "15", "16", "17", "18"):
        if p in t:
            return int(p)
    return 12


def _watermark(name):
    stripped = re.sub(r"[（(][^）)]*[）)]", "", str(name or "")).strip()
    return (stripped or str(name or ""))[:1]


def _item(slot, photos):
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
        "watermark": _watermark(d["name"]),
        "tags": tags,
        "warn": warn,
        "transit": d.get("transit", "") or "",
        "address": str(d.get("address", "") or "")[:45],
        "note": d.get("note", "") or "",
        "pv": pv,
    }


def build_days(itinerary, photo_cache, weather):
    days, map_items = [], []
    photo_cache = photo_cache or {}
    forecast = (weather or {}).get("forecast") or []
    for di, day in enumerate(itinerary or []):
        slots = [{"type": "sight", "data": p} for p in day.get("pois", [])]
        slots += [{"type": "food", "data": f} for f in day.get("foods", [])]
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
            it = _item(s, photo_cache.get(s["data"]["name"], []))
            items.append(it)
            loc = s["data"].get("location")
            map_items.append({
                "name": s["data"]["name"],
                "loc": list(loc) if loc else None,
                "type": it["kind"],
                "day": day["day"],
                "seq": seq,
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
    if weather.get("success"):
        return {
            "title": f"{weather.get('city', '')} 天气",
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
                 f"{leg.get('label', '交通')} 班次与价格", "div")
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
    label = leg.get("label", "")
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
            lt = "flight" if bk.get("flight", {}).get("items") else (
                "train" if bk.get("train", {}).get("items") else "")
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
        for poi in day.get("pois", []):
            n = poi["name"]
            t = tks.get(n) or {}
            if not t or t.get("source") == "fail" or not t.get("price_min"):
                continue
            pm = t["price_min"]
            hours = t.get("open_hours", "")
            book = t.get("booking_url", "") or f"https://www.fliggy.com/?q={urllib.parse.quote(n + '门票')}"
            pv = _pvs(pv_view(t.get("opening_hours_meta"), "开放时间", "div")) if hours else []
            pv += _pvs(pv_view(t.get("price_meta"), "门票", "div"))
            out.append({
                "name": n,
                "price_min": pm,
                "price": f"¥{pm}",
                "open_hours": hours,
                "note": t.get("note", "") or "",
                "book_url": clean_url(book),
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
