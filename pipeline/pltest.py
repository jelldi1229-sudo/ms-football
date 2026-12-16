"""플핸(+핸디) 첫 픽이 높은 확률로 나온 경기: 적중했을 때 보통 언더였는지, 그런 경기에서 언더를 걸면 어땠는지. 먼저 backtest.py."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import model as MD

CUT = "2026-11-05"
rows = [r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("hs") is not None]
tot = lambda r: r["hs"] + r["as"]


def ou_info(r):
    o = r.get("odds") or {}
    L = o.get("ou"); a, b = MD.am_to_p(o.get("over")), MD.am_to_p(o.get("under"))
    if L is None or not a or not b: return None
    s = a + b
    return L, b / s, 1 / b if b else None   # 라인, 배당이 본 언더 확률(덤 뺌), 언더 배당(소수)


def summ(name, X):
    if not X: print(f"  {name}: 없음"); return
    n = len(X)
    u25 = sum(tot(r) <= 2 for r in X) / n * 100
    oi = [(r, ou_info(r)) for r in X]; oi = [(r, q) for r, q in oi if q]
    ul = sum(tot(r) < q[0] for r, q in oi); exp = sum(q[1] for r, q in oi)
    roi = sum((q[2] - 1) if tot(r) < q[0] else (0 if tot(r) == q[0] else -1) for r, q in oi) / len(oi) * 100 if oi else 0
    print(f"  {name}: {n}경기 · 평균 {sum(map(tot, X))/n:.2f}골 · 2골 이하 {u25:.0f}% · 그 경기 언오버 라인 기준 언더 {ul/len(oi)*100:.0f}% (배당 예상 {exp/len(oi)*100:.0f}%) · 언더 걸었으면 수익률 {roi:+.1f}% ({len(oi)})")


print(f"전체 {len(rows)}경기 · 평균 {sum(map(tot, rows))/len(rows):.2f}골 · 2골 이하 {sum(tot(r)<=2 for r in rows)/len(rows)*100:.0f}%")
summ("전체 경기", rows)
PL = [r for r in rows if r["mkt"] == "핸디" and (r.get("line") or 0) > 0]
MI = [r for r in rows if r["mkt"] == "핸디" and (r.get("line") or 0) < 0]
print(f"\n플핸 첫 픽 {len(PL)}경기 (라인별 {sorted(set(r['line'] for r in PL))})")
for lo, hi in ((0, .6), (.6, .65), (.65, .7), (.7, 1.1), (.6, 1.1), (.65, 1.1)):
    X = [r for r in PL if lo <= r["fin"] < hi]
    if not X: continue
    print(f"\n[플핸 최종 확률 {lo*100:.0f}~{min(hi,1)*100:.0f}%] {len(X)}픽 · 적중 {sum(r['res']==1 for r in X)/len(X)*100:.0f}%")
    summ("모든 경기", X)
    summ("적중한 경기", [r for r in X if r["res"] == 1])
    summ("미적중", [r for r in X if r["res"] == -1])
    summ("앞 기간(~11-04)", [r for r in X if r["date"] < CUT]); summ("뒤 기간(11-05~)", [r for r in X if r["date"] >= CUT])
print("\n[비교: 마핸(−핸디) 첫 픽 60%+]")
X = [r for r in MI if r["fin"] >= .6]; summ("모든 경기", X); summ("적중한 경기", [r for r in X if r["res"] == 1])
