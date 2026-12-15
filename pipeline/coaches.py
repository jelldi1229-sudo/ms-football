"""감독 기록 모으기 (시험용).

FotMob 경기 기록에서 양 팀 감독 이름을 받아 cache/coach.json 에 쌓는다.
지난 시즌 경기까지 거슬러 올라가되, 한 번 갱신할 때 시간을 정해 두고 조금씩만 받는다.
모델에는 아직 쓰지 않는다. 다 모이면 감독 상성이 실제로 맞히는 데 도움이 되는지 따로 시험한다.

산출물: cache/coach.json
  {"m": {espn_id: [홈 감독, 홈 감독 id, 원정 감독, 원정 감독 id]},
   "no": {espn_id: 시도 횟수}, "fx": {"대회|시즌": [{id,t,h,a}, ...]}, "fxno": {"대회|시즌": 시각}}
"""
import os, sys, time, json, datetime as dt
from urllib.parse import quote
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MODEL, load, save, parse_utc
import injuries as IJ

PATH = os.path.join(CACHE, "coach.json")
SEASONS = 4          # 이번 시즌 포함 몇 시즌
BUDGET = 150         # 한 번 갱신에 쓰는 최대 시간(초)
GAP = 0.4            # 요청 사이 쉬는 시간(초)


def season_of(comp, t):
    if comp == "jpn.1":
        return str(t.year)
    y = t.year if t.month >= 7 else t.year - 1
    return f"{y}/{y + 1}"


def season_fixtures(comp, season):
    lid, slug = IJ.FM_LEAGUE[comp]
    urls = [f"{IJ.FOTMOB}/api/leagues?id={lid}&season={quote(season, safe='')}",
            f"{IJ.FOTMOB}/en-GB/leagues/{lid}/fixtures/{slug}?season={season.replace('/', '-')}"]
    for url in urls:
        try:
            d = IJ.get(url)
        except Exception as e:
            print("   감독: 일정 실패", comp, season, getattr(e, "code", e))
            continue
        if isinstance(d, str):
            d = IJ.next_data(d)
        if not d:
            continue
        got, seen = [], set()
        for o in IJ.walk(d):
            st = o.get("status") if isinstance(o.get("status"), dict) else None
            if st and isinstance(o.get("home"), dict) and isinstance(o.get("away"), dict) and o.get("id"):
                t = st.get("utcTime") or o.get("utcTime")
                if t and o["id"] not in seen:
                    seen.add(o["id"])
                    got.append({"id": o["id"], "url": o.get("pageUrl"), "t": t,
                                "h": o["home"].get("name"), "a": o["away"].get("name")})
        if got:
            return got
    return []


def _name(c):
    if isinstance(c, list):
        c = c[0] if c else None
    if isinstance(c, str):
        return c, None
    if not isinstance(c, dict):
        return None, None
    nm = c.get("name")
    if isinstance(nm, dict):
        nm = nm.get("fullName") or (str(nm.get("firstName", "")) + " " + str(nm.get("lastName", ""))).strip()
    if not nm:
        nm = (str(c.get("firstName", "")) + " " + str(c.get("lastName", ""))).strip()
    return (nm or None), c.get("id")


def parse_coach(d, hname, aname):
    cands = []
    for o in IJ.walk(d):
        if "coach" not in o:
            continue
        nm, cid = _name(o.get("coach"))
        if nm:
            cands.append((o.get("name") if isinstance(o.get("name"), str) else o.get("teamName"), nm, cid))
    if len(cands) < 2:
        return None
    seen, uniq = set(), []
    for c in cands:
        if (c[0], c[1]) not in seen:
            seen.add((c[0], c[1])); uniq.append(c)
    h = a = None
    if all(c[0] for c in uniq):
        h = max(uniq, key=lambda c: IJ.sim(c[0], hname))
        a = max(uniq, key=lambda c: IJ.sim(c[0], aname))
        if h is a or IJ.sim(h[0], hname) < 0.6 or IJ.sim(a[0], aname) < 0.6:
            h = a = None
    if h is None:
        h, a = uniq[0], uniq[1]
    return [h[1], h[2], a[1], a[2]]


