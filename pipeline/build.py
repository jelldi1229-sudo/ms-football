"""날짜별 경기 목록 + 경기별 분석 파일을 만들고, 픽을 고정(락)·채점한다.

픽 고정 규칙 (한 번 준 픽은 바뀌지 않게)
  - 두 팀 라인업이 발표되면 그 시점의 픽으로 고정
  - 라인업이 없어도 킥오프 40분 전이 지나면 고정
  - 고정 전까지는 '예상 픽'으로 표시(라인업·결장 정보가 들어오면 바뀔 수 있음)
"""
import os, sys, json, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MODEL, DATA, MAIN, COMP_KO, load, save, now_kst, parse_utc, KST, kst_date
import model as MD

PICKS = os.path.join(MODEL, "picks.json")
GDIR = os.path.join(DATA, "g")
os.makedirs(GDIR, exist_ok=True)


def team_js(t):
    return {"id": t["id"], "name": t["name"], "ko": MD.tko(t), "abbr": t.get("abbr"),
            "logo": f"https://a.espncdn.com/i/teamlogos/soccer/500/{t['id']}.png"}


def settle(pick, hs, as_):
    """결과: 1 적중, 0.5 반적중, 0 적특(무효), -0.5 반미적중, -1 미적중"""
    m, s = pick["mkt"], pick["sel"]
    if m == "승무패":
        r = "h" if hs > as_ else ("a" if hs < as_ else "d")
        return 1 if r == s else -1
    if m == "핸디":
        line = pick["line"] if s == "h" else -pick["line"]
        gd = (hs - as_) if s == "h" else (as_ - hs)
        def one(l):
            v = gd + l
            return 1 if v > 1e-9 else (0 if abs(v) <= 1e-9 else -1)
        if abs(line * 4) % 2 == 1:
            return (one(line - 0.25) + one(line + 0.25)) / 2
        return one(line)
    if m == "언오버":
        tot = hs + as_; line = pick["line"]
        def one(l):
            v = (tot - l) if s == "over" else (l - tot)
            return 1 if v > 1e-9 else (0 if abs(v) <= 1e-9 else -1)
        if abs(line * 4) % 2 == 1:
            return (one(line - 0.25) + one(line + 0.25)) / 2
        return one(line)
    return None


def run(ms, R, absent_src, book, days=(-1, 0, 1, 2)):
    now = dt.datetime.now(dt.timezone.utc)
    picks = load(PICKS, {}) or {}
    dates = [kst_date(d) for d in days]
    by_date = {d: [] for d in dates}
    for m in ms:
        if m["comp"] not in MAIN:
            continue
        kd = parse_utc(m["date"]).astimezone(KST).strftime("%Y-%m-%d")
        if kd in by_date:
            by_date[kd].append(m)
    n_an = 0
    for d in dates:
        old = load(os.path.join(DATA, d + ".json"), {}) or {}
        old_g = {g["eid"]: g for g in old.get("games", [])}
        games = []
        for m in sorted(by_date[d], key=lambda m: (MAIN.index(m["comp"]), m["date"])):
            eid = m["id"]
            kick = parse_utc(m["date"])
            started = m["state"] in ("in", "post") or now >= kick
            pk = picks.get(eid)
            gfile = os.path.join(GDIR, eid + ".json")
            if not started and not (pk and pk.get("locked")):
                try:
                    an = MD.analyze(m, book, R, absent_src, now)
                    n_an += 1
                except Exception as e:
                    import traceback; traceback.print_exc()
                    print("분석 실패", eid, m["h"]["name"], m["a"]["name"], e)
                    an = None
                if an:
                    lu = an["lineup"]["h"]["confirmed"] and an["lineup"]["a"]["confirmed"]
                    lock = lu or (kick - now).total_seconds() <= 40 * 60
                    p = an["pick"]
                    new_al = an["story"]["aligned"]
                    old = pk or {}
                    if old.get("aligned") is not None and old["aligned"] != new_al:
                        al_prev, al_chg = old["aligned"], now_kst().strftime("%m-%d %H:%M")   # 그림 숫자가 바뀜
                    else:
                        al_prev, al_chg = old.get("al_prev"), old.get("al_chg")
                    picks[eid] = {"mkt": p["mkt"], "sel": p["sel"], "label": p["label"], "line": p.get("line"),
                                  "p": p["p"], "imp": p.get("imp"), "fin": p.get("fin"), "edge": p["edge"], "gap": p.get("gap"),
                                  "comp": m["comp"], "date": m["date"], "h": m["h"]["name"], "a": m["a"]["name"],
                                  "locked": bool(lock), "lineup": bool(lu), "at": now_kst().strftime("%m-%d %H:%M"),
                                  "has_odds": p.get("has_odds"), "aligned": new_al, "al_prev": al_prev, "al_chg": al_chg}
                    an["pick_state"] = {"locked": bool(lock), "lineup": bool(lu), "at": picks[eid]["at"], "al_prev": al_prev, "al_chg": al_chg}
                    save(gfile, {"eid": eid, "comp": m["comp"], "compKo": COMP_KO[m["comp"]], "kick": m["date"],
                                 "h": team_js(m["h"]), "a": team_js(m["a"]), "venue": m.get("venue"), "an": an,
                                 "updated": now_kst().strftime("%Y-%m-%d %H:%M")}, compact=True)
            elif started and pk and not pk.get("locked"):
                pk["locked"] = True; pk["late"] = True
                g = load(gfile)
                if g and g.get("an"):
                    g["an"]["pick_state"] = {"locked": True, "lineup": pk.get("lineup"), "at": pk.get("at")}
                    save(gfile, g, compact=True)
            pk = picks.get(eid)
            if pk and m["done"] and m.get("hs") is not None and pk.get("locked") and "res" not in pk:
                pk["res"] = settle(pk, m["hs"], m["as"]); pk["score"] = f"{m['hs']}-{m['as']}"
            games.append({
                "eid": eid, "comp": m["comp"], "compKo": COMP_KO[m["comp"]], "kick": m["date"],
                "state": m["state"], "detail": m.get("detail"), "done": m["done"],
                "score": {"h": m.get("hs"), "a": m.get("as")} if m.get("hs") is not None and m["state"] != "pre" else None,
                "h": team_js(m["h"]), "a": team_js(m["a"]),
                "pick": {k: pk.get(k) for k in ("mkt", "sel", "label", "line", "p", "imp", "fin", "edge", "gap", "locked", "lineup", "res", "at", "aligned", "al_prev", "al_chg")} if pk else None,
                "has": os.path.exists(gfile),
            })
        save(os.path.join(DATA, d + ".json"), {"date": d, "games": games, "updated": now_kst().strftime("%Y-%m-%d %H:%M")}, compact=True)
        print(d, "경기", len(games))
    # 지난 날짜 중 범위 밖 미채점 경기도 채점
    byid = {m["id"]: m for m in ms}
    for eid, pk in picks.items():
        m = byid.get(eid)
        if m and pk.get("locked") and "res" not in pk and m["done"] and m.get("hs") is not None:
            pk["res"] = settle(pk, m["hs"], m["as"]); pk["score"] = f"{m['hs']}-{m['as']}"
        if m and not pk.get("locked") and m["state"] in ("in", "post"):
            pk["locked"] = True; pk["late"] = True
    save(PICKS, picks)
    print("분석", n_an, "경기")
    return picks


