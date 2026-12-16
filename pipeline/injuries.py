"""결장자(부상·징계) 수집.

1) FotMob 경기 페이지: 9개 대회 전부. 공식 API가 아니라서 실패해도 전체 파이프라인은 계속 간다.
   경기 페이지의 내장 데이터(__NEXT_DATA__)에서 양 팀 'unavailable' 목록과 (있으면) 예상 라인업을 읽는다.
2) FPL 공식 API: 프리미어리그 부상·징계·출전 확률(%).

산출물: cache/absences.json  {espn_team_id: {"list": [...], "pred": [...] , "src": [...]}}
"""
import os, sys, re, json, time, difflib, unicodedata, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, http_json, load, save, parse_utc, now_kst

FOTMOB = "https://www.fotmob.com"
FAIL = [0]


def get(url, timeout=25):
    if FAIL[0] >= 4:
        raise RuntimeError("FotMob 연속 실패로 이번 갱신은 건너뜀")
    try:
        d = http_json(url, timeout=timeout, tries=2)
        FAIL[0] = 0
        return d
    except Exception:
        FAIL[0] += 1
        raise
FM_LEAGUE = {"eng.1": (47, "premier-league"), "eng.2": (48, "championship"), "esp.1": (87, "laliga"), "ita.1": (55, "serie"),
             "ger.1": (54, "bundesliga"), "fra.1": (53, "ligue-1"), "ned.1": (57, "eredivisie"),
             "por.1": (61, "liga-portugal"), "uefa.champions": (42, "champions-league"),
             "uefa.europa": (73, "europa-league"), "jpn.1": (223, "j-league"), "ksa.1": (536, "saudi-pro-league"),
             "sco.1": (64, "premiership"), "bel.1": (40, "first-division-a"), "tur.1": (71, "super-lig"), "ita.2": (86, "serie-b"), "esp.2": (140, "laliga2"), "aus.1": (113, "a-league")}
# 컵대회 FotMob 번호 (12-16 깃허브에서 일정 받기 확인). 감독·기대 득점 모으기엔 안 씀 → 라인업 확인용만
FM_CUP = {"eng.fa": (132, "fa-cup"), "eng.league_cup": (133, "efl-cup"), "esp.copa_del_rey": (138, "copa-del-rey"),
          "ita.coppa_italia": (141, "coppa-italia"), "ger.dfb_pokal": (209, "dfb-pokal"), "fra.coupe_de_france": (134, "coupe-de-france"),
          "ned.cup": (235, "knvb-beker"), "por.taca.portugal": (186, "taca-de-portugal"), "uefa.europa.conf": (10216, "conference-league"),
          "esp.super_cup": (139, "super-cup"), "ita.super_cup": (222, "super-cup")}
FM_URL = {}   # ESPN 경기 번호 → FotMob 경기 화면 주소 (알림 서버가 라인업 확인에 씀)
OUT = os.path.join(CACHE, "absences.json")


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(fc|cf|afc|sc|ac|as|ss|ssc|sv|vfb|vfl|tsg|rc|rcd|cd|ud|sd|ca|fk|sl|sporting clube de|club|de|the|1\.|1)\b", " ", s)
    s = s.replace("&", "and")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def sim(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0
    if a == b or a in b or b in a:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def next_data(html):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    return json.loads(m.group(1)) if m else None


def walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v)


def fm_fixtures(comp):
    lid, slug = FM_LEAGUE.get(comp) or FM_CUP[comp]
    got = []
    for url in (f"{FOTMOB}/api/leagues?id={lid}", f"{FOTMOB}/en-GB/leagues/{lid}/fixtures/{slug}"):
        try:
            d = get(url)
        except Exception as e:
            print("   FotMob 일정 실패", comp, url.split('.com')[1][:40], getattr(e, 'code', e))
            continue
        if isinstance(d, str):
            d = next_data(d)
        if not d:
            continue
        for o in walk(d):
            st = o.get("status") if isinstance(o.get("status"), dict) else None
            if st and isinstance(o.get("home"), dict) and isinstance(o.get("away"), dict) and (o.get("pageUrl") or o.get("id")):
                t = st.get("utcTime") or o.get("utcTime")
                if t:
                    got.append({"id": o.get("id"), "url": o.get("pageUrl"), "t": t,
                                "h": o["home"].get("name"), "a": o["away"].get("name")})
        if got:
            break
    return got


