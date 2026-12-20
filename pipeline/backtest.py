"""이번 시즌 끝난 경기로 모델 검증: 그 경기 직전까지의 데이터만으로 분석 → 픽 → 실제 결과·마감 배당으로 채점.
(라인업은 실제 선발 = '확정 라인업' 상태로 본다. 외부 결장 정보는 없음)
python3 pipeline/backtest.py [시작일 YYYY-MM-DD]"""
import os, sys, json, math, datetime as dt
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MODEL, MAIN, CUPS, COMP_KO, load, save, parse_utc
import model as MD
import build


def dec(am):
    if am in (None, 0):
        return None
    am = float(am)
    return 1 + (am / 100 if am > 0 else 100 / -am)


def _jd(an):
    """시험용(BT_GDIR): 분석 흐름 근거 — 그림별 쪽(s)과 언오버 근거(d, 참고 여부)"""
    if not os.environ.get("BT_GDIR"):
        return None
    try:
        import judge as JD
        J = JD.judge({"h": {"ko": "홈"}, "a": {"ko": "원정"}, "an": an}) or {}
        O = J.get("ou") or {}
        return {"f": [[round(f.get("s") or 0, 4), f.get("g"), round(f.get("o") or 0, 4), (f.get("t") or "")[:120]] for f in an.get("factors") or []],
                "ou": [[i["d"], 1 if i.get("ref") else 0, (i.get("t") or "")[:60]] for i in O.get("items") or []], "mT": O.get("mT")}
    except Exception as e:
        print("jd 실패", e)
        return None


