"""API-Football(api-sports) — 3way 핸디(유럽식 핸디) 배당 확인용.
키는 깃허브 비밀값 APISPORTS_KEY 에서만 읽고, 절대 출력하지 않는다.
무료 요금제가 하루 100번이라 12시간에 한 번만 부른다."""
import os, json, time, urllib.request, datetime as dt
from common import CACHE, load, save

BASE = "https://v3.football.api-sports.io"
PROBE = os.path.join(CACHE, "apisports_probe.json")


def get(path):
    key = os.environ.get("APISPORTS_KEY")
    if not key:
        return None
    req = urllib.request.Request(BASE + path, headers={"x-apisports-key": key})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def probe():
    """오늘 경기 배당 한 쪽(page 1)을 받아서 어떤 배당 종류가 있는지, 3way 핸디가 있는지 기록."""
    if not os.environ.get("APISPORTS_KEY"):
        print("   API-Football: 키 없음 (건너뜀)"); return
    old = load(PROBE, {}) or {}
    if old.get("t") and time.time() - old["t"] < 12 * 3600:
        print("   API-Football: 12시간 안에 확인함 (건너뜀) ·", old.get("summary")); return
    day = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y-%m-%d")
    try:
        j = get(f"/odds?date={day}&page=1") or {}
    except Exception as e:
        print("   API-Football 실패:", str(e)[:120]); return
    errs = j.get("errors")
    res = j.get("response") or []
    names, hres = {}, []
    for f in res:
        for b in f.get("bookmakers") or []:
            for bet in b.get("bets") or []:
                names[bet.get("name")] = names.get(bet.get("name"), 0) + 1
                if "handicap result" in str(bet.get("name", "")).lower() and len(hres) < 3:
                    hres.append({"bookmaker": b.get("name"), "fixture": (f.get("fixture") or {}).get("id"),
                                 "values": (bet.get("values") or [])[:9]})
    summary = f"경기 {len(res)}개 · 전체 {(j.get('paging') or {}).get('total')}쪽 · 3way 핸디 {'있음' if hres else '없음'}"
    save(PROBE, {"t": time.time(), "day": day, "summary": summary, "errors": errs, "remaining": (j.get('paging') or {}),
                 "bets": sorted(names, key=lambda k: -names[k])[:40], "handicap_result": hres})
    print("   API-Football:", summary, "· 오류:", errs or "없음")
    print("   배당 종류:", ", ".join(sorted(names, key=lambda k: -names[k])[:25]))
    for h in hres[:2]:
        print("   3way 핸디 예:", h["bookmaker"], h["values"])


# ───────────── 3way 핸디(유럽식 핸디) 배당: 로또픽 후보 전용 ─────────────
# 우리 11개 대회 → API-Football 리그 번호 (시즌은 시작 연도)
LEAGUES = {"eng.1": 39, "eng.2": 40, "esp.1": 140, "fra.1": 61, "ita.1": 135, "ger.1": 78,
           "ned.1": 88, "por.1": 94, "uefa.champions": 2, "uefa.europa": 3, "jpn.1": 98}
EH = os.path.join(CACHE, "eh.json")
USE = os.path.join(CACHE, "apisports_use.json")
BET365 = 8
DAILY_MAX = 90          # 무료 하루 100번 중 여유 10번
ODDS_EVERY = 8 * 3600   # 배당은 8시간마다
FIX_EVERY = 12 * 3600   # 팀 이름 맞추기용 경기 목록은 12시간마다


def _use(n=0):
    day = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")   # 무료 한도는 UTC 자정에 초기화
    u = load(USE, {}) or {}
    if u.get("day") != day:
        u = {"day": day, "n": 0}
    u["n"] += n
    if n:
        save(USE, u)
    return u["n"]


def _get(path):
    if _use() >= DAILY_MAX:
        raise RuntimeError("오늘 요청 한도 거의 다 씀")
    _use(1)
    return get(path) or {}


def _parse_line(v):
    """'Home -1' → ('h', -1.0) / 'Draw +2' → ('d', 2.0) / 'Away -1' → ('a', -1.0). 라인은 홈 기준."""
    try:
        side, num = str(v).split()
        return {"Home": "h", "Draw": "d", "Away": "a"}[side], float(num)
    except Exception:
        return None, None


