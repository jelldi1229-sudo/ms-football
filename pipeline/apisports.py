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
# 우리 18개 대회 → API-Football 리그 번호 (시즌은 시작 연도)
LEAGUES = {"eng.1": 39, "eng.2": 40, "esp.1": 140, "fra.1": 61, "ita.1": 135, "ger.1": 78,
           "ned.1": 88, "por.1": 94, "uefa.champions": 2, "uefa.europa": 3, "jpn.1": 98, "ksa.1": 307,
           "sco.1": 179, "bel.1": 144, "tur.1": 203, "ita.2": 136, "esp.2": 141, "aus.1": 188}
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


_LAST = [0.0]
PER_RUN = 7             # 무료는 1분에 10번까지 → 한 번 갱신에 7번만, 6.5초 간격


def _get(path):
    if _use() >= DAILY_MAX:
        raise RuntimeError("오늘 요청 한도 거의 다 씀")
    w = 6.5 - (time.time() - _LAST[0])
    if w > 0:
        time.sleep(w)
    _LAST[0] = time.time()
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
    """우리 대회 시작 전 경기의 3way 핸디 배당을 받아 cache/eh.json에 저장 ({ESPN 경기 id: {라인: [홈, 무, 원정]}}).
    무료 요금제는 리그+시즌 조회가 막혀 있어서, 날짜로 경기 목록을 받고 경기별로 배당을 받는다."""
    if not os.environ.get("APISPORTS_KEY"):
        return
    from injuries import sim
    from common import MAIN, parse_utc
    st = load(EH, {}) or {}
    now = time.time()
    n0 = _use()
    nowd = dt.datetime.now(dt.timezone.utc)
    up = [m for m in ms if m["comp"] in MAIN and m["comp"] in LEAGUES and m["state"] == "pre"
          and nowd <= parse_utc(m["date"]) <= nowd + dt.timedelta(hours=40)]
    errs = []
    try:
        if not st.get("bet"):
            j = _get("/odds/bets?search=Handicap")
            if j.get("errors"): errs.append(("bets", j["errors"]))
            for b in j.get("response") or []:
                if str(b.get("name", "")).lower() == "handicap result":
                    st["bet"] = b["id"]
        if not st.get("bet"):
            print("   3way 핸디: 배당 번호를 못 찾음", errs); save(EH, st); return
        # 1) 날짜별 경기 목록 (12시간마다, 하루 1번 요청) → ESPN 경기와 맞추기
        fx = st.get("fx") or {}
        if not fx or not st.get("tf") or now - st["tf"] > FIX_EVERY:
            fx = {}
            ids = set(LEAGUES.values())
            for d in sorted({(parse_utc(m["date"])).strftime("%Y-%m-%d") for m in up}):
                j = _get(f"/fixtures?date={d}")
                if j.get("errors"): errs.append(("fixtures " + d, j["errors"]))
                for f in j.get("response") or []:
                    if (f.get("league") or {}).get("id") in ids:
                        fx[str(f["fixture"]["id"])] = {"t": f["fixture"]["date"], "lg": f["league"]["id"],
                                                       "h": f["teams"]["home"]["name"], "a": f["teams"]["away"]["name"]}
            st["fx"], st["tf"] = fx, now
        inv = {v: k for k, v in LEAGUES.items()}
        match = {}
        for fid, f in fx.items():
            c = inv.get(f["lg"]); t0 = parse_utc(f["t"][:16] + "Z")
            best, bs = None, 0
            for m in up:
                if m["comp"] != c or abs((parse_utc(m["date"]) - t0).total_seconds()) > 3 * 3600:
                    continue
                sc = sim(f["h"], m["h"]["name"]) + sim(f["a"], m["a"]["name"])
                if sc > bs:
                    best, bs = m, sc
            if best and bs >= 1.2:
                match[fid] = best
        # 2) 경기별 3way 핸디 배당 (킥오프가 가까운 순, 한도 안에서)
        g = dict(st.get("g") or {})
        got = st.get("got") or {}      # 경기별 마지막으로 받은 시각
        todo = [(fid, m) for fid, m in sorted(match.items(), key=lambda x: (x[1]["id"] in g, x[1]["date"]))
                if now - got.get(fid, 0) > ODDS_EVERY]
        for fid, m in todo:
            if _use() >= DAILY_MAX or _use() - n0 >= PER_RUN:
                break
            got[fid] = now
            j = _get(f"/odds?fixture={fid}&bookmaker={BET365}&bet={st['bet']}")
            if j.get("errors"): errs.append(("odds " + fid, j["errors"])); continue
            for f in j.get("response") or []:
                for b in f.get("bookmakers") or []:
                    for bet in b.get("bets") or []:
                        lines = {}
                        for v in bet.get("values") or []:
                            side, L = _parse_line(v.get("value"))
                            if side is not None:
                                lines.setdefault(L, {})[side] = float(v["odd"])
                        o = {str(L): [x["h"], x["d"], x["a"]] for L, x in lines.items() if len(x) == 3}
                        if o:
                            g[m["id"]] = o
        # 지난 경기 정리
        keep = {m["id"] for m in ms if m["state"] == "pre"}
        st["g"] = {k: v for k, v in g.items() if k in keep}
        st["got"] = {k: v for k, v in got.items() if k in match}
        save(EH, st)
        left = sum(1 for fid, _ in todo if now - st["got"].get(fid, 0) > ODDS_EVERY)
        print(f"   3way 핸디: {len(st['g'])}경기 (경기 목록 {len(fx)}개, 맞춤 {len(match)}개, 남은 {left}개) · 오늘 요청 {_use()}번", ("· 오류 " + str(errs)[:300]) if errs else "")
    except Exception as e:
        save(EH, st)
        print("   3way 핸디 실패:", str(e)[:150], "· 오늘 요청", _use(), "번", str(errs)[:300])
