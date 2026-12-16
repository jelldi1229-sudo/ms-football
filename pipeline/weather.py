"""경기장 날씨 예보 → 강풍·폭우 주의 (픽·추천은 안 바꿈, 화면 표시만).

12-17 시험(유럽 13개 리그 2만 4,750경기, 킥오프~2시간 관측 날씨 vs 배당):
  강풍(평균 풍속 40km/h+ 또는 돌풍 70km/h+) → 골이 배당 예상보다 적음 (오버 44% vs 49%, 6시즌 모두)
  폭우(3시간 강수 3mm+) → 골이 배당 예상보다 많음 (오버 57% vs 52%, 6시즌 중 5)
Open-Meteo 무료 예보(키 없음), 경기장 도시는 ESPN 경기 정보의 주소.
산출물: site/data/wx.json {경기번호: {w 평균풍속 최대, g 돌풍 최대, p 3시간 강수, t 기온, f: ["wind"|"rain"], at}}
"""
import os, sys, json, time, urllib.request, urllib.parse, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import MODEL, DATA, ANALYZE, load, save, parse_utc

GEO = os.path.join(MODEL, "geo_city.json")
CC = {"England": "GB", "Scotland": "GB", "Wales": "GB", "Northern Ireland": "GB", "Spain": "ES", "Italy": "IT", "Germany": "DE", "France": "FR",
      "Netherlands": "NL", "Belgium": "BE", "Portugal": "PT", "Turkey": "TR", "Türkiye": "TR", "Turkiye": "TR", "Japan": "JP", "Saudi Arabia": "SA",
      "Australia": "AU", "Monaco": "MC", "Austria": "AT", "Switzerland": "CH", "Greece": "GR", "Scotland ": "GB"}
WIND, GUST, RAIN = 40.0, 70.0, 3.0


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "ms-football weather"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def geocode(city, ctry):
    q = city.split(",")[0].strip()
    r = _get("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode({"name": q, "count": 10, "language": "en"})).get("results") or []
    want = CC.get(ctry or "")
    r2 = [x for x in r if want and x.get("country_code") == want] or ([] if want else r)
    if not r2:
        return None
    x = max(r2, key=lambda x: x.get("population") or 0)
    return [round(x["latitude"], 3), round(x["longitude"], 3)]


def run(ms, budget=40):
    t0 = time.time()
    now = dt.datetime.now(dt.timezone.utc)
    games = [m for m in ms if m["comp"] in ANALYZE and not m.get("done") and m.get("vcity")
             and now - dt.timedelta(hours=2) < parse_utc(m["date"]) <= now + dt.timedelta(hours=72)]
    geo = load(GEO, {}) or {}
    changed = False
    for m in games:
        k = f"{m['vcity']}|{m.get('vctry') or ''}"
        if k in geo or time.time() - t0 > budget / 2:
            continue
        try:
            geo[k] = geocode(m["vcity"], m.get("vctry"))
        except Exception as e:
            print("   날씨: 위치 찾기 실패", k, e)
            continue
        changed = True
    if changed:
        save(GEO, geo)
    fc = {}
    out = {}
    locs = sorted({tuple(geo[f"{m['vcity']}|{m.get('vctry') or ''}"]) for m in games if geo.get(f"{m['vcity']}|{m.get('vctry') or ''}")})
    # 여러 경기장을 한 번에 묻기 (무료 예보는 자주 부르면 막힘) — 50곳씩
    for i in range(0, len(locs), 50):
        part = locs[i:i + 50]
        for tryn in range(3):
            try:
                d = _get("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
                    "latitude": ",".join(str(x[0]) for x in part), "longitude": ",".join(str(x[1]) for x in part),
                    "hourly": "wind_speed_10m,wind_gusts_10m,precipitation,temperature_2m", "timezone": "UTC", "forecast_days": 4, "wind_speed_unit": "kmh"}), timeout=40)
                d = d if isinstance(d, list) else [d]
                for loc, x in zip(part, d):
                    h = x["hourly"]
                    fc[loc] = {t: (h["wind_speed_10m"][j], h["wind_gusts_10m"][j], h["precipitation"][j], h["temperature_2m"][j]) for j, t in enumerate(h["time"])}
                break
            except Exception as e:
                print("   날씨: 예보 실패", len(part), "곳", e)
                time.sleep(5 * (tryn + 1))
    for m in games:
        loc = geo.get(f"{m['vcity']}|{m.get('vctry') or ''}")
        if not loc or tuple(loc) not in fc:
            continue
        key = tuple(loc)
        F = fc[key]
        k0 = parse_utc(m["date"]).replace(minute=0, second=0, microsecond=0)
        hrs = [F.get((k0 + dt.timedelta(hours=i)).strftime("%Y-%m-%dT%H:00")) for i in range(3)]
        hrs = [x for x in hrs if x and x[0] is not None]
        if not hrs:
            continue
        w = max(x[0] for x in hrs); g = max((x[1] or 0) for x in hrs); p = sum((x[2] or 0) for x in hrs)
        tt = sum((x[3] or 0) for x in hrs) / len(hrs)
        f = (["wind"] if (w >= WIND or g >= GUST) else []) + (["rain"] if p >= RAIN else [])
        out[m["id"]] = {"w": round(w), "g": round(g), "p": round(p, 1), "t": round(tt), "f": f, "at": now.strftime("%m-%d %H:%M")}
    save(os.path.join(DATA, "wx.json"), out, compact=True)
    print(f"날씨 예보 {len(out)}경기 · 강풍 {sum('wind' in v['f'] for v in out.values())} · 폭우 {sum('rain' in v['f'] for v in out.values())} · {time.time()-t0:.0f}초")