def fm_match(fx):
    urls = []
    if fx.get("url"):
        # FotMob 화면은 최대 1시간 저장본을 줌 → 매번 다른 값을 붙여 새 화면을 받음 (라인업 확정을 늦게 보던 원인)
        urls.append(FOTMOB + fx["url"].split("#")[0] + "?v=%d" % int(time.time()))
    if fx.get("id"):
        urls.append(f"{FOTMOB}/api/matchDetails?matchId={fx['id']}")
        urls.append(f"{FOTMOB}/match/{fx['id']}")
    for url in urls:
        try:
            d = get(url)
        except Exception as e:
            continue
        if isinstance(d, str):
            d = next_data(d)
        if d:
            return d
    return None


_SAMPLE = [0]


def parse_unavail(d):
    """경기 데이터에서 팀별 결장자와 예상/확정 라인업을 찾는다."""
    teams = []
    for o in walk(d):
        if isinstance(o.get("unavailable"), list) or (isinstance(o.get("starters"), list) and o.get("name")):
            nm = o.get("name") or o.get("teamName")
            un = []
            for p in o.get("unavailable") or []:
                if not isinstance(p, dict):
                    continue
                u = p.get("unavailability") or {}
                un.append({"name": p.get("name") or (p.get("firstName", "") + " " + p.get("lastName", "")).strip(),
                           "why": u.get("type") or p.get("type") or "unknown",
                           "back": u.get("expectedReturn") or p.get("expectedReturn")})
            xi, pl = [], []
            for p in o.get("starters") or []:
                if isinstance(p, dict) and p.get("name"):
                    xi.append(p["name"])
                    lay = p.get("verticalLayout") or p.get("horizontalLayout") or {}
                    if not isinstance(lay, dict):
                        lay = {}
                    pl.append({"n": p["name"], "j": p.get("shirtNumber") or p.get("shirt"), "x": lay.get("x"), "y": lay.get("y"),
                               "u": p.get("usualPlayingPositionId"), "pid": p.get("positionId")})
            if pl and not _SAMPLE[0]:
                _SAMPLE[0] = 1
                print("   FotMob 선발 필드 예:", sorted((o.get("starters") or [{}])[0].keys())[:30], "| 포메이션:", o.get("formation"), "| 좌표 예:", pl[0])
            teams.append({"team": nm, "un": un, "xi": xi, "pl": pl, "form": o.get("formation")})
    ltype = None
    for o in walk(d):
        if "lineupType" in o:
            ltype = o.get("lineupType"); break
    return teams, ltype


_FX = {}


def fixtures_cached(comp):
    """한 번 갱신하는 동안 대회 일정은 한 번만 받는다."""
    if comp not in _FX:
        _FX[comp] = fm_fixtures(comp)
    return _FX[comp]


def find_fx(m, fxs):
    t0 = parse_utc(m["date"])
    best, bs = None, 0
    for fx in fxs:
        try:
            if abs((parse_utc(fx["t"]) - t0).total_seconds()) > 3 * 3600:
                continue
        except Exception:
            continue
        s = sim(fx["h"], m["h"]["name"]) + sim(fx["a"], m["a"]["name"])
        if s > bs:
            best, bs = fx, s
    return best if best and bs >= 1.2 else None


def parse_xg(d):
    """FotMob 경기 기록에서 기대득점(xG) [홈, 원정]."""
    for o in walk(d):
        if o.get("key") == "expected_goals" and isinstance(o.get("stats"), list) and len(o["stats"]) >= 2:
            try:
                return [round(float(o["stats"][0]), 2), round(float(o["stats"][1]), 2)]
            except Exception:
                pass
    return None


def fotmob_xg(done):
    """끝난 경기의 기대득점을 받아 cache/xg.json에 쌓는다 (억까 판단용)."""
    path = os.path.join(CACHE, "xg.json")
    X = load(path, {}) or {}
    if os.environ.get("NO_EXT"):
        return X
    n = tried = 0
    for m in done:
        if m["id"] in X or m["comp"] not in FM_LEAGUE:
            continue
        fx = find_fx(m, fixtures_cached(m["comp"]))
        if not fx:
            continue
        tried += 1
        try:
            d = fm_match(fx)
        except Exception:
            d = None
        xg = parse_xg(d) if d else None
        if xg:
            X[m["id"]] = xg; n += 1
    save(path, X, compact=True)
    print(f"   FotMob xG: 새로 {n} / 시도 {tried} / 저장 {len(X)}")
    return X


