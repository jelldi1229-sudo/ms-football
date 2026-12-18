"""ESPN 언오버 배당 vs 화면 확률 (12-18): 확률 × 배당 > 1 이면 이득 표시를 넣으면 실제로 이득이었나."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cgtest import G as _G, rows, dec, matrix, ouMu, cut
from common import CACHE, load

def settle(T, L, side):
    """1 걸 때 받는 비율 계산용: 반환 (승률 부분 w, 무효 부분 v)"""
    if abs(L * 2 - round(L * 2)) > 1e-9:
        a = settle(T, L - 0.25, side); b = settle(T, L + 0.25, side)
        return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    if abs(L - round(L)) < 1e-9 and T == round(L):
        return (0, 1)
    win = T > L if side == "over" else T < L
    return (1 if win else 0, 0)

def pr_side(M, L, side):
    """화면 행렬에서 이길 확률·무효 확률"""
    w = v = 0
    for i, j, p in M:
        a, b = settle(i + j, L, side); w += p * a; v += p * b
    return w, v

out = []
for r in rows:
    lam = r.get("lam"); o = r.get("odds") or {}
    if not lam or lam.get("h") is None or o.get("ou") is None: continue
    do, du = dec(o.get("over")), dec(o.get("under"))
    if not do or not du: continue
    L = float(o["ou"]); po = (1 / do) / (1 / do + 1 / du)
    lh, la = float(lam["h"]), float(lam["a"]); mm = lh + la
    k = (0.2 * mm + 0.8 * ouMu(L, po)) / mm
    M = matrix(lh * k, la * k); Mr = matrix(lh, la)
    fins = {a["sel"]: a for a in r.get("alts") or [] if a["mkt"] == "언오버"}
    T = r["hs"] + r["as"]
    for side, od in (("over", do), ("under", du)):
        w, v = pr_side(M, L, side); wr, vr = pr_side(Mr, L, side)
        ev = w * od + v - 1; evr = wr * od + vr - 1
        a = fins.get(side); evf = None
        if a and a.get("fin") is not None and float(a.get("line") or L) == L:
            evf = a["fin"] * od + (1 - a["fin"]) * 0 - 1 if v < 1e-9 else None
        sw, sv = settle(T, L, side); prof = sw * od + sv - 1
        out.append(dict(ev=ev, evr=evr, evf=evf, prof=prof, win=sw, late=r["date"] >= cut, side=side, od=od))
print(f"후보 {len(out)}개 (경기 {len(out)//2})")

def show(nm, xs):
    if not xs: print(f"  {nm}: 0"); return
    n = len(xs); h = sum(x["win"] for x in xs) / n; roi = sum(x["prof"] for x in xs) / n
    e = [x for x in xs if not x["late"]]; l = [x for x in xs if x["late"]]
    f = lambda L: f"{sum(x['prof'] for x in L) / len(L) * 100:+.1f}%" if L else "-"
    print(f"  {nm}: {n}개 적중 {h*100:.1f}% 수익률 {roi*100:+.1f}% (앞 {f(e)} / 뒤 {f(l)}) 평균 배당 {sum(x['od'] for x in xs)/n:.2f}")

for key, nm in (("ev", "화면 확률(배당 80% 반영)"), ("evr", "모델 확률 그대로"), ("evf", "최종 확률(모델 50%+배당 50%)")):
    print(f"\n[{nm} × ESPN 배당]")
    for t in (0, 0.03, 0.05, 0.1):
        show(f"이득 {t*100:.0f}%+", [x for x in out if x[key] is not None and x[key] > t])
    show("손해 쪽", [x for x in out if x[key] is not None and x[key] <= 0])
    for s in ("over", "under"):
        show(f"  {s} 이득", [x for x in out if x[key] is not None and x[key] > 0 and x["side"] == s])
show("\n전체 후보(아무거나 다 걸면)", out)
