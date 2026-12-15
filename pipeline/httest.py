"""전반 끝 기준 계산 시험 (사이트에는 쓰지 않음, 결과만 출력). 먼저 python3 pipeline/backtest.py 를 돌릴 것.

전반 점수를 알고 나서 최종 결과(승무패, 2.5골 넘김)를 맞히는 세 가지 방법을 비교한다.
  표   : 그 전 경기들에서 같은 전반 점수가 최종 어떻게 끝났는지 (전체 평균표)
  모델 : 경기 전 기대 득점(우리 모델)의 후반 몫으로 남은 골을 계산 + 전반 점수
  반반 : 둘의 평균
시험 경기는 2026-09-20부터, 표는 그 전 경기만으로 만든다.
"""
import os, sys, math, json
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MODEL, load
import model as MD

START = "2026-09-20"
CUT = "2026-11-05"


def pois(l, k):
    return math.exp(-l) * l ** k / math.factorial(k)


def after(lh2, la2, hh, ha, N=9):
    """후반 남은 기대 득점 + 전반 점수 → (홈승, 무, 원정승, 2.5골 넘김)"""
    w = d = a = o = 0.0
    for i in range(N):
        pi = pois(lh2, i)
        for j in range(N):
            p = pi * pois(la2, j)
            fh, fa = hh + i, ha + j
            if fh > fa: w += p
            elif fh == fa: d += p
            else: a += p
            if fh + fa > 2.5: o += p
    s = w + d + a
    return w / s, d / s, a / s, o / s


def main():
    H = load(os.path.join(MODEL, "ht_hist.json"), {}) or {}
    ms = {m["id"]: m for m in load(os.path.join(CACHE, "matches.json"), []) if m.get("done") and m.get("hs") is not None}
    rows = [r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("bl") and r.get("mg") and r["id"] in H]
    # 후반 골 비율 & 전체 평균표 (시험 시작 전 경기만)
    prior = [(ms[i], h) for i, h in H.items() if i in ms and ms[i]["date"] < START]
    g_all = sum(m["hs"] + m["as"] for m, h in prior); g1 = sum(h[0] + h[1] for m, h in prior)
    f2 = (g_all - g1) / g_all
    print(f"전반 점수 있는 지난 경기 {len(prior)} · 후반 골 비율 {f2:.3f} · 시험 경기 {len(rows)}")
    tab = defaultdict(lambda: [0, 0, 0, 0, 0])   # 전반 점수 → [n, 홈승, 무, 원정승, 오버]
    tabd = defaultdict(lambda: [0, 0, 0, 0, 0])  # 전반 골 차·총골(최대 4) 대략 표 (표본 적을 때)
    for m, h in prior:
        k = f"{h[0]}-{h[1]}"; kd = (h[0] - h[1], min(h[0] + h[1], 4))
        for T, kk in ((tab, k), (tabd, kd)):
            v = T[kk]; v[0] += 1; v[1] += m["hs"] > m["as"]; v[2] += m["hs"] == m["as"]; v[3] += m["hs"] < m["as"]; v[4] += m["hs"] + m["as"] > 2.5

    def table(hh, ha):
        v = tab.get(f"{hh}-{ha}")
        if not v or v[0] < 30:
            v = tabd.get((hh - ha, min(hh + ha, 4)))
        if not v or v[0] < 10:
            return None
        n = v[0] + 3   # 살짝 고르게
        return ((v[1] + 1) / n, (v[2] + 1) / n, (v[3] + 1) / n, (v[4] + 0.5) / (v[0] + 1))

    L = defaultdict(lambda: [0.0, 0.0, 0])   # 이름 → [승무패 틀린 정도, 오버 틀린 정도, 경기]
    LP = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, 0]))
    calib = defaultdict(lambda: [0, 0])
    for r in rows:
        hh, ha = H[r["id"]]
        lh = r["bl"][0] * math.exp(sum(v[0] for v in r["mg"].values()))
        la = r["bl"][1] * math.exp(sum(v[1] for v in r["mg"].values()))
        mod = after(lh * f2, la * f2, hh, ha)
        tb = table(hh, ha)
        if not tb:
            continue
        bl = tuple((x + y) / 2 for x, y in zip(mod, tb))
        res = 0 if r["hs"] > r["as"] else (1 if r["hs"] == r["as"] else 2)
        ov = r["hs"] + r["as"] > 2.5
        per = "앞 기간" if r["date"] < CUT else "뒤 기간"
        for nm, p in (("표", tb), ("모델", mod), ("반반", bl)):
            a = -math.log(max(p[res], 1e-6))
            b = -math.log(max(p[3] if ov else 1 - p[3], 1e-6)) if hh + ha < 3 else 0.0
            for D in (L[nm], LP[per][nm]):
                D[0] += a; D[1] += b; D[2] += 1
        # 모델 확률이 실제와 맞는지 (앞선 팀 승리)
        if hh != ha:
            pl = mod[0] if hh > ha else mod[2]
            won = (res == 0) if hh > ha else (res == 2)
            k = min(int(pl * 10), 9)
            calib[k][0] += 1; calib[k][1] += won
    n_ou = sum(1 for r in rows if sum(H[r["id"]]) < 3)
    print("\n[틀린 정도] 낮을수록 좋음   승무패 | 2.5골 넘김(전반 2골 이하 경기)")
    for nm, (a, b, n) in L.items():
        print(f"  {nm}: {a/n:.4f} | {b/max(n_ou,1):.4f}  ({n}경기)")
    for per, D in LP.items():
        print(f"  [{per}] " + " / ".join(f"{nm} {a/n:.4f}·{b/n:.4f}" for nm, (a, b, n) in D.items()))
    print("\n[모델이 본 '앞선 팀 승리' 확률 → 실제]")
    for k in sorted(calib):
        n, w = calib[k]
        print(f"  {k*10}~{k*10+10}%: {n}경기 실제 {w/n*100:.0f}%")


if __name__ == "__main__":
    main()
