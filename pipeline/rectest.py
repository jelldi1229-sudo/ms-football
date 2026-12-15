"""지난 경기 시험 결과(cache/backtest_rows.json)에 지금 추천 기준(build.rec_ok)을 거의 그대로 대어 본다.
(라인업 뒤 바뀜 '패스'는 시험에서 알 수 없어 빼고 봄)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import build

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
rec = []
for r in rows:
    f = {"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "pro": r.get("pro") or []}
    p = dict(f, first=f, cl=r.get("cl"), g4=r.get("g4"), lineup=True)
    if build.rec_ok(p, r.get("comp")):
        rec.append(r)


def agg(lst):
    n = len(lst)
    if not n:
        return "0경기"
    hit = sum(1 for r in lst if r["res"] > 0); miss = sum(1 for r in lst if r["res"] < 0)
    return f"{n}경기 적중률 {hit/max(hit+miss,1)*100:.1f}% 수익률 {sum(r['profit'] for r in lst)/n*100:+.1f}%"


print("추천 기준 통과:", agg(rec))
for k in ("승무패", "핸디", "언오버"):
    print("  ", k, agg([r for r in rec if r["mkt"] == k]))

# 기간 나눠 보기 (우연인지 확인)
import model as MD
ms = {m["id"]: m for m in (load(os.path.join(CACHE, "matches.json"), []) or [])}
cut = "2026-11-05"
for lab, cond in (("앞 기간(~11-04)", lambda r: ms[r["id"]]["date"] < cut), ("뒤 기간(11-05~)", lambda r: ms[r["id"]]["date"] >= cut)):
    print(f"[{lab}] 전체 {agg([r for r in rows if cond(r)])} | 추천 기준 {agg([r for r in rec if cond(r)])}")
