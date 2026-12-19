"""12-19 복기: 최종 확률의 모델 비중(지금 0.5)을 바꾸면 — 픽 성적과 확률 정확도. WT_CUP=1 이면 컵대회(2025-08~) 백테스트를 직접 돌림."""
import os, sys, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
CUP = os.environ.get("WT_CUP") == "1"
if CUP:
    os.environ["BT_CUPS"] = "1"
from common import CACHE, load
import build
if CUP:
    import backtest
    rows = backtest.main("2025-08-01")
    CUTS = [("지난 시즌", lambda d: d < "2026-07-01"), ("이번 시즌", lambda d: d >= "2026-07-01")]
else:
    rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
    CUTS = [("앞(~11-04)", lambda d: d < "2026-11-05"), ("뒤(11-05~)", lambda d: d >= "2026-11-05")]


def dec(am):
    try:
        am = float(am)
    except Exception:
        return None
    if not am:
        return None
    return 1 + (am / 100 if am > 0 else 100 / -am)


def odd_of(a, o):
    if a["mkt"] == "승무패":
        return dec(o.get(a["sel"]))
    if a["mkt"] == "핸디":
        return dec(o.get("hs" if a["sel"] == "h" else "as"))
    return dec(o.get("over" if a["sel"] == "over" else "under"))


for w in (0.0, 0.25, 0.5, 0.75, 1.0):
    out = {lab: [0, 0, 0.0, 0] for lab, _ in CUTS}; tot = [0, 0, 0.0, 0]; mix = {}
    for r in rows:
        o = r.get("odds") or {}
        pool = []
        for a in r.get("alts") or []:
            if a["sel"] == "d" or a.get("p") is None:
                continue
            od = odd_of(a, o)
            if not od:
                continue
            if a["mkt"] == "승무패" and od < 1.2:
                continue
            f = w * a["p"] + (1 - w) * a["imp"] if a.get("imp") is not None else a["p"]
            pool.append((f, a, od))
        if not pool:
            continue
        f, a, od = max(pool, key=lambda x: x[0])
        res = build.settle(a, r["hs"], r["as"])
        pr = {1: od - 1, 0.5: (od - 1) / 2, 0: 0, -0.5: -0.5, -1: -1}[res]
        mix[a["mkt"]] = mix.get(a["mkt"], 0) + 1
        for lab, c in CUTS:
            if c(r["date"]):
                x = out[lab]; x[0] += 1; x[1] += res > 0; x[2] += pr; x[3] += res < 0
        tot[0] += 1; tot[1] += res > 0; tot[2] += pr; tot[3] += res < 0
    f = lambda x: f"{x[0]}경기 {x[1]/max(x[1]+x[3],1)*100:.1f}% {x[2]/max(x[0],1)*100:+.1f}%"
    print(f"모델 비중 {w}: 전체 {f(tot)} | " + " | ".join(f"{lab} {f(out[lab])}" for lab, _ in CUTS) + f" | 종류 {mix}")

# 승무패 확률 정확도: 모델/배당/섞기
for lab, c in [("전체", lambda d: True)] + CUTS:
    s = {w: [] for w in (0, 0.25, 0.5, 0.75, 1)}
    for r in rows:
        if not c(r["date"]):
            continue
        x = {a["sel"]: a for a in r.get("alts") or [] if a["mkt"] == "승무패"}
        if not all(k in x and x[k].get("imp") is not None for k in "hda"):
            continue
        k = "h" if r["hs"] > r["as"] else ("d" if r["hs"] == r["as"] else "a")
        pm = [x[i]["p"] for i in "hda"]; t = sum(pm); pm = [v / t for v in pm]
        q = [x[i]["imp"] for i in "hda"]; t = sum(q); q = [v / t for v in q]
        for w in s:
            s[w].append(-math.log(max(1e-6, w * pm["hda".index(k)] + (1 - w) * q["hda".index(k)])))
    print(f"승무패 틀린 정도 [{lab}] " + " ".join(f"모델{int(w*100)}%:{sum(v)/max(len(v),1):.4f}" for w, v in s.items()) + f" ({len(s[0])}경기)")
