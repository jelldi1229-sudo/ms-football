"""점수 시나리오 '골 수'를 배당(언오버)과 섞으면 더 맞는지 시험 (사이트에는 쓰지 않음). 먼저 python3 pipeline/backtest.py 를 돌릴 것.

골 수 분포 후보:
 A 모델: 두 팀 기대 득점 합의 포아송 (지금 화면)
 B 배당: 언오버 라인·배당에 맞춘 포아송
 C 평균 맞춤: 기대 골 = 모델 w + 배당 (1−w)  (두 팀 기대 득점을 같은 비율로 늘리거나 줄임 → 승무패 쪽 모양은 그대로)
 D 섞기: A와 B 확률을 반반
평가: 4골+ 구간별 실제 비율, 골 수 4칸(0~1·2·3·4+) 틀린 정도(작을수록 좋음), 앞/뒤 기간.
"""
import os, sys, math
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import model as MD
import build

CUT = "2026-11-05"


def pois(mu, k):
    return math.exp(-mu) * mu ** k / math.factorial(k)


def tot(mu):
    p = [pois(mu, k) for k in range(15)]
    return p


def over_p(dist, line):
    """반 라인·정수 라인(적특 빼고)·쿼터 라인(두 라인 평균)"""
    if abs(line * 2 - round(line * 2)) > 1e-9:       # 쿼터
        return (over_p(dist, line - 0.25) + over_p(dist, line + 0.25)) / 2
    if abs(line - round(line)) < 1e-9:               # 정수
        L = int(round(line)); o = sum(dist[L + 1:]); u = sum(dist[:L]); return o / (o + u)
    return sum(dist[int(line) + 1:])


def fit_mu(line, po):
    lo, hi = 0.3, 7.0
    for _ in range(50):
        mid = (lo + hi) / 2
        if over_p(tot(mid), line) < po: lo = mid
        else: hi = mid
    return (lo + hi) / 2


def lam(r):
    bl = r.get("bl"); mg = r.get("mg") or {}
    if not bl: return None
    return bl[0] * math.exp(sum(v[0] for v in mg.values())), bl[1] * math.exp(sum(v[1] for v in mg.values()))


def buckets(dist):
    return [dist[0] + dist[1], dist[2], dist[3], 1 - dist[0] - dist[1] - dist[2] - dist[3]]


def main():
    rows = [r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("bl") and r.get("hs") is not None]
    data = []
    for r in rows:
        o = r.get("odds") or {}
        a, b, L = MD.am_to_p(o.get("over")), MD.am_to_p(o.get("under")), o.get("ou")
        if not (a and b) or L is None: continue
        lh, la = lam(r); mm = lh + la; mk = fit_mu(float(L), a / (a + b))
        g = r["hs"] + r["as"]; y = 0 if g <= 1 else (1 if g == 2 else (2 if g == 3 else 3))
        data.append((r["date"], mm, mk, y, g))
    print(f"경기 {len(data)} · 모델 평균 기대 골 {sum(d[1] for d in data)/len(data):.2f} · 배당 맞춤 {sum(d[2] for d in data)/len(data):.2f} · 실제 {sum(d[4] for d in data)/len(data):.2f}")
    cands = {"A 모델(지금)": lambda mm, mk: buckets(tot(mm)), "B 배당": lambda mm, mk: buckets(tot(mk))}
    for w in (0.5, 0.3, 0.2):
        cands[f"C 기대 골 모델 {w:.1f}+배당 {1-w:.1f}"] = (lambda w: lambda mm, mk: buckets(tot(w * mm + (1 - w) * mk)))(w)
    cands["D 확률 반반"] = lambda mm, mk: [(x + y) / 2 for x, y in zip(buckets(tot(mm)), buckets(tot(mk)))]
    print("\n[골 수 4칸 틀린 정도 (작을수록 좋음)] 전체 | 앞 | 뒤 · 4골+ 평균 예상 vs 실제")
    res = {}
    for name, f in cands.items():
        ll = defaultdict(list); p4 = []
        for date, mm, mk, y, g in data:
            q = f(mm, mk); l = -math.log(max(q[y], 1e-9))
            ll["all"].append(l); ll["a" if date < CUT else "b"].append(l); p4.append((q[3], g >= 4))
        res[name] = p4
        m = lambda L: sum(L) / len(L)
        print(f"  {name}: {m(ll['all']):.4f} | {m(ll['a']):.4f} | {m(ll['b']):.4f} · 4골+ {m([p for p,_ in p4])*100:.1f}% vs 실제 {m([h for _,h in p4])*100:.1f}%")
    for name in ("A 모델(지금)", "C 기대 골 모델 0.5+배당 0.5", "C 기대 골 모델 0.3+배당 0.7", "B 배당"):
        print(f"\n[{name}] 4골+ 구간 → 실제")
        cuts = [0, .20, .25, .30, .35, .40, .45, .55, 1.01]
        for lo, hi in zip(cuts, cuts[1:]):
            L = [(p, h) for p, h in res[name] if lo <= p < hi]
            if len(L) >= 10:
                print(f"  {lo*100:.0f}~{min(hi,1)*100:.0f}%: {len(L)}경기 예상 {sum(p for p,_ in L)/len(L)*100:.1f}% → 실제 {sum(h for _,h in L)/len(L)*100:.1f}%")


if __name__ == "__main__":
    main()
