"""지금 모델로 리그별·핸디 라인별 성적 (backtest 뒤). rectest와 같은 추천 기준."""
import os, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load, COMP_KO
import build

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
ms = {m["id"]: m for m in (load(os.path.join(CACHE, "matches.json"), []) or [])}
cut = "2026-11-05"
for r in rows:
    f = {"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "pro": r.get("pro") or []}
    r["rec"] = build.rec_ok(dict(f, first=f, cl=r.get("cl"), g4=r.get("g4"), lineup=True), r.get("comp"))
    r["late"] = ms[r["id"]]["date"] >= cut
def agg(l):
    n = len(l)
    if not n: return "   0"
    hit = sum(r["res"] > 0 for r in l); miss = sum(r["res"] < 0 for r in l)
    return f"{n:4d}경기 {hit/max(hit+miss,1)*100:5.1f}% {sum(r['profit'] for r in l)/n*100:+6.1f}%"
def roi(l): return f"{sum(r['profit'] for r in l)/len(l)*100:+.1f}" if l else "  -"
print("[리그별]  전체 픽 | 추천 기준 (앞 기간 수익률 / 뒤 기간 수익률)")
by = defaultdict(list)
for r in rows: by[r.get("comp")].append(r)
for c, l in sorted(by.items(), key=lambda x: -len(x[1])):
    rc = [r for r in l if r["rec"]]
    print(f"  {COMP_KO.get(c, c):8s} 전체 {agg(l)} | 추천 {agg(rc)} (앞 {roi([r for r in rc if not r['late']])} / 뒤 {roi([r for r in rc if r['late']])})")
print("\n[핸디 라인별] (라인 = 우리 픽 쪽 핸디)")
H = [r for r in rows if r["mkt"] == "핸디" and r.get("line") is not None]
for name, cond in (("−2.5 이하", lambda x: x <= -2.25), ("−2", lambda x: -2.25 < x <= -1.75), ("−1.5", lambda x: -1.75 < x <= -1.25), ("−1", lambda x: -1.25 < x <= -0.75),
                   ("−0.5", lambda x: -0.75 < x <= -0.25), ("0", lambda x: -0.25 < x < 0.25), ("+0.5", lambda x: 0.25 <= x < 0.75), ("+1", lambda x: 0.75 <= x < 1.25),
                   ("+1.5", lambda x: 1.25 <= x < 1.75), ("+2 이상", lambda x: x >= 1.75)):
    l = [r for r in H if cond(r["line"])]; rc = [r for r in l if r["rec"]]
    if l: print(f"  {name:7s} 전체 {agg(l)} (앞 {roi([r for r in l if not r['late']])} / 뒤 {roi([r for r in l if r['late']])}) | 추천 {agg(rc)} (앞 {roi([r for r in rc if not r['late']])} / 뒤 {roi([r for r in rc if r['late']])})")
print("\n[언오버 라인별]")
O = [r for r in rows if r["mkt"] == "언오버"]
for L in sorted({r.get("line") for r in O if r.get("line") is not None}):
    for sel in ("over", "under"):
        l = [r for r in O if r.get("line") == L and r.get("sel") == sel]
        if len(l) >= 15: print(f"  {sel} {L}: 전체 {agg(l)} (앞 {roi([r for r in l if not r['late']])} / 뒤 {roi([r for r in l if r['late']])}) | 추천 {agg([r for r in l if r['rec']])}")
print("\n[승무패 선택별]")
for sel in ("home", "draw", "away", "h", "d", "a"):
    l = [r for r in rows if r["mkt"] == "승무패" and r.get("sel") == sel]
    if l: print(f"  {sel}: 전체 {agg(l)} | 추천 {agg([r for r in l if r['rec']])}")
