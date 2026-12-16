"""ESPN에서 경기 일정·결과(2010년~), 컵 일정, 경기별 라인업·스탯·이벤트·배당을 받는다.

산출물
  cache/sb/<대회>_<연도>.json   : 연도별 경기 목록 원본(지난 해는 한 번만 받음)
  cache/sum/<경기id>.json       : 경기 요약(라인업·스탯·이벤트·배당) 압축본
  cache/matches.json            : 전체 경기 정규화 목록 (분석 모델 입력)
"""
import os, sys, json, glob, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (CACHE, MODEL, ESPN, MAIN, CUPS, REC_ONLY, HIST_FROM, http_json, load, save,
                    now_kst, parse_utc)

SB = os.path.join(CACHE, "sb")
SUM = os.path.join(CACHE, "sum")
os.makedirs(SB, exist_ok=True)
os.makedirs(SUM, exist_ok=True)

TODAY = now_kst()
YEAR = TODAY.year
SEASON_START = dt.datetime(YEAR if TODAY.month >= 7 else YEAR - 1, 7, 1, tzinfo=dt.timezone.utc)


def year_file(comp, y):
    return os.path.join(SB, f"{comp}_{y}.json")


def fetch_year(comp, y, force):
    fn = year_file(comp, y)
    if os.path.exists(fn) and not force:
        return load(fn, [])
    try:
        d = http_json(f"{ESPN}/{comp}/scoreboard?dates={y}&limit=1000")
    except Exception as e:
        print("  연도 목록 실패", comp, y, e)
        return load(fn, [])
    evs = [slim_event(e, comp) for e in d.get("events", [])]
    evs = [e for e in evs if e]
    save(fn, evs, compact=True)
    return evs


def slim_event(e, comp):
    try:
        c = e["competitions"][0]
        st = c.get("status") or e.get("status") or {}
        t = st.get("type", {})
        out = {"id": str(e["id"]), "comp": comp, "date": e["date"], "state": t.get("state"),
               "done": bool(t.get("completed")), "detail": t.get("shortDetail") or t.get("detail"),
               "stname": t.get("name")}
        if comp in CUPS and (e.get("season") or {}).get("slug"):
            out["rnd"] = e["season"]["slug"]
        for x in c["competitors"]:
            side = "h" if x.get("homeAway") == "home" else "a"
            tm = x.get("team", {})
            out[side] = {"id": str(tm.get("id")), "name": tm.get("displayName") or tm.get("name"),
                         "short": tm.get("shortDisplayName") or tm.get("abbreviation"),
                         "abbr": tm.get("abbreviation"), "logo": tm.get("logo")}
            sc = x.get("score")
            if isinstance(sc, dict):
                sc = sc.get("value")
            try:
                out[side + "s"] = None if sc in (None, "") else int(float(sc))
            except Exception:
                out[side + "s"] = None
            if x.get("shootoutScore") is not None:
                out[side + "so"] = x.get("shootoutScore")
            if x.get("winner") is not None:
                out[side + "w"] = x.get("winner")
        if "h" not in out or "a" not in out:
            return None
        v = c.get("venue") or {}
        if v.get("fullName"):
            out["venue"] = v["fullName"]
        va = v.get("address") or {}
        if va.get("city"):
            out["vcity"], out["vctry"] = va.get("city"), va.get("country")   # 날씨 예보용 경기장 도시
        if c.get("neutralSite"):
            out["neutral"] = True
        notes = c.get("notes") or []
        if notes:
            out["note"] = notes[0].get("headline")
        return out
    except Exception:
        return None


