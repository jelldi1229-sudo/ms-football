"""12-19 그림 4/5가 왜 안 맞나 (backtest 뒤, 지금 모델)."""
import os, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load, COMP_KO
rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
cut = "2026-11-05"
G = ["상성", "흐름", "일정", "홈·원정", "라인업"]
def agg(l):
    n = len(l)
    if not n: return "   0"
    hit = sum(r["res"] > 0 for r in l); miss = sum(r["res"] < 0 for r in l)
    pe = sum(r["fin"] for r in l) / n
    late = [r for r in l if r["date"] >= cut]; early = [r for r in l if r["date"] < cut]
    roi = lambda x: f"{sum(r['profit'] for r in x)/len(x)*100:+.1f}" if x else "-"
    return f"{n:4d}경기 {hit/max(hit+miss,1)*100:5.1f}% (예상 {pe*100:4.1f}%) 수익 {sum(r['profit'] for r in l)/n*100:+6.1f}% (앞 {roi(early)} / 뒤 {roi(late)}) 배당 {sum(r['od'] for r in l)/n:.2f}"
A = defaultdict(list)
for r in rows: A[min(r["aligned"], 5)].append(r)
print("[그림 개수별]")
for a in (5, 4, 3, 2, 1, 0): print(f"  {a}/5", agg(A[a]))
print("\n[4/5: 빠진 그림별]")
for g in G: print(f"  {g} 빠짐", agg([r for r in A[4] if g not in r["pro"]]))
print("\n[종류별]  5/5 | 4/5 | 3/5")
for mk in ("승무패", "핸디", "언오버"):
    for a in (5, 4, 3): print(f"  {mk} {a}/5", agg([r for r in A[a] if r["mkt"] == mk]))
print("\n[최종 확률별]")
for lo, hi in ((0.5, 0.55), (0.55, 0.6), (0.6, 0.65), (0.65, 0.7), (0.7, 1)):
    for a in (5, 4, 3): print(f"  {int(lo*100)}~{int(hi*100)}% {a}/5", agg([r for r in A[a] if lo <= r["fin"] < hi]))
print("\n[모델−배당 차이별]")
for lo, hi in ((-1, 0.0), (0.0, 0.04), (0.04, 0.08), (0.08, 0.15), (0.15, 1)):
    for a in (5, 4, 3): print(f"  {lo:+.2f}~{hi:+.2f} {a}/5", agg([r for r in A[a] if lo <= (r.get("edge") or 0) < hi]))
print("\n[배당별]")
for lo, hi in ((1, 1.45), (1.45, 1.6), (1.6, 1.75), (1.75, 1.9), (1.9, 9)):
    for a in (5, 4, 3): print(f"  {lo}~{hi} {a}/5", agg([r for r in A[a] if lo <= r["od"] < hi]))
print("\n[픽 쪽: 홈/원정/언오버]")
for s in ("h", "a", "over", "under"):
    for a in (5, 4, 3): print(f"  {s} {a}/5", agg([r for r in A[a] if r["sel"] == s]))
print("\n[리그별 4/5]")
by = defaultdict(list)
for r in A[4]: by[r["comp"]].append(r)
for c, l in sorted(by.items(), key=lambda x: -len(x[1])): print(f"  {COMP_KO.get(c, c):8s}", agg(l))
print("\n[그림 세기: 4/5의 그림별 기대 득점 변화 mg 합 (픽 쪽 유리한 정도)]")
def strength(r):
    mg = r.get("mg") or {}
    s = 0.0
    for k, v in mg.items():
        try: s += abs(float(v[0]) - float(v[1])) if isinstance(v, (list, tuple)) else abs(float(v))
        except Exception: pass
    return s
for a in (5, 4, 3):
    l = sorted(A[a], key=strength); h = len(l) // 2
    if l: print(f"  {a}/5 약한 절반", agg(l[:h])); print(f"  {a}/5 센 절반", agg(l[h:]))
print("\n[예: mg 모양]", (A[4][0].get("mg") if A[4] else None))
