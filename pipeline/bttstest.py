"""12-20 양팀 득점 확률 확인 (run-test 에 bttstest, 백테스트 행의 lam·배당 사용)"""
import os, sys, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import judge as JD

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
CUT = "2026-11-05"


def am(a):
    try:
        a = float(a); return 100 / (a + 100) if a > 0 else -a / (-a + 100)
    except Exception:
        return None


R = []
for r in rows:
    lam = r.get("lam"); o = r.get("odds") or {}
    if not lam:
        continue
    lh, la = float(lam["h"]), float(lam["a"])
    pm = (1 - math.exp(-lh)) * (1 - math.exp(-la))
    pa = None
    io, iu = am(o.get("over")), am(o.get("under"))
    if io and iu and o.get("ou") is not None:
        mk = JD.ou_total(float(o["ou"]), io / (io + iu))
        k = (0.2 * (lh + la) + 0.8 * mk) / (lh + la)
        pa = (1 - math.exp(-lh * k)) * (1 - math.exp(-la * k))
    R.append((pm, pa, 1 if r["hs"] > 0 and r["as"] > 0 else 0, r["date"]))


def show(lab, i, xs):
    xs = [x for x in xs if x[i] is not None]; n = len(xs)
    ac = sum(x[2] for x in xs) / n
    ll = -sum(math.log(x[i] if x[2] else 1 - x[i]) for x in xs) / n
    llb = -(ac * math.log(ac) + (1 - ac) * math.log(1 - ac))
    hit = sum(1 for x in xs if (x[i] >= 0.5) == (x[2] == 1))
    print(f"{lab}: {n}경기 예상 {sum(x[i] for x in xs)/n*100:.1f}% 실제 {ac*100:.1f}% 틀린정도 {ll:.4f} (평균만 {llb:.4f}) 50%로 예/아니오 {hit/n*100:.1f}%")
    for lo, hi in ((0, .4), (.4, .45), (.45, .5), (.5, .55), (.55, .6), (.6, .65), (.65, 1)):
        ys = [x for x in xs if lo <= x[i] < hi]
        if ys:
            e = [y for y in ys if y[3] < CUT]; l = [y for y in ys if y[3] >= CUT]
            f = lambda z: f"{sum(y[2] for y in z)/len(z)*100:.0f}%" if z else "-"
            print(f"   {lo:.2f}~{hi:.2f}: {len(ys)}경기 예상 {sum(y[i] for y in ys)/len(ys)*100:.0f}% 실제 {f(ys)} (앞 {f(e)} / 뒤 {f(l)})")


show("모델 그대로", 0, R)
show("화면(언오버 배당 반영)", 1, R)
