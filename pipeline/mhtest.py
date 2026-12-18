"""12-19 승무패 '승' 첫 픽이 나왔을 때 마핸(같은 팀 핸디 −1, −1.5 등)으로 가는 게 나은지 (사용자 요청: 일반승은 배당 메리트가 없음).
ESPN 배당은 핸디 주 라인 하나뿐 → 승 픽 경기에서 그 팀 쪽 주 라인이 마이너스(−0.75 이하)인 경기만 비교 가능."""
import os, sys, math
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import build
rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
cut = "2026-11-05"
def dec(a):
    try: a = float(a)
    except Exception: return None
    if not a: return None
    return 1 + (a / 100 if a > 0 else 100 / -a)
def prof(res, od):
    return {1: od - 1, 0.5: (od - 1) / 2, 0: 0, -0.5: -0.5, -1: -1}[res]
def pois(l, k): return math.exp(-l) * l ** k / math.factorial(k)
def margin_p(lh, la, side):
    P = {}
    for i in range(11):
        for j in range(11):
            gd = (i - j) if side == "h" else (j - i)
            P[gd] = P.get(gd, 0) + pois(lh, i) * pois(la, j)
    return P
def show(name, L):
    if not L: print(f"  {name}: 0"); return
    n = len(L); hit = sum(x[0] > 0 for x in L); miss = sum(x[0] < 0 for x in L); push = n - hit - miss
    e = [x for x in L if not x[2]]; l = [x for x in L if x[2]]
    roi = lambda q: f"{sum(x[1] for x in q)/len(q)*100:+.1f}" if q else "-"
    print(f"  {name}: {n}경기 적중 {hit} 적특·반 {push} 미적중 {miss} ({hit/max(1,hit+miss)*100:.1f}%) 수익 {roi(L)}% (앞 {roi(e)} / 뒤 {roi(l)}) 평균 배당 {sum(x[3] for x in L)/n:.2f}")
W = []
for r in rows:
    if r["mkt"] != "승무패" or r["sel"] not in ("h", "a"): continue
    o = r.get("odds") or {}; s = r["sel"]
    line = o.get("spread")
    if line is None: continue
    sl = line if s == "h" else -line           # 그 팀 쪽 핸디 라인
    od_ah = dec(o.get("hs" if s == "h" else "as"))
    if not od_ah: continue
    W.append((r, sl, od_ah))
print("승 첫 픽 + 배당 있는 핸디 라인:", len(W))
byl = defaultdict(int)
for r, sl, _ in W: byl[sl] += 1
print("  그 팀 쪽 주 라인 분포:", dict(sorted(byl.items())))
M = [(r, sl, od) for r, sl, od in W if sl <= -0.75]
if __name__ == "__main__":
    print("\n[그 팀 쪽 주 라인이 −0.75 이하(마핸)인 승 픽", len(M), "경기]")
    def base(r): return (r["res"], r["profit"], r["date"] >= cut, r["od"])
    def ah(r, sl, od):
        res = build.settle({"mkt": "핸디", "sel": r["sel"], "line": sl if r["sel"] == "h" else -sl}, r["hs"], r["as"])
        return (res, prof(res, od), r["date"] >= cut, od)
    show("그대로 승", [base(r) for r, sl, od in M])
    show("마핸으로", [ah(r, sl, od) for r, sl, od in M])
    for lv in (-1.0, -1.25, -1.5, -1.75, -2.0):
        S = [(r, sl, od) for r, sl, od in M if abs(sl - lv) < 1e-6]
        if S:
            print(f" 라인 {lv}:"); show("  그대로 승", [base(r) for r, sl, od in S]); show("  마핸", [ah(r, sl, od) for r, sl, od in S])
    print("\n[승 픽 최종 확률별]")
    for lo, hi in ((0.5, 0.6), (0.6, 0.65), (0.65, 0.7), (0.7, 0.75), (0.75, 1)):
        S = [(r, sl, od) for r, sl, od in M if lo <= r["fin"] < hi]
        print(f" {int(lo*100)}~{int(hi*100)}%:"); show("  그대로 승", [base(r) for r, sl, od in S]); show("  마핸", [ah(r, sl, od) for r, sl, od in S])
    print("\n[모델이 본 '2골 차 이상 승' 확률별 (모델 기대 득점 기준)]")
    for lo, hi in ((0, 0.3), (0.3, 0.35), (0.35, 0.4), (0.4, 0.45), (0.45, 0.5), (0.5, 1)):
        S = []
        for r, sl, od in M:
            lam = r.get("lam")
            if not lam: continue
            P = margin_p(lam["h"], lam["a"], r["sel"])
            p2 = sum(v for k, v in P.items() if k >= 2)
            if lo <= p2 < hi: S.append((r, sl, od))
        if S:
            print(f" 2골+ 승 {int(lo*100)}~{int(hi*100)}%:"); show("  그대로 승", [base(r) for r, sl, od in S]); show("  마핸", [ah(r, sl, od) for r, sl, od in S])
    print("\n[마핸 쪽 최종 확률(모델+배당 반반, 핸디 후보) 기준으로 바꾸기]")
    for th in (0.45, 0.5, 0.55, 0.6):
        S_b, S_a = [], []
        for r, sl, od in M:
            alt = next((a for a in (r.get("alts") or []) if a["mkt"] == "핸디" and a["sel"] == r["sel"]), None)
            if not alt: continue
            if alt["fin"] >= th:
                S_b.append(base(r)); S_a.append(ah(r, sl, od))
        print(f" 마핸 최종 {int(th*100)}%+:"); show("  그대로 승", S_b); show("  마핸", S_a)
    print("\n[추천 기준 통과한 승 픽만]")
    R_ = [(r, sl, od) for r, sl, od in M if build.rec_ok(dict(mkt=r["mkt"], sel=r["sel"], fin=r["fin"], p=r["p"], pro=r.get("pro") or [], od=r["od"], first={"mkt": r["mkt"], "sel": r["sel"], "fin": r["fin"], "pro": r.get("pro") or [], "od": r["od"]}, lineup=True), r.get("comp"))]
    show("그대로 승", [base(r) for r, sl, od in R_]); show("마핸", [ah(r, sl, od) for r, sl, od in R_])