def record(picks):
    """모델 성적: 전체·시장별·배당 대비 차이 구간별·대회별."""
    rows = [p for p in picks.values() if p.get("locked") and p.get("res") is not None]
    def agg(lst):
        n = len(lst)
        hit = sum(1 for p in lst if p["res"] > 0)
        half = sum(1 for p in lst if p["res"] in (0.5, -0.5))
        push = sum(1 for p in lst if p["res"] == 0)
        miss = sum(1 for p in lst if p["res"] < 0)
        dec = n - push
        return {"n": n, "hit": hit, "miss": miss, "push": push, "half": half,
                "rate": round(hit / dec, 3) if dec else None}
    out = {"all": agg(rows), "mkt": {}, "edge": {}, "comp": {}, "gap": {}, "lineup": {}}
    for k in ("승무패", "핸디", "언오버"):
        out["mkt"][k] = agg([p for p in rows if p["mkt"] == k])
    for lo, hi, lab in ((-1, 0.0, "0 이하"), (0.0, 0.03, "0~3%"), (0.03, 0.06, "3~6%"), (0.06, 0.10, "6~10%"), (0.10, 9, "10% 이상")):
        out["edge"][lab] = agg([p for p in rows if p.get("edge") is not None and lo < p["edge"] <= hi])
    out["fin"] = {}
    for lo, hi, lab in ((0, 0.55, "55% 미만"), (0.55, 0.6, "55~60%"), (0.6, 0.65, "60~65%"), (0.65, 0.7, "65~70%"), (0.7, 1.01, "70% 이상")):
        out["fin"][lab] = agg([p for p in rows if lo <= (p.get("fin") or p["p"]) < hi])
    for lo, hi, lab in ((-9, 0.25, "0.25골 미만"), (0.25, 0.5, "0.25~0.5골"), (0.5, 1.0, "0.5~1골"), (1.0, 99, "1골 이상")):
        out["gap"][lab] = agg([p for p in rows if p.get("gap") is not None and lo <= p["gap"] < hi])
    for c in MAIN:
        out["comp"][COMP_KO[c]] = agg([p for p in rows if p["comp"] == c])
    out["aligned"] = {f"{k}/5": agg([p for p in rows if min(p.get("aligned") or 0, 5) == k]) for k in (5, 4, 3, 2, 1, 0)}
    out["lineup"]["라인업 발표 후 고정"] = agg([p for p in rows if p.get("lineup")])
    out["lineup"]["라인업 전 고정"] = agg([p for p in rows if not p.get("lineup")])
    recent = sorted(rows, key=lambda p: p["date"], reverse=True)[:40]
    out["recent"] = [{"d": p["date"], "c": COMP_KO.get(p["comp"]), "m": f"{p['h']} - {p['a']}", "pick": p["label"],
                      "mkt": p["mkt"], "s": p.get("score"), "res": p["res"], "edge": p.get("edge"), "gap": p.get("gap"), "al": p.get("aligned")} for p in recent]
    out["backtest"] = load(os.path.join(MODEL, "backtest.json"))
    out["updated"] = now_kst().strftime("%Y-%m-%d %H:%M")
    save(os.path.join(DATA, "record.json"), out, compact=True)
    return out