def slim_summary(s):
    """경기 요약에서 필요한 것만: 라인업(선발·교체·포지션·출전시간), 팀 스탯, 득점·카드, 배당."""
    out = {"rost": {}, "stats": {}, "ev": [], "odds": None, "form": {}}
    try:   # 전반 점수 [홈, 원정] (전반 끝 기준 계산·기록용)
        _ht = {}
        for t in ((s.get("header") or {}).get("competitions") or [{}])[0].get("competitors", []):
            ls = t.get("linescores") or []
            if ls:
                _ht[t.get("homeAway")] = int(float(ls[0].get("displayValue")))
        if "home" in _ht and "away" in _ht:
            out["ht"] = [_ht["home"], _ht["away"]]
    except Exception:
        pass
    subs = {}
    for k in s.get("keyEvents", []) or []:
        typ = (k.get("type") or {}).get("type") or ""
        clk = (k.get("clock") or {}).get("value")
        minute = int(clk // 60) if isinstance(clk, (int, float)) else None
        tid = str((k.get("team") or {}).get("id") or "")
        ps = [p["athlete"]["id"] for p in k.get("participants", []) if p.get("athlete")]
        if typ == "substitution" and len(ps) >= 2:
            subs[ps[0]] = ("in", minute)
            subs[ps[1]] = ("out", minute)
        if "goal" in typ or "card" in typ or typ.startswith("penalty"):
            out["ev"].append([typ, minute, tid] + ps[:2])
    for r in s.get("rosters", []) or []:
        tid = str((r.get("team") or {}).get("id"))
        lst = []
        for p in r.get("roster", []) or []:
            a = p.get("athlete") or {}
            pid = a.get("id")
            if not pid:
                continue
            pos = (p.get("position") or {}).get("abbreviation") or ""
            st = bool(p.get("starter"))
            sub = subs.get(pid)
            if st:
                mins = sub[1] if (sub and sub[0] == "out" and sub[1] is not None) else 90
            elif p.get("subbedIn") and sub and sub[0] == "in" and sub[1] is not None:
                mins = max(1, 90 - sub[1])
            elif p.get("subbedIn"):
                mins = 15
            else:
                mins = 0
            try:
                fpl = int(p.get("formationPlace") or 0) or None
            except Exception:
                fpl = None
            lst.append([pid, a.get("displayName"), pos, 1 if st else 0, mins, p.get("jersey"), fpl if st else None])
        out["rost"][tid] = {"f": r.get("formation"), "p": lst}
    for t in (s.get("boxscore") or {}).get("teams", []) or []:
        tid = str((t.get("team") or {}).get("id"))
        d = {}
        for x in t.get("statistics", []) or []:
            try:
                d[x["name"]] = float(x.get("displayValue"))
            except Exception:
                pass
        if d:
            out["stats"][tid] = d
    pc = (s.get("pickcenter") or s.get("odds") or [None])
    pc = pc[0] if pc else None
    if pc:
        out["odds"] = {
            "ou": pc.get("overUnder"), "over": pc.get("overOdds"), "under": pc.get("underOdds"),
            "spread": pc.get("spread"),
            "h": (pc.get("homeTeamOdds") or {}).get("moneyLine"),
            "a": (pc.get("awayTeamOdds") or {}).get("moneyLine"),
            "d": (pc.get("drawOdds") or {}).get("moneyLine"),
            "hs": (pc.get("homeTeamOdds") or {}).get("spreadOdds"),
            "as": (pc.get("awayTeamOdds") or {}).get("spreadOdds"),
            "prov": (pc.get("provider") or {}).get("name"),
        }
    for g in s.get("lastFiveGames", []) or []:
        tid = str((g.get("team") or {}).get("id"))
        out["form"][tid] = [{"id": str(e.get("id")), "r": e.get("gameResult"), "sc": e.get("score"),
                             "date": e.get("gameDate"), "opp": (e.get("opponent") or {}).get("displayName")}
                            for e in g.get("events", [])]
    return out


def fetch_summary(m, force=False):
    fn = os.path.join(SUM, m["id"] + ".json")
    if os.path.exists(fn) and not force:
        return load(fn)
    try:
        s = http_json(f"{ESPN}/{m['comp']}/summary?event={m['id']}")
    except Exception as e:
        print("  요약 실패", m["id"], e)
        return load(fn)
    out = slim_summary(s)
    out["at"] = now_kst().strftime("%Y-%m-%d %H:%M")
    save(fn, out, compact=True)
    return out


def main(days_ahead=3, h2h_years=6):
    allm = {}
    for comp in MAIN:
        for y in range(HIST_FROM, YEAR + 2):
            force = y >= YEAR - 1 if TODAY.month < 2 else y >= YEAR
            for e in fetch_year(comp, y, force):
                allm[e["id"]] = e
    for comp in REC_ONLY:   # 기록만: 최근 3년
        for y in range(YEAR - 2, YEAR + 2):
            for e in fetch_year(comp, y, y >= YEAR - 1):
                allm[e["id"]] = e
    for comp in CUPS:
        for y in range(YEAR - 1, YEAR + 2):
            for e in fetch_year(comp, y, y >= YEAR):
                allm[e["id"]] = e
    ms = sorted(allm.values(), key=lambda e: e["date"])
    print("경기 수", len(ms))

    now = dt.datetime.now(dt.timezone.utc)
    horizon = now + dt.timedelta(days=days_ahead)
    # 1) 이번 시즌 끝난 경기(분석 9개 대회): 라인업·스탯 — 한 번만 받음
    n_new = 0
    for m in ms:
        if m["comp"] in MAIN and m["done"] and parse_utc(m["date"]) >= SEASON_START:
            fn = os.path.join(SUM, m["id"] + ".json")
            if not os.path.exists(fn):
                fetch_summary(m); n_new += 1
    # 2) 앞으로 며칠 경기 + 진행 중 경기: 매번 새로(라인업 발표·배당)
    upcoming = [m for m in ms if (m["comp"] in MAIN or m["comp"] in CUPS) and not m["done"]
                and now - dt.timedelta(hours=3) <= parse_utc(m["date"]) <= horizon]
    for m in upcoming:
        fetch_summary(m, force=True)
    # 2-1) 끝난 지 12시간 안 된 경기: 경기 끝난 뒤에 받은 요약이 없으면 한 번 더 (슈팅·골 시간 → 억까 판단)
    n_fin = 0
    for m in ms:
        if (m["comp"] in MAIN or m["comp"] in CUPS) and m["done"] and now - dt.timedelta(hours=12) <= parse_utc(m["date"]) <= now:
            old = load(os.path.join(SUM, m["id"] + ".json")) or {}
            try:
                got = dt.datetime.strptime(old.get("at", ""), "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone(dt.timedelta(hours=9)))
            except Exception:
                got = None
            if not got or got < parse_utc(m["date"]) + dt.timedelta(minutes=110) or not old.get("stats"):
                fetch_summary(m, force=True); n_fin += 1
    if n_fin:
        print("끝난 경기 요약 다시 받음", n_fin)
    # 2-2) 곧 경기할 팀의 직전 경기 요약에 등번호·포메이션 자리가 없으면 다시 받음 (라인업 경기장 그림용, 한 번에 40개까지)
    teams = {t for m in upcoming for t in (m["h"]["id"], m["a"]["id"])}
    last = {}
    for m in ms:
        if m["comp"] in MAIN and m["done"] and parse_utc(m["date"]) < now:
            for t in (m["h"]["id"], m["a"]["id"]):
                if t in teams:
                    last[t] = m
    n_fp = 0
    for m in {x["id"]: x for x in last.values()}.values():
        if n_fp >= 40:
            break
        old = load(os.path.join(SUM, m["id"] + ".json")) or {}
        rows = [r for v in (old.get("rost") or {}).values() for r in v.get("p", [])]
        if rows and all(len(r) < 7 for r in rows):
            fetch_summary(m, force=True); n_fp += 1
    if n_fp:
        print("직전 경기 요약 다시 받음(포메이션 자리)", n_fp)
    # 3) 다가오는 경기 두 팀의 최근 맞대결 요약(상성 이유용) — 한 번만
    cut = now - dt.timedelta(days=365 * h2h_years)
    pairs = {frozenset((m["h"]["id"], m["a"]["id"])) for m in upcoming}
    n_h2h = 0
    for m in ms:
        if m["done"] and m["comp"] in MAIN and parse_utc(m["date"]) >= cut \
                and frozenset((m["h"]["id"], m["a"]["id"])) in pairs:
            fn = os.path.join(SUM, m["id"] + ".json")
            if not os.path.exists(fn):
                fetch_summary(m); n_h2h += 1
    print(f"요약: 이번 시즌 새로 {n_new}, 예정 {len(upcoming)}, 맞대결 {n_h2h}")
    save(os.path.join(CACHE, "matches.json"), ms, compact=True)
    return ms


if __name__ == "__main__":
    main()
