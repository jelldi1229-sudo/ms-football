"""12-20 슈팅 기록 모으기 (사용자 요청: 첫 슈팅 시각, 슈팅 많이 하는 팀인지, 역습·세트피스 슈팅/골).

FotMob 경기 기록의 슈팅 지도(슈팅마다 분, 상황, 유효 여부, 골 여부)를 끝난 경기마다 받아 팀별로 줄여 저장한다.
산출물: model/shot_hist.json {espn_id: {"h": [..], "a": [..]}} (ESPN 홈·원정 기준)
  팀 값: [첫 슈팅 분(없으면 -1), 슈팅, 유효 슈팅, 0~25분 슈팅, 역습 슈팅, 세트피스 슈팅, 역습 골, 세트피스 골, 페널티 골, 골]
        cache/shot_hist_no.json {espn_id: 시도 횟수}
BUDGET(초)은 환경 변수로 바꿀 수 있음 (따로 모으는 워크플로는 길게)."""
import os, sys, time, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MODEL, load, save, parse_utc
import injuries as IJ

PATH = os.path.join(MODEL, "shot_hist.json")
NO = os.path.join(CACHE, "shot_hist_no.json")
BUDGET = float(os.environ.get("SHOT_BUDGET", "60"))
GAP = float(os.environ.get("SHOT_GAP", "0.35"))
SP = {"SetPiece", "FromCorner", "FreeKick", "ThrowInSetPiece", "IndirectFreeKick"}


def shots_of(d):
    """슈팅 지도 목록 찾기"""
    best = None
    for o in IJ.walk(d):
        for k in ("shots", "shotmap"):
            v = o.get(k)
            if isinstance(v, list) and v and isinstance(v[0], dict) and "min" in v[0] and ("teamId" in v[0] or "teamid" in v[0]):
                if best is None or len(v) > len(best):
                    best = v
    return best


def home_id(d):
    for o in IJ.walk(d):
        h = o.get("homeTeam")
        if isinstance(h, dict) and h.get("id") is not None and isinstance(h.get("name"), str):
            a = o.get("awayTeam") or {}
            return h["id"], h["name"], a.get("id"), a.get("name")
    return None


def summarize(sh, tid):
    xs = sorted([s for s in sh if s.get("teamId") == tid], key=lambda s: (s.get("min") or 0, s.get("minAdded") or 0))
    first = xs[0].get("min") if xs else -1
    g = lambda s: s.get("eventType") == "Goal" and not s.get("isOwnGoal")
    sit = lambda s: s.get("situation") or ""
    return [first, len(xs), sum(1 for s in xs if s.get("isOnTarget")), sum(1 for s in xs if (s.get("min") or 0) <= 25),
            sum(1 for s in xs if sit(s) == "FastBreak"), sum(1 for s in xs if sit(s) in SP),
            sum(1 for s in xs if sit(s) == "FastBreak" and g(s)), sum(1 for s in xs if sit(s) in SP and g(s)),
            sum(1 for s in xs if sit(s) == "Penalty" and g(s)), sum(1 for s in xs if g(s))]


def note(m, d, X):
    sh = shots_of(d)
    hi = home_id(d)
    if not sh or not hi:
        return False
    hid, hn, aid, an = hi
    if IJ.sim(hn, m["a"]["name"]) > IJ.sim(hn, m["h"]["name"]):
        hid, aid = aid, hid
    X[m["id"]] = {"h": summarize(sh, hid), "a": summarize(sh, aid)}
    return True


def run(ms, budget=None):
    budget = BUDGET if budget is None else budget
    X = load(PATH, {}) or {}
    import coaches
    C = load(coaches.PATH, {}) or {}
    C.setdefault("fx", {}); C.setdefault("fxno", {})
    NOD = load(NO, {}) or {}
    t0 = time.time()
    now = dt.datetime.now(dt.timezone.utc)
    y0 = int(coaches.season_of("eng.1", now)[:4])   # 이번 시즌 먼저
    todo = []
    for m in ms:
        if not m.get("done") or m.get("hs") is None or m["comp"] not in IJ.FM_LEAGUE or m["id"] in X or NOD.get(m["id"], 0) >= 2:
            continue
        t = parse_utc(m["date"])
        if t.year < y0 - 1 or (t.year == y0 - 1 and t.month < 7 and m["comp"] != "jpn.1"):
            continue
        if now - t < dt.timedelta(hours=3):
            continue
        todo.append((t, m))
    todo.sort(key=lambda x: x[0], reverse=True)
    got = tried = fxn = 0
    for t, m in todo:
        if time.time() - t0 > budget or IJ.FAIL[0] >= 6:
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
            if d and note(m, d, X):
                ok = True
                break
            if IJ.FAIL[0] >= 6:
                break
        if ok:
            got += 1
            if got % 200 == 0:
                save(PATH, X, compact=True)
        else:
            NOD[m["id"]] = NOD.get(m["id"], 0) + 1
    if fxn:
        save(coaches.PATH, C, compact=True)
    save(PATH, X, compact=True)
    save(NO, NOD, compact=True)
    print(f"   슈팅 기록: 새로 {got} / 시도 {tried} / 저장 {len(X)} / 남은 {len(todo) - got} / {time.time()-t0:.0f}초")
    return X


if __name__ == "__main__":
    ms = load(os.path.join(CACHE, "matches.json"), []) or []
    X = run(ms)
    if os.environ.get("SHOT_SHOW"):
        for k in list(X)[:5]:
            print(k, X[k])