def fetch_eh(ms):
    """우리 대회 시작 전 경기의 3way 핸디 배당을 받아 cache/eh.json에 저장 ({ESPN 경기 id: {라인: [홈, 무, 원정]}})."""
    if not os.environ.get("APISPORTS_KEY"):
        return
    from injuries import sim
    from common import MAIN, parse_utc
    st = load(EH, {}) or {}
    now = time.time()
    if st.get("t") and now - st["t"] < ODDS_EVERY:
        print(f"   3way 핸디: {len(st.get('g', {}))}경기 (다음 갱신까지 {int((ODDS_EVERY - (now - st['t'])) / 60)}분) · 오늘 요청 {_use()}번")
        return
    nowd = dt.datetime.now(dt.timezone.utc)
    up = [m for m in ms if m["comp"] in MAIN and m["state"] == "pre" and nowd <= parse_utc(m["date"]) <= nowd + dt.timedelta(days=3)]
    comps = sorted({m["comp"] for m in up if m["comp"] in LEAGUES})
    try:
        # 1) 'Handicap Result' 배당 번호 (한 번만)
        if not st.get("bet"):
            j = _get("/odds/bets?search=Handicap")
            for b in j.get("response") or []:
                if str(b.get("name", "")).lower() == "handicap result":
                    st["bet"] = b["id"]
        if not st.get("bet"):
            print("   3way 핸디: 배당 번호를 못 찾음"); save(EH, st); return
        # 2) 경기 목록 (팀 이름·시간 → ESPN 경기와 맞추기), 12시간마다
        fx = st.get("fx") or {}
        if not st.get("tf") or now - st["tf"] > FIX_EVERY:
            fx = {}
            d0 = nowd.strftime("%Y-%m-%d"); d1 = (nowd + dt.timedelta(days=3)).strftime("%Y-%m-%d")
            for c in comps:
                season = int(min(parse_utc(m["date"]) for m in up if m["comp"] == c).strftime("%Y"))
                for s_ in (season, season - 1):
                    j = _get(f"/fixtures?league={LEAGUES[c]}&season={s_}&from={d0}&to={d1}")
                    rs = j.get("response") or []
                    if rs:
                        for f in rs:
                            fx[str(f["fixture"]["id"])] = {"c": c, "s": s_, "t": f["fixture"]["date"],
                                                           "h": f["teams"]["home"]["name"], "a": f["teams"]["away"]["name"]}
                        break
            st["fx"], st["tf"] = fx, now
        # 3) 리그별 3way 핸디 배당 (Bet365)
        odds = {}
        for c, s_ in sorted({(v["c"], v["s"]) for v in fx.values()}):
            for page in (1, 2, 3):
                j = _get(f"/odds?league={LEAGUES[c]}&season={s_}&bookmaker={BET365}&bet={st['bet']}&page={page}")
                for f in j.get("response") or []:
                    fid = str((f.get("fixture") or {}).get("id"))
                    for b in f.get("bookmakers") or []:
                        for bet in b.get("bets") or []:
                            lines = {}
                            for v in bet.get("values") or []:
                                side, L = _parse_line(v.get("value"))
                                if side is None:
                                    continue
                                lines.setdefault(L, {})[side] = float(v["odd"])
                            odds[fid] = {str(L): [x["h"], x["d"], x["a"]] for L, x in lines.items() if len(x) == 3}
                if page >= ((j.get("paging") or {}).get("total") or 1):
                    break
        # 4) ESPN 경기와 맞추기
        g = {}
        for fid, o in odds.items():
            f = fx.get(fid)
            if not f or not o:
                continue
            t0 = parse_utc(f["t"].replace("+00:00", "Z")[:16] + "Z") if "T" in f["t"] else None
            best, bs = None, 0
            for m in up:
                if m["comp"] != f["c"] or (t0 and abs((parse_utc(m["date"]) - t0).total_seconds()) > 3 * 3600):
                    continue
                s = sim(f["h"], m["h"]["name"]) + sim(f["a"], m["a"]["name"])
                if s > bs:
                    best, bs = m, s
            if best and bs >= 1.2:
                g[best["id"]] = o
        st["g"], st["t"] = g, now
        save(EH, st)
        print(f"   3way 핸디: {len(g)}경기 맞춤 (배당 {len(odds)}경기, 경기 목록 {len(fx)}개) · 오늘 요청 {_use()}번")
    except Exception as e:
        save(EH, st)
        print("   3way 핸디 실패:", str(e)[:150], "· 오늘 요청", _use(), "번")
