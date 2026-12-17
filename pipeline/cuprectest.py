"""컵대회에 리그 추천 기준을 대면 어떤지 (BT_CUPS=1 backtest 뒤). 추천 픽 성적·조합(사이트 방식) 성적, 앞/뒤 기간."""
import os, sys, itertools, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, ALL_COMP_KO, load
import build

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
cut = "2026-11-05"


def agg(l):
    n = len(l)
    if not n:
        return "    0"
    hit = sum(r["res"] > 0 for r in l); miss = sum(r["res"] < 0 for r in l)
    roi = lambda x: f"{sum(r['profit'] for r in x) / len(x) * 100:+6.1f}" if x else "     -"
    e = [r for r in l if r["date"] < cut]; la = [r for r in l if r["date"] >= cut]
    return f"{n:4d}경기 적중 {hit / max(hit + miss, 1) * 100:5.1f}% 수익률 {roi(l)}% (앞 {roi(e)} / 뒤 {roi(la)})"


rec = []
for r in rows:
    f = {"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "pro": r.get("pro") or []}
    r["rec"] = bool(r.get("od") and build.rec_ok(dict(f, first=f, cl=r.get("cl"), g4=r.get("g4"), lineup=True), r.get("comp")))
    if r["rec"]:
        rec.append(r)
print(f"컵대회 전체 {agg(rows)}")
print(f"추천 기준 통과 {agg(rec)}")
for c in sorted({r['comp'] for r in rows}):
    print(f"  {ALL_COMP_KO.get(c, c):10s} 전체 {agg([r for r in rows if r['comp'] == c])}\n  {'':10s} 추천 {agg([r for r in rec if r['comp'] == c])}")
for k in ("승무패", "핸디", "언오버"):
    print(f"  추천 {k} {agg([r for r in rec if r['mkt'] == k])}")
for lo, hi in ((0, .6), (.6, .65), (.65, .7), (.7, 1.01)):
    print(f"  추천 최종 확률 {lo:.2f}~{hi:.2f} {agg([r for r in rec if lo <= r['fin'] < hi])}")

# 조합 (사이트 방식: 같은 회차, 확률 높은 순 5개, 한 경기 2번까지, 두 경기 2.7+, 세 경기 3.0+)
FAC = lambda r: {1: r["od"], 0.5: (r["od"] + 1) / 2, 0: 1.0, -0.5: 0.5, -1: 0.0}[r["res"]]
days = {}
for r in rec:
    t = dt.datetime.fromisoformat(r["date"].replace("Z", "+00:00")) + dt.timedelta(hours=9 - 10 + 24)
    days.setdefault(t.strftime("%Y-%m-%d"), []).append(r)
out = {2: [], 3: []}
for d, v in days.items():
    for k, mn in ((2, 2.7), (3, 3.0)):
        cs = []
        for x in itertools.combinations(v, k):
            od = 1; pr = 1; ret = 1
            for L in x:
                od *= L["od"]; pr *= L["fin"]; ret *= FAC(L)
            if od >= mn:
                cs.append((pr, ret, od, [L["id"] for L in x], d))
        cs.sort(key=lambda c: -c[0]); used = {}; n = 0
        for c in cs:
            if any(used.get(i, 0) >= 2 for i in c[3]):
                continue
            for i in c[3]:
                used[i] = used.get(i, 0) + 1
            out[k].append(c); n += 1
            if n == 5:
                break
for k, l in out.items():
    if not l:
        print(f"조합 {k}경기: 0개"); continue
    hit = sum(c[1] > 1 for c in l)
    roi = lambda x: f"{(sum(c[1] for c in x) / len(x) - 1) * 100:+6.1f}" if x else "     -"
    e = [c for c in l if c[4] < "2026-11-06"]; la = [c for c in l if c[4] >= "2026-11-06"]
    print(f"조합 {k}경기: {len(l)}개 적중 {hit / len(l) * 100:.1f}% 수익률 {roi(l)}% (앞 {roi(e)} / 뒤 {roi(la)}) 평균 배당 {sum(c[2] for c in l) / len(l):.2f}, 회차 {len(days)}개")
