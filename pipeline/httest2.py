"""전반 뒤 팀별·맞대결 기록이 쓸모 있는지 시험 (사이트에는 쓰지 않음). 먼저 python3 pipeline/backtest.py 를 돌릴 것.

기준: 지금 '전반 끝 기준' 카드 계산 (경기 전 기대 득점 × 후반 비율 + 전반 점수).
여기에 아래 팀 특징을 하나씩 더해서(표본 적으면 평균 쪽으로 당김) 2026-09-20 이후 경기를 더 잘 맞히는지 본다.
모든 특징은 그 경기 전에 끝난 경기(지난+이번 시즌)로만 계산한다.
  A 후반 득점 성향 : 이 팀 골 중 후반 골 비율 (보통 55.7%)
  B 후반 실점 성향 : 이 팀 실점 중 후반 실점 비율
  C 상황별 후반    : 전반이 같은 상황(앞섬/동점/뒤짐)이었을 때 이 팀 후반 득실이 평균보다 많았나
  D 맞대결 후반     : 두 팀 맞대결(10년)의 후반 골 수가 평균보다 많았나
그리고 눈에 띄는 팀 기록 중 우연으로 보기 어려운 것(경기 수 많고 평균과 차이 큰 것)을 뽑는다.
"""
import os, sys, math
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MODEL, MAIN, load, parse_utc
import model as MD

START, CUT = "2026-09-20", "2026-11-05"


def pois(l, k):
    return math.exp(-l) * l ** k / math.factorial(k)


def after(lh2, la2, hh, ha, N=9):
    w = d = a = o = 0.0
    for i in range(N):
        pi = pois(lh2, i)
        for j in range(N):
            p = pi * pois(la2, j); fh, fa = hh + i, ha + j
            if fh > fa: w += p
            elif fh == fa: d += p
            else: a += p
            if fh + fa > 2.5: o += p
    s = w + d + a
    return w / s, d / s, a / s, o / s


def sit(gd):
    return 1 if gd > 0 else (-1 if gd < 0 else 0)


