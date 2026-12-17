"""추천 조합 총 배당별 성적 (backtest 뒤). 추천 기준(rec_ok)을 통과한 첫 픽만, 같은 회차(한국 오전 10시 기준) 경기끼리 묶음.
A) 추천 픽 한 경기 배당별  B) 가능한 모든 조합을 총 배당 구간별로  C) 사이트 방식(확률 높은 순 5개, 한 경기 2번까지)을 최소 배당만 바꿔서"""
import os, sys, itertools, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import build

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
cut = "2026-11-05"
rec = []
for r in rows:
    f = {"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "pro": r.get("pro") or []}
    if r.get("od") and build.rec_ok(dict(f, first=f, cl=r.get("cl"), g4=r.get("g4"), lineup=True), r.get("comp")):
        t = dt.datetime.fromisoformat(r["date"].replace("Z", "+00:00")) + dt.timedelta(hours=9 - 10)
        r["day"] = t.strftime("%Y-%m-%d"); r["late"] = r["date"] >= cut
        rec.append(r)
FAC = lambda r: {1: r["od"], 0.5: (r["od"] + 1) / 2, 0: 1.0, -0.5: 0.5, -1: 0.0}[r["res"]]


def combo(legs):
    ret = 1.0; od = 1.0; pr = 1.0
    for L in legs:
        ret *= FAC(L); od *= L["od"]; pr *= L["fin"]
    return {"legs": legs, "od": od, "pr": pr, "ret": ret, "late": all(L["late"] for L in legs), "ids": [L["id"] for L in legs]}


def agg(l):
    n = len(l)
    if not n:
        return "   0"
    hit = sum(c["ret"] > 1 for c in l)
    roi = lambda x: f"{(sum(c['ret'] for c in x) / len(x) - 1) * 100:+6.1f}" if x else "     -"
    e = [c for c in l if not c["late"]]; la = [c for c in l if c["late"]]
    return f"{n:5d}개 적중 {hit / n * 100:5.1f}% 수익률 {roi(l)}% (앞 {roi(e)} / 뒤 {roi(la)}) 평균 배당 {sum(c['od'] for c in l) / n:4.2f}"


days = {}
for r in rec:
    days.setdefault(r["day"], []).append(r)
print(f"추천 픽 {len(rec)}경기, 회차 {len(days)}개 (2경기 이상 회차 {sum(len(v) >= 2 for v in days.values())}개)")

print("\n[A] 추천 픽 한 경기 배당별")
for lo, hi in ((1.0, 1.4), (1.4, 1.55), (1.55, 1.7), (1.7, 1.85), (1.85, 2.0), (2.0, 2.3), (2.3, 9)):
    print(f"  {lo:.2f}~{hi:.2f}: {agg([combo([r]) for r in rec if lo <= r['od'] < hi])}")

C2 = [combo(list(x)) for v in days.values() for x in itertools.combinations(sorted(v, key=lambda r: r['date']), 2)]
C3 = [combo(list(x)) for v in days.values() for x in itertools.combinations(sorted(v, key=lambda r: r['date']), 3)]
print("\n[B] 같은 회차 모든 두 경기 조합, 총 배당 구간별")
for lo, hi in ((1.6, 2.0), (2.0, 2.3), (2.3, 2.6), (2.6, 3.0), (3.0, 3.5), (3.5, 4.0), (4.0, 5.0), (5.0, 99)):
    print(f"  {lo:.1f}~{hi:.1f}: {agg([c for c in C2 if lo <= c['od'] < hi])}")
print("  두 경기 확률(두 픽 최종 확률 곱) 구간별")
for lo, hi in ((0, .35), (.35, .40), (.40, .45), (.45, .50), (.50, 1)):
    print(f"  {lo:.2f}~{hi:.2f}: {agg([c for c in C2 if lo <= c['pr'] < hi])}")
print("\n[B] 같은 회차 모든 세 경기 조합, 총 배당 구간별")
for lo, hi in ((2.5, 3.5), (3.5, 4.5), (4.5, 5.5), (5.5, 7.0), (7.0, 9.0), (9.0, 12.0), (12.0, 999)):
    print(f"  {lo:.1f}~{hi:.1f}: {agg([c for c in C3 if lo <= c['od'] < hi])}")


def pickrule(C, lo, hi, lim=5):
    out = []
    by = {}
    for c in C:
        if lo <= c["od"] < hi:
            by.setdefault(c["legs"][0]["day"], []).append(c)
    for d, l in by.items():
        l.sort(key=lambda c: -c["pr"]); used = {}; n = 0
        for c in l:
            if any(used.get(i, 0) >= 2 for i in c["ids"]):
                continue
            for i in c["ids"]:
                used[i] = used.get(i, 0) + 1
            out.append(c); n += 1
            if n == lim:
                break
    return out


print("\n[C] 사이트 방식(회차마다 확률 높은 순 5개, 한 경기 2번까지) — 두 경기, 최소 총 배당만 바꿔서")
for lo in (1.8, 2.0, 2.2, 2.4, 2.5, 2.7, 3.0, 3.3, 3.6, 4.0):
    print(f"  {lo:.1f} 이상: {agg(pickrule(C2, lo, 99))}")
print("  구간으로 (최소~최대)")
for lo, hi in ((2.0, 2.5), (2.3, 2.8), (2.5, 3.0), (2.7, 3.2), (2.7, 3.5), (3.0, 3.6), (3.0, 4.0), (3.5, 4.5)):
    print(f"  {lo:.1f}~{hi:.1f}: {agg(pickrule(C2, lo, hi))}")
print("\n[C] 사이트 방식 — 세 경기, 최소 총 배당만 바꿔서")
for lo in (2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 6.0, 7.0):
    print(f"  {lo:.1f} 이상: {agg(pickrule(C3, lo, 999))}")
print("  구간으로")
for lo, hi in ((3.0, 4.0), (3.0, 4.5), (3.5, 5.0), (4.0, 5.5), (4.5, 6.0), (5.0, 7.0)):
    print(f"  {lo:.1f}~{hi:.1f}: {agg(pickrule(C3, lo, hi))}")
