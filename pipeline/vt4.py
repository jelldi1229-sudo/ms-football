"""원래 추천 + 배당 1.7+ 추천을 합치면 (12-18). 겹침·한쪽만·합집합, 배당 구간."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import build

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
cut = "2026-11-05"


def rec(r):
    f = {"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "pro": r.get("pro") or []}
    return bool(r.get("od") and build.rec_ok(dict(f, first=f, cl=r.get("cl"), g4=r.get("g4"), lineup=True), r.get("comp")))


def val(r):
    return r["mkt"] == "핸디" and r.get("line") in (-0.5, -1, -1.0) and (r.get("od") or 0) >= 1.7 and r["comp"] not in ("aus.1", "eng.2")


def agg(l):
    n = len(l)
    if not n:
        return "    0"
    hit = sum(r["res"] > 0 for r in l); miss = sum(r["res"] < 0 for r in l)
    roi = lambda x: f"{sum(r['profit'] for r in x) / len(x) * 100:+6.1f}" if x else "     -"
    e = [r for r in l if r["date"] < cut]; la = [r for r in l if r["date"] >= cut]
    return f"{n:4d}경기 적중 {hit / max(hit + miss, 1) * 100:5.1f}% 수익률 {roi(l)}% (앞 {roi(e)} / 뒤 {roi(la)}) 배당 {sum(r['od'] for r in l) / n:.2f} 이익 {sum(r['profit'] for r in l):+.1f}"


A = [r for r in rows if rec(r)]; B = [r for r in rows if val(r)]
ids = lambda L: {r["id"] for r in L}
both = [r for r in A if r["id"] in ids(B)]
onlyA = [r for r in A if r["id"] not in ids(B)]
onlyB = [r for r in B if r["id"] not in ids(A)]
U = A + onlyB
print("원래 추천            ", agg(A))
print("배당 1.7+ 추천       ", agg(B))
print("둘 다(겹침)          ", agg(both))
print("원래 추천에만        ", agg(onlyA))
print("1.7+ 에만            ", agg(onlyB))
print("합치기(둘 중 하나)   ", agg(U))
print("\n[합친 것 배당별]")
for lo, hi in ((1.0, 1.4), (1.4, 1.55), (1.55, 1.7), (1.7, 1.85), (1.85, 2.0), (2.0, 9)):
    print(f"  {lo:.2f}~{hi:.2f}", agg([r for r in U if lo <= r["od"] < hi]))
print("\n[원래 추천에서 1.55~1.70 빼고 + 1.7+ 칸]")
X = [r for r in A if not (1.55 <= r["od"] < 1.7)] + onlyB
print("  ", agg(X))
print("[원래 추천 1.55 미만 + 1.7+ 칸만]")
Y = [r for r in A if r["od"] < 1.55] + [r for r in B]
seen = set(); Y2 = []
for r in Y:
    if r["id"] not in seen:
        seen.add(r["id"]); Y2.append(r)
print("  ", agg(Y2))