def main():
    H = load(os.path.join(MODEL, "ht_hist.json"), {}) or {}
    ms = sorted([m for m in load(os.path.join(CACHE, "matches.json"), []) if m.get("done") and m.get("hs") is not None and m["id"] in H],
                key=lambda m: m["date"])
    rows = {r["id"]: r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("bl") and r.get("mg")}
    F2 = 0.557
    # 팀별 누적 (경기 날짜 순으로 쌓으면서, 시험 경기는 쌓기 전에 계산)
    tg = defaultdict(lambda: [0, 0, 0, 0])            # 팀 → [전반 득, 후반 득, 전반 실, 후반 실]
    ts = defaultdict(lambda: defaultdict(lambda: [0, 0.0, 0.0]))   # 팀 → 상황 → [경기, 후반 득 합, 후반 실 합]
    ls = defaultdict(lambda: [0, 0.0, 0.0])            # 상황 → 전체 평균 [경기, 후반 득, 후반 실]
    pair = defaultdict(list)                           # 두 팀 → [(후반 골, 시각)]
    allh2 = [0, 0]                                     # 전체 [경기, 후반 골]
    res = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, 0]))
    for m in ms:
        h, a = m["h"]["id"], m["a"]["id"]; hh, ha = H[m["id"]]
        h2h_, h2a_ = m["hs"] - hh, m["as"] - ha
        r = rows.get(m["id"])
        if r and m["date"] >= START and allh2[0] > 500:
            lh = r["bl"][0] * math.exp(sum(v[0] for v in r["mg"].values())) * F2
            la = r["bl"][1] * math.exp(sum(v[1] for v in r["mg"].values())) * F2
            avg2 = allh2[1] / allh2[0]
            def share(t, i, j, K=12):   # 후반 비율 → 배수 (K골 분량만큼 평균 쪽으로)
                g1, g2 = tg[t][i], tg[t][j]
                return ((g2 + K * F2) / (g1 + g2 + K)) / F2
            def state(t, gd, K=8):
                s = sit(gd); n, f, c = ts[t][s]; N, Fm, Cm = ls[s]
                if not N: return 1.0, 1.0
                mf, mc = Fm / N, Cm / N
                return ((f + K * mf) / (n + K)) / max(mf, 1e-6), ((c + K * mc) / (n + K)) / max(mc, 1e-6)
            P = pair[frozenset((h, a))]
            Kp = 6
            h2hm = ((sum(x for x, _ in P) + Kp * avg2) / (len(P) + Kp)) / avg2 if P else 1.0
            sa_h, sa_a = state(h, hh - ha), state(a, ha - hh)
            variants = {
                "기준(지금 카드)": (lh, la),
                "A 후반 득점 성향": (lh * share(h, 0, 1), la * share(a, 0, 1)),
                "B 후반 실점 성향": (lh * share(a, 2, 3), la * share(h, 2, 3)),
                "A+B": (lh * math.sqrt(share(h, 0, 1) * share(a, 2, 3)), la * math.sqrt(share(a, 0, 1) * share(h, 2, 3))),
                "C 상황별 후반": (lh * math.sqrt(sa_h[0] * sa_a[1]), la * math.sqrt(sa_a[0] * sa_h[1])),
                "D 맞대결 후반": (lh * h2hm, la * h2hm),
            }
            y = 0 if m["hs"] > m["as"] else (1 if m["hs"] == m["as"] else 2)
            ov = m["hs"] + m["as"] > 2.5
            per = "앞" if m["date"] < CUT else "뒤"
            for nm, (x1, x2) in variants.items():
                p = after(x1, x2, hh, ha)
                l1 = -math.log(max(p[y], 1e-6))
                l2 = -math.log(max(p[3] if ov else 1 - p[3], 1e-6)) if hh + ha < 3 else None
                for k in ("전체", per):
                    v = res[k][nm]; v[0] += l1; v[2] += 1
                    if l2 is not None: v[1] += l2
        # 쌓기
        for t, g1, g2, c1, c2, gd in ((h, hh, h2h_, ha, h2a_, hh - ha), (a, ha, h2a_, hh, h2h_, ha - hh)):
            v = tg[t]; v[0] += g1; v[1] += g2; v[2] += c1; v[3] += c2
            s = sit(gd); w = ts[t][s]; w[0] += 1; w[1] += g2; w[2] += c2
            L = ls[s]; L[0] += 1; L[1] += g2; L[2] += c2
        pair[frozenset((h, a))].append((h2h_ + h2a_, m["date"]))
        allh2[0] += 1; allh2[1] += h2h_ + h2a_
    print("[틀린 정도] 낮을수록 좋음 · 승무패 / 2.5골(전반 2골 이하)")
    for k in ("전체", "앞", "뒤"):
        D = res[k]
        if not D: continue
        n = D["기준(지금 카드)"][2]
        base = D["기준(지금 카드)"]
        print(f"  [{k}] {n}경기")
        for nm, (a1, a2, c) in D.items():
            print(f"     {nm}: {a1/c:.4f} ({(a1-base[0])/c*1000:+.1f}) / {a2/c:.4f} ({(a2-base[1])/c*1000:+.1f})")

    # 눈에 띄는 팀 기록 중 우연으로 보기 어려운 것
    print("\n[우연으로 보기 어려운 팀 기록] (지난+이번 시즌 전체, 평균과의 차이가 표본 대비 큰 순)")
    KO = load(os.path.join(MODEL, "names_ko.json"), {}) or {}
    name = {}
    for m in ms:
        for s in "ha": name[m[s]["id"]] = KO.get(str(m[s]["id"])) or m[s]["name"]
    out = []
    for t, v in tg.items():
        for lab, g1, g2 in (("후반 득점 비율", v[0], v[1]), ("후반 실점 비율", v[2], v[3])):
            n = g1 + g2
            if n < 25: continue
            p = g2 / n; z = (p - F2) / math.sqrt(F2 * (1 - F2) / n)
            out.append((abs(z), f"{name.get(t, t)} {lab} {p*100:.0f}% (평균 56%, 골 {n}개, z={z:+.1f})"))
        for s, lab in ((1, "전반 앞섰을 때"), (-1, "전반 뒤졌을 때"), (0, "전반 동점일 때")):
            n, f, c = ts[t][s]; N, Fm, Cm = ls[s]
            if n < 10 or not N: continue
            for kk, val, mu in (("후반 득점", f / n, Fm / N), ("후반 실점", c / n, Cm / N)):
                z = (val - mu) / math.sqrt(mu / n)   # 포아송 근사
                out.append((abs(z), f"{name.get(t, t)} {lab} {kk} 경기당 {val:.2f} (평균 {mu:.2f}, {n}경기, z={z:+.1f})"))
    out.sort(reverse=True)
    ntest = len(out)
    print(f"  살펴본 기록 {ntest}개. 기록이 이만큼 많으면 우연만으로도 z 2.5 넘는 게 {ntest*0.012:.0f}개쯤 나와요.")
    for z, s in out[:15]:
        print("  ", s)


if __name__ == "__main__":
    main()