def fotmob(upcoming):
    res, ok = {}, 0
    by_comp = {}
    for m in upcoming:
        by_comp.setdefault(m["comp"], []).append(m)
    for comp, lst in by_comp.items():
        if comp not in FM_LEAGUE and comp not in FM_CUP:
            continue
        fxs = fixtures_cached(comp)
        if not fxs:
            continue
        for m in lst:
            best = find_fx(m, fxs)
            if not best:
                continue
            if best.get("url"):
                FM_URL[m["id"]] = best["url"].split("#")[0]
            d = fm_match(best)
            if not d:
                continue
            teams, ltype = parse_unavail(d)
            for side in ("h", "a"):
                tm = m[side]
                cand = max(teams, key=lambda x: sim(x["team"], tm["name"]), default=None)
                if not cand or sim(cand["team"], tm["name"]) < 0.55:
                    continue
                r = res.setdefault(tm["id"], {"list": [], "pred": [], "src": []})
                for u in cand["un"]:
                    r["list"].append({"name": u["name"], "why": u["why"], "back": u["back"], "src": "FotMob"})
                if cand["xi"]:
                    r["pred"] = cand["xi"]; r["ptype"] = ltype
                    r["plu"] = {"form": cand.get("form"), "pl": cand.get("pl") or []}
                    if str(ltype).lower() != "predicted":
                        print(f"   FotMob 라인업({ltype}) {tm['name']} {m.get('date')} {len(cand['xi'])}명")
                r["src"].append("FotMob"); ok += 1
    from collections import Counter
    pt = Counter(str(v.get("ptype")) + ("/11명" if len(v.get("pred") or []) >= 11 else "/%d명" % len(v.get("pred") or [])) for v in res.values())
    print("   FotMob 라인업 종류:", dict(pt))
    print(f"   FotMob: 팀 {ok}개 결장 정보")
    return res


FPL_WHY = {"i": "injury", "s": "suspension", "d": "doubtful", "u": "unavailable", "n": "unavailable"}


def fpl(espn_teams):
    try:
        d = http_json("https://fantasy.premierleague.com/api/bootstrap-static/", timeout=30, tries=2)
    except Exception as e:
        print("   FPL 실패", getattr(e, "code", e)); return {}
    tmap = {}
    for t in d.get("teams", []):
        best = max(espn_teams, key=lambda x: max(sim(t["name"], x[1]), sim(t.get("short_name", ""), x[1])), default=None)
        if best and sim(t["name"], best[1]) >= 0.6:
            tmap[t["id"]] = best[0]
    res = {}
    for p in d.get("elements", []):
        if p.get("status") == "a" or p["team"] not in tmap:
            continue
        nw = (p.get("news") or "").lower()
        if p.get("status") in ("u", "n") and any(k in nw for k in ("loan", "joined", "permanent", "transfer", "left the club", "released", "contract")):
            continue  # 임대·이적·계약 종료로 빠진 선수
        if p.get("status") in ("u", "n") and not p.get("news"):
            continue
        r = res.setdefault(tmap[p["team"]], {"list": [], "pred": [], "src": ["FPL"]})
        r["list"].append({"name": f"{p.get('first_name','')} {p.get('second_name','')}".strip(),
                          "short": p.get("web_name"), "why": FPL_WHY.get(p.get("status"), "unknown"),
                          "chance": p.get("chance_of_playing_next_round"), "news": p.get("news"), "src": "FPL"})
    print(f"   FPL: 팀 {len(res)}개")
    return res


def run(upcoming):
    out = {}
    if os.environ.get("NO_EXT"):
        return out
    try:
        out = fotmob(upcoming)
    except Exception as e:
        print("   FotMob 전체 실패:", e)
    epl = {(m[s]["id"], m[s]["name"]) for m in upcoming if m["comp"] == "eng.1" for s in ("h", "a")}
    if epl:
        f = fpl(sorted(epl))
        for tid, r in f.items():
            o = out.setdefault(tid, {"list": [], "pred": [], "src": []})
            have = {norm(x["name"]) for x in o["list"]}
            for x in r["list"]:
                k = norm(x["name"])
                hit = next((y for y in o["list"] if sim(y["name"], x["name"]) > 0.85), None)
                if hit:
                    hit.update({"chance": x.get("chance"), "news": x.get("news")})
                    if "FPL" not in hit["src"]:
                        hit["src"] += "·FPL"
                elif k not in have:
                    o["list"].append(x)
            if "FPL" not in o["src"]:
                o["src"].append("FPL")
    save(OUT, {"at": now_kst().strftime("%Y-%m-%d %H:%M"), "teams": out}, compact=True)
    return out


if __name__ == "__main__":
    ms = load(os.path.join(CACHE, "matches.json"), [])
    now = dt.datetime.now(dt.timezone.utc)
    up = [m for m in ms if not m["done"] and m["comp"] in FM_LEAGUE and now <= parse_utc(m["date"]) <= now + dt.timedelta(days=3)]
    r = run(up)
    print(json.dumps(r, ensure_ascii=False)[:1500])
