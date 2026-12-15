"""'전반에 이러면 풀타임은 이랬다' 팀 기록이 다음 경기에서도 맞는지 시험 (사이트에는 쓰지 않음).
먼저 python3 pipeline/backtest.py 를 돌릴 것 (경기 전 기대 득점이 필요).

경기마다 전반이 끝난 시점에, 그 팀의 지난 기록(그 경기 전 경기만, 지난+이번 시즌)을 본다.
기록이 '강한' 경우 (예: 전반 안 지면 풀타임도 안 짐 8번 중 8번) 실제로 다음에도 그렇게 됐는지,
그리고 카드 계산(경기 전 기대 득점 + 전반 점수)과 전체 평균표가 그 경기를 얼마로 봤는지 비교한다.
실제 결과가 카드 계산보다 뚜렷하게 높으면 → 기록이 쓸모 있음. 비슷하면 → 이미 계산에 들어 있음.
"""
import os, sys, math
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MODEL, load
START = "2026-09-20"
F2 = 0.557


def pois(l, k):
    return math.exp(-l) * l ** k / math.factorial(k)


def dist(lh2, la2, hh, ha, N=9):
    """최종 (내 골, 상대 골) 분포가 아니라 이벤트 확률에 쓰도록 결과 행렬 반환"""
    out = []
    for i in range(N):
        pi = pois(lh2, i)
        for j in range(N):
            out.append((hh + i, ha + j, pi * pois(la2, j)))
    s = sum(p for _, _, p in out)
    return [(a, b, p / s) for a, b, p in out]


# 기록 종류: (이름, 전반 조건(내 전반 골 차, 전반 총골), 풀타임 결과(내 골 차, 총골))
REC = [
    ("전반 안 지면 → 풀타임 안 짐", lambda d, t: d >= 0, lambda d, t: d >= 0),
    ("전반 안 지면 → 풀타임 이김", lambda d, t: d >= 0, lambda d, t: d > 0),
    ("전반 앞서면 → 풀타임 이김", lambda d, t: d > 0, lambda d, t: d > 0),
    ("전반 동점이면 → 풀타임 안 짐", lambda d, t: d == 0, lambda d, t: d >= 0),
    ("전반 동점이면 → 풀타임 이김", lambda d, t: d == 0, lambda d, t: d > 0),
    ("전반 동점이면 → 풀타임 짐", lambda d, t: d == 0, lambda d, t: d < 0),
    ("전반 뒤지면 → 풀타임 안 짐", lambda d, t: d < 0, lambda d, t: d >= 0),
    ("전반 뒤지면 → 풀타임 짐", lambda d, t: d < 0, lambda d, t: d < 0),
    ("전반 0-0이면 → 2.5골 언더", lambda d, t: t == 0, lambda d, t: t < 2.5),
    ("전반 1골이면 → 2.5골 오버", lambda d, t: t == 1, lambda d, t: t > 2.5),
    ("전반 1골이면 → 2.5골 언더", lambda d, t: t == 1, lambda d, t: t < 2.5),
    ("전반 2골이면 → 2.5골 오버", lambda d, t: t == 2, lambda d, t: t > 2.5),
]


def main():
    H = load(os.path.join(MODEL, "ht_hist.json"), {}) or {}
    ms = sorted([m for m in load(os.path.join(CACHE, "matches.json"), []) if m.get("done") and m.get("hs") is not None and m["id"] in H],
                key=lambda m: m["date"])
    rows = {r["id"]: r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("bl") and r.get("mg")}
    hist = defaultdict(list)      # 팀 → [(전반 골 차, 전반 총골, 풀타임 골 차, 풀타임 총골, 홈?)]
    tab = defaultdict(lambda: [0, 0])  # (기록 번호, 홈?) → [조건 맞은 수, 결과 맞은 수]  전체 평균표
    found = defaultdict(lambda: defaultdict(lambda: [0, 0, 0.0, 0.0]))   # 기준 → 기록 → [경기, 실제 맞음, 카드 확률 합, 평균표 확률 합]
    for m in ms:
        hh, ha = H[m["id"]]
        r = rows.get(m["id"])
        mine = (("h", m["h"]["id"], hh - ha, hh + ha, m["hs"] - m["as"], m["hs"] + m["as"], 1),
                ("a", m["a"]["id"], ha - hh, hh + ha, m["as"] - m["hs"], m["hs"] + m["as"], 0))
        if r and m["date"] >= START:
            lh = r["bl"][0] * math.exp(sum(v[0] for v in r["mg"].values())) * F2
            la = r["bl"][1] * math.exp(sum(v[1] for v in r["mg"].values())) * F2
            D = dist(lh, la, hh, ha)
            for side, tid, d, t, fd, ft, home in mine:
                past = hist[tid]
                for k, (nm, cond, out) in enumerate(REC):
                    if not cond(d, t):
                        continue
                    P = [x for x in past if cond(x[0], x[1])]
                    if len(P) < 5:
                        continue
                    rate = sum(1 for x in P if out(x[2], x[3])) / len(P)
                    # 카드 계산이 본 확률
                    pc = sum(p for a, b, p in D if out((a - b) if side == "h" else (b - a), a + b))
                    tb = tab[(k, home)]; pt = tb[1] / tb[0] if tb[0] else None
                    if pt is None:
                        continue
                    y = out(fd, ft)
                    for lab, ok in (("100% (5번 이상)", rate == 1.0), ("90% 이상 (8번 이상)", rate >= 0.9 and len(P) >= 8),
                                    ("평균표보다 20%p 이상 높음 (8번 이상)", rate - pt >= 0.2 and len(P) >= 8),
                                    ("0% (5번 이상) — 반대로 안 됨", rate == 0.0)):
                        if ok:
                            v = found[lab][nm]; v[0] += 1; v[1] += y; v[2] += pc; v[3] += pt
        for side, tid, d, t, fd, ft, home in mine:
            hist[tid].append((d, t, fd, ft, home))
            for k, (nm, cond, out) in enumerate(REC):
                if cond(d, t):
                    tb = tab[(k, home)]; tb[0] += 1; tb[1] += out(fd, ft)
    for lab, D in found.items():
        print(f"\n[기록이 '{lab}'였던 경우 → 그다음 경기 실제] (2026-09-20 이후)")
        tn = ty = tc = tt = 0
        for nm, (n, y, pc, pt) in sorted(D.items(), key=lambda x: -x[1][0]):
            print(f"  {nm}: {n}번 | 실제 {y/n*100:.0f}% | 카드 계산 {pc/n*100:.0f}% | 평균표 {pt/n*100:.0f}%")
            tn += n; ty += y; tc += pc; tt += pt
        if tn:
            z = (ty - tc) / math.sqrt(max(tc * (1 - tc / tn), 1e-9))
            print(f"  → 합계 {tn}번 | 실제 {ty/tn*100:.1f}% | 카드 계산 {tc/tn*100:.1f}% | 평균표 {tt/tn*100:.1f}% | 실제-카드 z={z:+.2f}")


if __name__ == "__main__":
    main()
