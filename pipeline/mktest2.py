"""모델이 배당 움직임을 미리 맞히는지 시험 (사이트에는 쓰지 않음). 먼저 python3 pipeline/backtest.py 를 돌릴 것.

유럽 13개 리그(football-data.co.uk 이번 시즌)의 처음 배당(금요일쯤) → 마감 배당 변화와
우리 모델 승무패 확률을 같은 경기끼리 맞춰서,
 - 모델이 처음 배당보다 높게 본 쪽으로 마감 배당이 따라왔는지
 - 라인업(확정 결장) 효과를 뺀 모델(=미리 알 수 있는 것만)로도 그런지
 - 처음 배당으로 걸었으면 수익은 어땠는지
를 본다.
"""
import os, sys, io, csv, math, urllib.request, datetime as dt
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load, parse_utc
from injuries import sim
from oddscmp import FD, SEASON, fnum, norm

CUT = "2026-11-05"
RHO = -0.06


def x12(lh, la):
    P = [0.0, 0.0, 0.0]
    ph = [math.exp(-lh) * lh ** k / math.factorial(k) for k in range(11)]
    pa = [math.exp(-la) * la ** k / math.factorial(k) for k in range(11)]
    for i in range(11):
        for j in range(11):
            v = ph[i] * pa[j]
            if i == 0 and j == 0: v *= 1 - lh * la * RHO
            elif i == 0 and j == 1: v *= 1 + lh * RHO
            elif i == 1 and j == 0: v *= 1 + la * RHO
            elif i == 1 and j == 1: v *= 1 - RHO
            P[0 if i > j else (1 if i == j else 2)] += v
    s = sum(P)
    return [p / s for p in P]


def lam(r, skip=()):
    bl = r.get("bl"); mg = r.get("mg") or {}
    if not bl: return None
    eh = sum(v[0] for g, v in mg.items() if g not in skip); ea = sum(v[1] for g, v in mg.items() if g not in skip)
    return bl[0] * math.exp(eh), bl[1] * math.exp(ea)


def main():
    rows = [r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("comp") in FD and r.get("bl")]
    ms = {m["id"]: m for m in load(os.path.join(CACHE, "matches.json"), [])}
    by = defaultdict(list)
    for r in rows:
        m = ms.get(r["id"])
        if m: by[(r["comp"], parse_utc(r["date"]).date())].append((r, m))
    data = []   # (날짜, 모델 전체[3], 라인업 뺀 모델[3], 처음[3], 마감[3], 처음 배당[3], 결과, 우리 첫 픽 승무패 쪽 또는 None)
    chk = [0.0, 0]
    for comp, code in FD.items():
        try:
            raw = urllib.request.urlopen(f"https://www.football-data.co.uk/mmz4281/{SEASON}/{code}.csv", timeout=30).read().decode("utf-8-sig", "ignore")
        except Exception as e:
            print("못 받음", comp, e); continue
        for row in csv.DictReader(io.StringIO(raw)):
            try:
                d = dt.datetime.strptime(row["Date"], "%d/%m/%Y").date()
            except Exception:
                continue
            best, bs = None, 0
            for k in (d, d - dt.timedelta(days=1), d + dt.timedelta(days=1)):
                for r, m in by[(comp, k)]:
                    sc = sim(row["HomeTeam"], m["h"]["name"]) + sim(row["AwayTeam"], m["a"]["name"])
                    if sc > bs: best, bs = r, sc
            if not best or bs < 1.2: continue
            r = best
            eo = [fnum(row.get(k)) for k in ("AvgH", "AvgD", "AvgA")]
            po = norm(eo); pc = norm([fnum(row.get(k)) for k in ("AvgCH", "AvgCD", "AvgCA")])
            if not (po and pc): continue
            full = x12(*lam(r)); nolu = x12(*lam(r, ("라인업",)))
            alt = {c["sel"]: c["p"] for c in (r.get("alts") or []) if c.get("mkt") == "승무패"}
            if len(alt) == 3:
                chk[0] += abs(full[0] - alt["h"]); chk[1] += 1
            res = 0 if r["hs"] > r["as"] else (1 if r["hs"] == r["as"] else 2)
            pick = {"h": 0, "d": 1, "a": 2}.get(r["sel"]) if r.get("mkt") == "승무패" else None
            data.append((r["date"], full, nolu, po, pc, eo, res, pick))
    print(f"맞춘 경기 {len(data)} (모델 다시 계산 확인: 실제 모델과 홈 승 확률 차이 평균 {chk[0]/max(chk[1],1)*100:.1f}%p)")

    for name, mi in (("모델 전체(라인업 포함)", 1), ("라인업 뺀 모델 (48시간 전에 알 수 있는 것)", 2)):
        print(f"\n[{name}] 선택지(홈·무·원정)마다: 모델 − 처음 배당 차이 → 마감까지 배당 움직임")
        B = defaultdict(lambda: [0, 0.0, 0, 0, 0, 0.0, 0, 0, 0.0])  # 수, 움직임 합, 따라옴, 반대, 실제 맞음, 처음배당 수익, 앞 수, 뒤 수, 뒤 수익
        Bp = defaultdict(lambda: [0, 0.0, 0, 0.0])
        for date, *ps, eo, res, pick in data:
            mp = ps[mi - 1]; po = ps[2]; pc = ps[3]
            for i in range(3):
                g = mp[i] - po[i]; mv = pc[i] - po[i]
                lab = ("모델이 8%p+ 높게 봄" if g >= .08 else "5~8%p 높게" if g >= .05 else "2~5%p 높게" if g >= .02 else
                       "비슷 (±2%p)" if g > -.02 else "2~5%p 낮게" if g > -.05 else "5%p+ 낮게")
                v = B[lab]; v[0] += 1; v[1] += mv; v[2] += mv * g > 0 and abs(mv) >= .01; v[3] += mv * g < 0 and abs(mv) >= .01
                win = res == i; v[4] += win; pr = (eo[i] - 1) if win else -1; v[5] += pr
                if date >= CUT: v[7] += 1; v[8] += pr
            if pick is not None:
                g = mp[pick] - po[pick]; mv = pc[pick] - po[pick]
                for lab in ("우리 승무패 첫 픽 전체", "첫 픽 · 모델이 처음 배당보다 3%p+ 높게" if g >= .03 else "첫 픽 · 그 밖"):
                    w = Bp[lab]; w[0] += 1; w[1] += mv; w[2] += res == pick; w[3] += (eo[pick] - 1) if res == pick else -1
        for lab in ("모델이 8%p+ 높게 봄", "5~8%p 높게", "2~5%p 높게", "비슷 (±2%p)", "2~5%p 낮게", "5%p+ 낮게"):
            n, mv, tw, ag, hit, pr, _, nb, prb = B[lab]
            if n:
                print(f"  {lab}: {n}개 | 마감까지 평균 {mv/n*100:+.2f}%p | 모델 쪽으로 1%p+ 움직임 {tw/n*100:.0f}% · 반대로 {ag/n*100:.0f}% | 실제 {hit/n*100:.1f}% | 처음 배당 수익률 {pr/n*100:+.1f}% (뒤 기간 {nb}개 {prb/max(nb,1)*100:+.1f}%)")
        for lab, (n, mv, hit, pr) in Bp.items():
            print(f"  {lab}: {n}경기 | 마감까지 평균 {mv/n*100:+.2f}%p | 적중 {hit/n*100:.1f}% | 처음 배당 수익률 {pr/n*100:+.1f}%")


if __name__ == "__main__":
    main()
