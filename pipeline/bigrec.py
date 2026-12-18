"""12-18 큰 구단 승(최종 50~70%)을 추천에 더하면? 지금 추천(원래+1.7+)과 합쳐 봄."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, NOSTAT, load
import build
from mktest import big, dec
from bigpick import isrec, agg, prof, rows, ms

base, extra = [], []
for r in rows:
    m = ms.get(r["id"])
    if not m or r.get("od") is None: continue
    d = m["date"]
    if isrec(r): base.append((r["id"], r["res"], r["profit"], d))
    if r.get("comp") in NOSTAT or r.get("comp") in build.REC_SKIP: continue
    hb, ab = big(m["h"]["name"]), big(m["a"]["name"])
    if hb == ab: continue
    bs = "h" if hb else "a"; o = r.get("odds") or {}
    for a in r.get("alts") or []:
        if a["mkt"] == "승무패" and a["sel"] == bs and a.get("fin") is not None and .5 <= a["fin"] < .7:
            od = dec(o.get(bs))
            if od:
                res = 1 if (r["hs"] > r["as"] if bs == "h" else r["hs"] < r["as"]) else -1
                extra.append((r["id"], res, prof(res, od), d, od))
bid = {x[0] for x in base}
new = [x for x in extra if x[0] not in bid]
print("지금 추천:", agg([x[1:] for x in base]))
print("큰 구단 승 50~70% 전체:", agg([x[1:4] for x in extra]), "평균 배당", round(sum(x[4] for x in extra) / max(len(extra), 1), 2))
print("  그중 지금 추천에 없는 경기:", agg([x[1:4] for x in new]))
print("  그중 지금 추천에 있는 경기:", agg([x[1:4] for x in extra if x[0] in bid]))
print("합치면(같은 경기는 원래 추천 픽):", agg([x[1:] for x in base] + [x[1:4] for x in new]))
for lo, hi in ((.5, .6), (.6, .7)):
    print(f"  새로 들어오는 것 중 {lo*100:.0f}~{hi*100:.0f}%:", agg([x[1:4] for x in new if True]))
    break

print("\n[배당 구간별]")
for lo, hi in ((1.0, 1.4), (1.4, 1.55), (1.55, 1.7), (1.7, 2.0), (2.0, 9)):
    print(f"  {lo}~{hi}: 전체 {agg([x[1:4] for x in extra if lo <= x[4] < hi])} | 추천에 없던 것 {agg([x[1:4] for x in new if lo <= x[4] < hi])}")
