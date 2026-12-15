"""지난 경기 기대 득점 모으기 (시험용, 모델에는 아직 안 씀).

FotMob 경기 기록에 있는 기대 득점(슈팅 위치·종류까지 반영한 값)을 이번 시즌·지난 시즌 끝난 경기마다 받아 둔다.
한 번 갱신할 때 시간을 정해 두고 조금씩만 받는다. 감독 기록(coaches.py)이 받은 경기 기록에서도 함께 뽑는다.
다 모이면 '슈팅으로 어림한 기대 득점' 대신 이 값으로 다시 시험한다.

산출물: model/xg_hist.json {espn_id: [홈 기대 득점, 원정 기대 득점]}  (ESPN 홈·원정 기준으로 맞춤)
        cache/xg_hist_no.json {espn_id: 시도 횟수}
"""
import os, sys, time, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MODEL, load, save, parse_utc
import injuries as IJ

PATH = os.path.join(MODEL, "xg_hist.json")
NO = os.path.join(CACHE, "xg_hist_no.json")
SEASONS = 2       # 이번 시즌 + 지난 시즌
BUDGET = 90       # 한 번 갱신에 쓰는 최대 시간(초)
GAP = 0.4
_X = None


def store():
    global _X
    if _X is None:
        _X = load(PATH, {}) or {}
    return _X


def home_name(d):
    for o in IJ.walk(d):
        h = o.get("homeTeam")
        if isinstance(h, dict) and isinstance(h.get("name"), str):
            return h["name"]
    return None


def note(m, d):
    """FotMob 경기 기록 d에서 기대 득점을 뽑아 저장 (감독 기록 모을 때도 부름)."""
    if not d or not m.get("done"):
        return False
    xg = IJ.parse_xg(d)
    if not xg:
        return False
    hn = home_name(d)
    if hn and IJ.sim(hn, m["a"]["name"]) > IJ.sim(hn, m["h"]["name"]):
        xg = [xg[1], xg[0]]   # FotMob 홈·원정이 ESPN과 반대
    store()[m["id"]] = xg
    return True


def run(ms):
    X = store()
    if os.environ.get("NO_EXT"):
        return X
    import coaches
    C = load(coaches.PATH, {}) or {}
    C.setdefault("fx", {}); C.setdefault("fxno", {})
    NOD = load(NO, {}) or {}
    t0 = time.time()
    now = dt.datetime.now(dt.timezone.utc)
    y0 = int(coaches.season_of("eng.1", now)[:4]) - (SEASONS - 1)
    todo = []
    for m in ms:
        if not m.get("done") or m.get("hs") is None or m["comp"] not in IJ.FM_LEAGUE or m["id"] in X or NOD.get(m["id"], 0) >= 2:
            continue
        t = parse_utc(m["date"])
        if t.year < y0 or (t.year == y0 and t.month < 7 and m["comp"] != "jpn.1"):
            continue
        if now - t < dt.timedelta(hours=3):
            continue
        todo.append((t, m))
    todo.sort(key=lambda x: x[0], reverse=True)
    got = tried = fxn = 0
    for t, m in todo:
        if time.time() - t0 > BUDGET or IJ.FAIL[0] >= 4:
            break
        key = f"{m['comp']}|{coaches.season_of(m['comp'], t)}"
        if key not in C["fx"]:
            if time.time() - C["fxno"].get(key, 0) < 12 * 3600:
                continue
            fx = coaches.season_fixtures(m["comp"], key.split("|")[1])
            time.sleep(GAP)
            if fx:
                C["fx"][key] = [{k: f[k] for k in ("id", "url", "t", "h", "a")} for f in fx]; fxn += 1
            else:
                C["fxno"][key] = time.time()
                continue
        fx = IJ.find_fx(m, C["fx"][key])
        if not fx:
            NOD[m["id"]] = NOD.get(m["id"], 0) + 1
            continue
        tried += 1
        ok = False
        urls = ([IJ.FOTMOB + fx["url"]] if fx.get("url") else []) + (
            [f"{IJ.FOTMOB}/api/matchDetails?matchId={fx['id']}", f"{IJ.FOTMOB}/match/{fx['id']}"] if fx.get("id") else [])
        for url in urls:
            try:
                d = IJ.get(url)
            except Exception:
                d = None
            time.sleep(GAP)
            if isinstance(d, str):
                d = IJ.next_data(d)
            if d and note(m, d):
                ok = True
                break
            if IJ.FAIL[0] >= 4:
                break
        if ok:
            got += 1
        else:
            NOD[m["id"]] = NOD.get(m["id"], 0) + 1
    if fxn:
        save(coaches.PATH, C, compact=True)
    save(PATH, X, compact=True)
    save(NO, NOD, compact=True)
    print(f"   기대 득점 기록: 새로 {got} / 시도 {tried} / 저장 {len(X)} / 남은 {len(todo) - got} / {time.time()-t0:.0f}초")
    return X
