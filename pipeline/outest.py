"""언오버: 모델과 배당이 크게 엇갈린 경기 (12-18 사용자: CSKA–툰 언더 3.5 미적중, 모델 오버 32% vs 배당 52%).
행마다 언오버 후보 둘(오버·언더)의 모델 p와 배당 imp 차이(모델−배당)로 나눠 적중률·수익률. 리그는 일반 백테스트, 컵은 OU_CUP=1이면 cuptest2 행."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import build

if os.environ.get("OU_CUP"):
    import cuptest2 as C
    rows = C.rows; cut = C.cut
else:
    rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []; cut = "2026-11-05"


def dec(am):
    if am in (None, 0):
        return None
    am = float(am)
    return 1 + (am / 100 if am > 0 else 100 / -am)


OU = []
for r in rows:
    o = r.get("odds") or {}
    for a in r.get("alts") or []:
        if a["mkt"] != "언오버" or a.get("imp") is None:
            continue
        od = dec(o.get(a["sel"]))
        if not od:
            continue
        res = build.settle(a, r["hs"], r["as"])
        main = r["mkt"] == "언오버" and r.get("sel") == a["sel"]
        OU.append(dict(sel=a["sel"], line=a.get("line"), gap=a["p"] - a["imp"], p=a["p"], imp=a["imp"], fin=a.get("fin"), od=od, res=res,
                       profit={1: od - 1, 0.5: (od - 1) / 2, 0: 0, -0.5: -0.5, -1: -1}[res], main=main, late=r["date"] >= cut,
                       goals=r["hs"] + r["as"], comp=r["comp"]))


def agg(l):
    n = len(l)
    if not n:
        return "    0"
    hit = sum(c["res"] > 0 for c in l); miss = sum(c["res"] < 0 for c in l)
    roi = lambda x: f"{sum(c['profit'] for c in x) / len(x) * 100:+6.1f}" if x else "     -"
    e = [c for c in l if not c["late"]]; la = [c for c in l if c["late"]]
    return f"{n:4d}개 적중 {hit / max(hit + miss, 1) * 100:5.1f}% 수익률 {roi(l)}% (앞 {roi(e)} / 뒤 {roi(la)}) 모델 {sum(c['p'] for c in l) / n * 100:.0f}% 배당 {sum(c['imp'] for c in l) / n * 100:.0f}%"


B = ((-1, -.15), (-.15, -.10), (-.10, -.05), (-.05, 0), (0, .05), (.05, .10), (.10, .15), (.15, 1))
lab = lambda a, b: f"{a * 100:+.0f}~{b * 100:+.0f}%p" if a > -1 and b < 1 else (f"{b * 100:+.0f}%p 미만" if a == -1 else f"{a * 100:+.0f}%p 이상")
for sel, nm in (("under", "언더"), ("over", "오버")):
    print(f"\n[{nm} 후보 전체, 모델−배당 차이별]")
    for a, b in B:
        print(f"  {lab(a, b):14s} {agg([c for c in OU if c['sel'] == sel and a <= c['gap'] < b])}")
print("\n[첫 픽이 언오버인 경우]")
for sel, nm in (("under", "언더"), ("over", "오버")):
    M = [c for c in OU if c["main"] and c["sel"] == sel]
    print(f"  {nm} 픽 전체  {agg(M)}")
    for a, b in ((0, .05), (.05, .10), (.10, .15), (.15, 1)):
        print(f"    차이 {lab(a, b):12s} {agg([c for c in M if a <= c['gap'] < b])}")
print("\n[모델이 언더를 배당보다 10%p+ 높게 본 경기에서 반대(오버)를 걸면]")
for th in (.10, .15, .20):
    U = [c for c in OU if c["sel"] == "under" and c["gap"] >= th]
    O = [c for c in OU if c["sel"] == "over" and c["gap"] <= -th]
    print(f"  {th * 100:.0f}%p+ 언더 {agg(U)}\n           오버 {agg(O)}")
print("\n[언더 첫 픽, 라인별]")
for ln in (1.5, 2.5, 3.5, 4.5):
    print(f"  {ln}", agg([c for c in OU if c["main"] and c["sel"] == "under" and c["line"] == ln]))
