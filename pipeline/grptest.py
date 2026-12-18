"""추천 픽을 같은 쪽 그림 개수·묶음별로 (12-18 사용자: 그림 2개(상성+흐름)만 있어도 추천에 들어오는데 적중률은?)"""
import os, sys
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import build

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
cut = "2026-11-05"
R = []
for r in rows:
    f = {"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "pro": r.get("pro") or []}
    if r.get("od") and build.rec_ok(dict(f, first=f, cl=r.get("cl"), g4=r.get("g4"), lineup=True), r.get("comp")):
        R.append(r)


def agg(l):
    n = len(l)
    if not n:
        return "    0"
    hit = sum(r["res"] > 0 for r in l); miss = sum(r["res"] < 0 for r in l)
    roi = lambda x: f"{sum(r['profit'] for r in x) / len(x) * 100:+6.1f}" if x else "     -"
    e = [r for r in l if r["date"] < cut]; la = [r for r in l if r["date"] >= cut]
    return f"{n:4d}경기 적중 {hit / max(hit + miss, 1) * 100:5.1f}% 수익률 {roi(l)}% (앞 {roi(e)} / 뒤 {roi(la)}) 배당 {sum(r['od'] for r in l) / n:.2f} 확률 {sum(r['fin'] for r in l) / n * 100:.1f}%"


print("추천 기준 전체", agg(R))
print("\n[같은 쪽 그림 개수]")
for k in range(2, 6):
    print(f"  {k}개", agg([r for r in R if len(r["pro"]) == k]))
print("  3개 이상", agg([r for r in R if len(r["pro"]) >= 3]))
print("  4개 이상", agg([r for r in R if len(r["pro"]) >= 4]))
print("\n[2개짜리 묶음]")
for g, c in Counter(tuple(sorted(r["pro"])) for r in R if len(r["pro"]) == 2).most_common():
    print(f"  {'+'.join(g):12s}", agg([r for r in R if tuple(sorted(r['pro'])) == g]))
print("\n[3개짜리 묶음]")
for g, c in Counter(tuple(sorted(r["pro"])) for r in R if len(r["pro"]) == 3).most_common():
    print(f"  {'+'.join(g):18s}", agg([r for r in R if tuple(sorted(r['pro'])) == g]))
print("\n[2개짜리 종류별]")
for k in ("승무패", "핸디", "언오버"):
    print(f"  {k}", agg([r for r in R if len(r["pro"]) == 2 and r["mkt"] == k]), "| 3개+", agg([r for r in R if len(r["pro"]) >= 3 and r["mkt"] == k]))
print("\n[2개짜리 최종 확률별]")
for lo, hi in ((0, .6), (.6, .65), (.65, .7), (.7, 1.01)):
    print(f"  {lo:.2f}~{hi:.2f}", agg([r for r in R if len(r["pro"]) == 2 and lo <= r["fin"] < hi]), "| 3개+", agg([r for r in R if len(r["pro"]) >= 3 and lo <= r["fin"] < hi]))
print("\n[참고: aligned(라인업·홈원정 포함 같은 방향 수) 별]")
for k in range(0, 6):
    print(f"  {k}", agg([r for r in R if min(r['aligned'], 5) == k]))
