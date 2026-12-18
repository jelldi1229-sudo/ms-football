"""'배당 1.7+ 추천'(첫 픽 핸디, 홈 기준 라인 −0.5·−1, 배당 1.7+, A리그·챔피언십 빼고)을 그림 개수·묶음별로 (12-18)."""
import os, sys
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import build

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
cut = "2026-11-05"
V = [r for r in rows if r["mkt"] == "핸디" and r.get("line") in (-0.5, -0.75, -1, -1.0) and (r.get("od") or 0) >= 1.6
     and r["comp"] not in ("aus.1", "eng.2")]


def agg(l):
    n = len(l)
    if not n:
        return "    0"
    hit = sum(r["res"] > 0 for r in l); miss = sum(r["res"] < 0 for r in l)
    roi = lambda x: f"{sum(r['profit'] for r in x) / len(x) * 100:+6.1f}" if x else "     -"
    e = [r for r in l if r["date"] < cut]; la = [r for r in l if r["date"] >= cut]
    return f"{n:4d}경기 적중 {hit / max(hit + miss, 1) * 100:5.1f}% 수익률 {roi(l)}% (앞 {roi(e)} / 뒤 {roi(la)}) 배당 {sum(r['od'] for r in l) / n:.2f}"


for lo in (1.6, 1.7):
    S = [r for r in V if r["od"] >= lo]
    print(f"\n===== 배당 {lo}+ 전체", agg(S))
    print("[그림 개수(aligned)]")
    for k in range(0, 6):
        print(f"  {k}개", agg([r for r in S if min(r['aligned'], 5) == k]))
    print("  0~2개", agg([r for r in S if r["aligned"] <= 2]), "\n  3개+ ", agg([r for r in S if r["aligned"] >= 3]), "\n  4개+ ", agg([r for r in S if r["aligned"] >= 4]))
    print("[그림 종류 있음/없음]")
    for g in ("상성", "흐름", "일정", "홈·원정", "라인업"):
        print(f"  {g:5s} 있음", agg([r for r in S if g in (r.get('pro') or [])]), "| 없음", agg([r for r in S if g not in (r.get('pro') or [])]))
    print("  상성+(흐름 또는 일정)", agg([r for r in S if "상성" in r["pro"] and ("흐름" in r["pro"] or "일정" in r["pro"])]))
    print("  추천 기준 통과      ", agg([r for r in S if build.rec_ok(dict({"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "pro": r.get("pro") or []}, first={"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "pro": r.get("pro") or []}, cl=r.get("cl"), g4=r.get("g4"), lineup=True), r.get("comp"))]))
    print("[최종 확률]")
    for a, b in ((0, .55), (.55, .6), (.6, 1.01)):
        print(f"  {a:.2f}~{b:.2f}", agg([r for r in S if a <= r["fin"] < b]))
    print("[홈 −0.5·−1 / 원정 +0.5·+1 × 그림 3개+]")
    for sel, nm in (("h", "홈"), ("a", "원정")):
        print(f"  {nm} 0~2개", agg([r for r in S if r['sel'] == sel and r['aligned'] <= 2]), f"| 3개+", agg([r for r in S if r['sel'] == sel and r['aligned'] >= 3]))