def main(start="2026-09-20", end=None):
    ms = load(os.path.join(CACHE, "matches.json"))
    book = MD.Book(ms)
    t0 = dt.datetime.fromisoformat(start).replace(tzinfo=dt.timezone.utc)
    t1 = dt.datetime.fromisoformat(end).replace(tzinfo=dt.timezone.utc) if end else dt.datetime.now(dt.timezone.utc)
    SET = CUPS if os.environ.get("BT_CUPS") else MAIN   # 컵대회 시험 (cuprectest)
    games = [m for m in ms if m["comp"] in SET and m["done"] and m.get("hs") is not None and t0 <= parse_utc(m["date"]) < t1]
    rows = []; Rcache = {}
    ll_m = ll_k = 0.0; nll = 0
    for m in sorted(games, key=lambda m: m["date"]):
        s = MD.summ(m["id"])
        if not s or not (s.get("odds") or {}).get("h"):
            continue
        kick = parse_utc(m["date"])
        wk = (kick - dt.timedelta(hours=3)).date()
        if wk not in Rcache:
            Rcache.clear(); Rcache[wk] = MD.fit_ratings(ms, kick - dt.timedelta(hours=3))
        R = Rcache[wk]
        try:
            an = MD.analyze(m, book, R, {}, kick - dt.timedelta(hours=1))
        except Exception as e:
            print("실패", m["id"], e); continue
        p = an["pick"]; o = s["odds"]
        res = build.settle(p, m["hs"], m["as"])
        if p["mkt"] == "승무패":
            od = dec(o.get(p["sel"]))
        elif p["mkt"] == "핸디":
            od = dec(o.get("hs" if p["sel"] == "h" else "as"))
        else:
            od = dec(o.get("over" if p["sel"] == "over" else "under"))
        if od is None:
            continue
        profit = {1: od - 1, 0.5: (od - 1) / 2, 0: 0, -0.5: -0.5, -1: -1}[res]
        r = 0 if m["hs"] > m["as"] else (1 if m["hs"] == m["as"] else 2)
        pm = an["markets"]["x12"]["p"][r]; pk = (an["markets"]["x12"].get("imp") or [None] * 3)[r]
        if pk:
            ll_m += -math.log(max(pm, 1e-9)); ll_k += -math.log(max(pk, 1e-9)); nll += 1
        try:
            cl_ = build.close_gap(p, p); g4_ = build.goals4(an.get("lam"))
        except Exception:
            cl_ = g4_ = None
        rows.append({"id": m["id"], "dir": MD.direction(p), "od": od, "cl": cl_, "g4": g4_, "sel": p["sel"],
                     "date": m["date"], "hs": m["hs"], "as": m["as"], "bl": an.get("bl"), "mg": an.get("mg"), "db": an.get("db"),
                     "alts": p.get("alts"), "odds": o, "line": p.get("line"), "mkt": p["mkt"], "res": res, "profit": profit, "edge": p["edge"], "gap": p.get("gap"),
                     "comp": m["comp"], "aligned": an["story"]["aligned"], "p": p["p"], "fin": p.get("fin", p["p"]),
                     "pro": an["story"].get("groups") or [], "lam": an.get("lam"), "gdir": an.get("gdir"), "jd": _jd(an)})
    def agg(lst):
        n = len(lst)
        if not n:
            return "0"
        hit = sum(1 for r in lst if r["res"] > 0); miss = sum(1 for r in lst if r["res"] < 0)
        roi = sum(r["profit"] for r in lst) / n
        return f"{n}경기 적중 {hit} 미적중 {miss} 적중률 {hit/max(hit+miss,1)*100:.1f}% ROI {roi*100:+.1f}%"
    print("기간", start, "~", (end or "오늘"))
    print("전체", agg(rows))
    for k in ("승무패", "핸디", "언오버"):
        print(" ", k, agg([r for r in rows if r["mkt"] == k]))
    for lo, hi in ((0, 0.55), (0.55, 0.6), (0.6, 0.65), (0.65, 0.7), (0.7, 1.01)):
        print("  최종확률", lo, hi, agg([r for r in rows if lo <= r["fin"] < hi]))
    for a in range(0, 6):
        print("  같은 방향 갈래", a, agg([r for r in rows if r["aligned"] == a]))
    for c in MAIN:
        print("  ", COMP_KO[c], agg([r for r in rows if r["comp"] == c]))
    if nll:
        print(f"승무패 로그손실: 모델 {ll_m/nll:.4f} / 배당 {ll_k/nll:.4f} (n={nll})")
    save(os.path.join(CACHE, "backtest_rows.json"), rows, compact=True)
    def js(lst):
        n = len(lst); hit = sum(1 for r in lst if r["res"] > 0); miss = sum(1 for r in lst if r["res"] < 0)
        return {"n": n, "hit": hit, "miss": miss, "push": n - hit - miss, "rate": round(hit / max(hit + miss, 1), 3),
                "roi": round(sum(r["profit"] for r in lst) / max(n, 1), 3)}
    summary = {"from": start, "to": (end or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")), "all": js(rows),
               "mkt": {k: js([r for r in rows if r["mkt"] == k]) for k in ("승무패", "핸디", "언오버")},
               "fin": {lab: js([r for r in rows if lo <= r["fin"] < hi]) for lo, hi, lab in
                       ((0, 0.5, "50% 미만"), (0.5, 0.55, "50~55%"), (0.55, 0.6, "55~60%"), (0.6, 0.65, "60~65%"), (0.65, 0.7, "65~70%"), (0.7, 0.75, "70~75%"), (0.75, 1.01, "75% 이상"))},
               "comp": {COMP_KO[c]: js([r for r in rows if r["comp"] == c]) for c in MAIN},
               "aligned": {f"{k}/5": js([r for r in rows if min(r["aligned"], 5) == k]) for k in (5, 4, 3, 2, 1, 0)},
               "rec": {"two": js([r for r in rows if "상성" in r["pro"] and "흐름" in r["pro"]]),
                       "three": js([r for r in rows if "상성" in r["pro"] and "흐름" in r["pro"] and "일정" in r["pro"]]),
                       "rest": js([r for r in rows if not ("상성" in r["pro"] and "흐름" in r["pro"])])},
               "logloss": {"model": round(ll_m / max(nll, 1), 4), "market": round(ll_k / max(nll, 1), 4), "n": nll}}
    if not os.environ.get("BT_CUPS"):
        save(os.path.join(MODEL, "backtest.json"), summary)
    return rows


if __name__ == "__main__":
    main(*(sys.argv[1:3]))