def run(ms):
    C = load(PATH, {}) or {}
    C.setdefault("m", {}); C.setdefault("no", {}); C.setdefault("fx", {}); C.setdefault("fxno", {})
    if C.get("v") != 2:   # 주소를 더 보도록 바꿈 → 예전에 못 찾은 경기 다시 시도
        C["no"] = {}; C["v"] = 2
    if os.environ.get("NO_EXT"):
        return C
    t0 = time.time()
    now = dt.datetime.now(dt.timezone.utc)
    first = season_of("eng.1", now)
    y0 = int(first[:4]) - (SEASONS - 1)
    todo = []
    for m in ms:
        if not m.get("done") or m["comp"] not in IJ.FM_LEAGUE or m["id"] in C["m"] or C["no"].get(m["id"], 0) >= 2:
            continue
        t = parse_utc(m["date"])
        if t.year < y0 or (t.year == y0 and t.month < 7 and m["comp"] != "jpn.1"):
            continue
        todo.append((t, m))
    todo.sort(key=lambda x: x[0], reverse=True)
    got = tried = fxn = bad = 0
    for t, m in todo:
        if time.time() - t0 > BUDGET:
            break
        key = f"{m['comp']}|{season_of(m['comp'], t)}"
        if key not in C["fx"]:
            if time.time() - C["fxno"].get(key, 0) < 12 * 3600:
                continue
            fx = season_fixtures(m["comp"], key.split("|")[1])
            time.sleep(GAP)
            if fx:
                C["fx"][key] = [{k: f[k] for k in ("id", "url", "t", "h", "a")} for f in fx]
                fxn += 1
            else:
                C["fxno"][key] = time.time()
                continue
        fx = IJ.find_fx(m, C["fx"][key])
        if not fx:
            C["no"][m["id"]] = C["no"].get(m["id"], 0) + 1
            continue
        tried += 1
        d = r = None
        urls = ([IJ.FOTMOB + fx["url"]] if fx.get("url") else []) + (
            [f"{IJ.FOTMOB}/api/matchDetails?matchId={fx['id']}", f"{IJ.FOTMOB}/match/{fx['id']}"] if fx.get("id") else [])
        for url in urls:   # 첫 주소에 라인업이 없으면 다음 주소도 봄
            try:
                d1 = IJ.get(url)
            except Exception:
                d1 = None
            time.sleep(GAP)
            if isinstance(d1, str):
                d1 = IJ.next_data(d1)
            if d1:
                d = d1
                r = parse_coach(d1, m["h"]["name"], m["a"]["name"])
                if r:
                    break
            if IJ.FAIL[0] >= 4:
                break
        if d:
            try:
                import xghist
                xghist.note(m, d)   # 같은 기록에서 기대 득점도 함께 저장
            except Exception:
                pass
        if r:
            C["m"][m["id"]] = r; got += 1
        else:
            C["no"][m["id"]] = C["no"].get(m["id"], 0) + 1
            if bad < 3:
                bad += 1
                js = json.dumps(d)[:200000] if d else ""
                i = js.find('"coach')
                print("   감독 못 찾음:", m["comp"], m["date"][:10], m["h"]["name"], "-", m["a"]["name"],
                      "| 기록 받음" if d else "| 기록 못 받음", "| coach 글자", i, js[max(0, i - 120):i + 160] if i >= 0 else "")
        if IJ.FAIL[0] >= 4:
            print("   감독: FotMob 연속 실패로 멈춤")
            break
    save(PATH, C, compact=True)
    save(os.path.join(MODEL, "coach.json"), C["m"], compact=True)
    left = len(todo) - got
    print(f"   감독 기록: 새로 {got} / 시도 {tried} / 새 일정 {fxn} / 저장 {len(C['m'])} / 남은 {left} / {time.time()-t0:.0f}초")
    return C
