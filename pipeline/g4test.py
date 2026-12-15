"""점수 시나리오의 '4골 이상' 확률이 실제와 맞는지 시험 (사이트에는 쓰지 않음). 먼저 python3 pipeline/backtest.py 를 돌릴 것."""
import os, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import model as MD
import build

CUT = "2026-11-05"


def main():
    rows = [r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("g4") is not None and r.get("hs") is not None]
    print(f"경기 {len(rows)} · 실제 4골 이상 {sum(r['hs'] + r['as'] >= 4 for r in rows) / len(rows) * 100:.1f}% · 모델 평균 {sum(r['g4'] for r in rows) / len(rows) * 100:.1f}%")
    cuts = [0, .15, .20, .25, .30, .33, .38, .45, 1.01]
    print("\n[모델이 본 4골+ 확률 구간 → 실제 4골+ 비율] (앞 기간 ~11-04 / 뒤 기간 11-05~)")
    for lo, hi in zip(cuts, cuts[1:]):
        L = [r for r in rows if lo <= r["g4"] < hi]
        if not L: continue
        f = lambda X: f"{sum(r['hs'] + r['as'] >= 4 for r in X) / len(X) * 100:.1f}% ({len(X)})" if X else "-"
        a = [r for r in L if r["date"] < CUT]; b = [r for r in L if r["date"] >= CUT]
        print(f"  {lo*100:.0f}~{min(hi,1)*100:.0f}%: {len(L)}경기 | 모델 평균 {sum(r['g4'] for r in L)/len(L)*100:.1f}% | 실제 {f(L)} | 앞 {f(a)} | 뒤 {f(b)}")

    # 배당과 비교: 언오버 라인이 3.5인 경기에서 배당이 본 오버 확률
    print("\n[언오버 라인 3.5 경기: 배당이 본 4골+ vs 모델 vs 실제]")
    B = defaultdict(lambda: [0, 0.0, 0.0, 0])
    for r in rows:
        o = r.get("odds") or {}
        if o.get("ou") != 3.5: continue
        a, b = MD.am_to_p(o.get("over")), MD.am_to_p(o.get("under"))
        if not (a and b): continue
        pm = a / (a + b)
        lab = "모델이 배당보다 5%p+ 높게" if r["g4"] - pm >= .05 else ("모델이 배당보다 5%p+ 낮게" if r["g4"] - pm <= -.05 else "비슷")
        for k in ("전체", lab):
            v = B[k]; v[0] += 1; v[1] += pm; v[2] += r["g4"]; v[3] += r["hs"] + r["as"] >= 4
    for k, (n, pm, g, hit) in B.items():
        print(f"  {k}: {n}경기 | 배당 {pm/n*100:.1f}% | 모델 {g/n*100:.1f}% | 실제 {hit/n*100:.1f}%")

    # 언더 픽: 4골+ 확률별 적중 (언더 주의 기준 33%)
    print("\n[언더 픽: 4골+ 확률별 성적]")
    for lo, hi in ((0, .25), (.25, .30), (.30, .33), (.33, .38), (.38, 1.01)):
        L = [r for r in rows if r.get("mkt") == "언오버" and r.get("sel") == "under" and lo <= r["g4"] < hi]
        res = [build.settle(r, r["hs"], r["as"]) for r in L]
        res = [x for x in res if x is not None]
        if res:
            print(f"  {lo*100:.0f}~{min(hi,1)*100:.0f}%: {len(res)}경기 적중 {sum(x > 0 for x in res)/max(sum(x != 0 for x in res),1)*100:.1f}%")
    print("\n[오버 픽: 4골+ 확률별 성적]")
    for lo, hi in ((0, .30), (.30, .38), (.38, .45), (.45, 1.01)):
        L = [r for r in rows if r.get("mkt") == "언오버" and r.get("sel") == "over" and lo <= r["g4"] < hi]
        res = [x for x in (build.settle(r, r["hs"], r["as"]) for r in L) if x is not None]
        if res:
            print(f"  {lo*100:.0f}~{min(hi,1)*100:.0f}%: {len(res)}경기 적중 {sum(x > 0 for x in res)/max(sum(x != 0 for x in res),1)*100:.1f}%")


if __name__ == "__main__":
    main()
