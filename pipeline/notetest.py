"""눈여겨볼 기록을 픽에 쓰면 나아지는지 (backtest 뒤, BT_GDIR=1로 돌린 행 필요).
기록은 경기 전 기준(notes.find, 그 경기 쪽 범위·상황만) + 상대 전적. 기록 ↔ 픽 연결은 notes.support(점수 시나리오로 같이 일어나는지).
A) 기록이 받쳐 준 픽이 최종 확률보다 더 맞는지  B) 1번: 서브 픽을 '두 번째로 좋은 픽 + 기록'으로  C) 3번: 확률 비슷한 후보끼리면 기록 많은 쪽을 메인으로"""
import os, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import build, notes as NT

rows = [r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("lam") and r.get("alts") and r.get("odds")]
ms = load(os.path.join(CACHE, "matches.json"), []) or []
byid = {m["id"]: m for m in ms}
IX = NT.Index(ms)
cut = "2026-11-05"


def dec(am):
    if am in (None, 0):
        return None
    am = float(am)
    return 1 + (am / 100 if am > 0 else 100 / -am)


def alt_od(a, o):
    k = a["sel"] if a["mkt"] == "승무패" else (("hs" if a["sel"] == "h" else "as") if a["mkt"] == "핸디" else a["sel"])
    return dec(o.get(k))


def key(a):
    return f"{a['mkt']}:{a['sel']}"


G = []   # 경기마다: 후보들(기록 점수·결과 포함)
nrec = 0
for r in rows:
    m = byid.get(r["id"])
    if not m:
        continue
    recs = NT.game_records(IX, m)
    nrec += len(recs)
    PM = NT._pm(r["lam"])
    cands = []
    for a in r["alts"]:
        if a.get("fin") is None or a["sel"] == "d":
            continue
        od = alt_od(a, r["odds"])
        if not od:
            continue
        if a["mkt"] == "승무패" and od < 1.2:
            continue
        sups = [NT.support(x["kind"], x.get("scope"), hm, a, r["lam"], PM) for x, hm in recs]
        res = build.settle(a, r["hs"], r["as"])
        c = dict(a, od=od, res=res, profit={1: od - 1, 0.5: (od - 1) / 2, 0: 0, -0.5: -0.5, -1: -1}[res],
                 net=sum(sups), npos=sum(1 for v in sups if v > 0), nneg=sum(1 for v in sups if v < 0),
                 main=(a["mkt"] == r["mkt"] and a["sel"] == r["sel"]))
        cands.append(c)
    if not any(c["main"] for c in cands):
        continue
    G.append(dict(r=r, c=cands, late=r["date"] >= cut, nrec=len(recs)))
print(f"경기 {len(G)}개, 기록 평균 {nrec / max(len(rows), 1):.1f}개/경기")


def agg(l, exp=True):
    n = len(l)
    if not n:
        return "    0"
    hit = sum(c["res"] > 0 for c in l); miss = sum(c["res"] < 0 for c in l)
    roi = lambda x: f"{sum(c['profit'] for c in x) / len(x) * 100:+6.1f}" if x else "     -"
    e = [c for c in l if not c["late"]]; la = [c for c in l if c["late"]]
    s = f"{n:5d}개 적중 {hit / max(hit + miss, 1) * 100:5.1f}%"
    if exp:
        s += f" (최종 확률 평균 {sum(c['fin'] for c in l) / n * 100:4.1f}%)"
    return s + f" 수익률 {roi(l)}% (앞 {roi(e)} / 뒤 {roi(la)})"


for g in G:
    for c in g["c"]:
        c["late"] = g["late"]

print("\n[A] 기록 점수(받쳐 줌 − 반대)별 — 모든 후보(무승부 빼고)")
ALL = [c for g in G for c in g["c"]]
for lab, f in (("−3 이하", lambda v: v <= -3), ("−2", lambda v: v == -2), ("−1", lambda v: v == -1), ("0", lambda v: v == 0),
               ("+1", lambda v: v == 1), ("+2", lambda v: v == 2), ("+3 이상", lambda v: v >= 3)):
    print(f"  {lab:6s} {agg([c for c in ALL if f(c['net'])])}")
print("  최종 확률 비슷한 것끼리 (55~65%)")
for lab, f in (("반대 많음(−1 이하)", lambda v: v <= -1), ("0", lambda v: v == 0), ("받쳐 줌(+1 이상)", lambda v: v >= 1), ("+2 이상", lambda v: v >= 2)):
    print(f"  {lab:12s} {agg([c for c in ALL if 0.55 <= c['fin'] < 0.65 and f(c['net'])])}")
print("  메인 픽만")
MAINS = [c for g in G for c in g["c"] if c["main"]]
for lab, f in (("−2 이하", lambda v: v <= -2), ("−1", lambda v: v == -1), ("0", lambda v: v == 0), ("+1", lambda v: v == 1), ("+2 이상", lambda v: v >= 2)):
    print(f"  {lab:6s} {agg([c for c in MAINS if f(c['net'])])}")


# ── B) 서브 픽 ──
def sub_cur(g, main):
    best = None
    for c in g["c"]:
        if c["mkt"] == main["mkt"] or c["od"] < 1.9 or c.get("imp") is None:
            continue
        d = c["p"] - c["imp"]
        if d > 0 and (best is None or d > best[0]):
            best = (d, c)
    return best and best[1]


def sub_next(g, main, d=None):
    xs = [c for c in g["c"] if c["mkt"] != main["mkt"]]
    if not xs:
        return None
    top = max(c["fin"] for c in xs)
    if d is None:
        return max(xs, key=lambda c: c["fin"])
    return max([c for c in xs if c["fin"] >= top - d], key=lambda c: (c["net"], c["fin"]))


print("\n[B] 1번 서브 픽 (메인과 다른 종류)")
for lab, fn in (("지금 (고배당 1.9+, 모델−배당 최대)", sub_cur), ("두 번째로 좋은 픽 (최종 확률 최대)", lambda g, m: sub_next(g, m)),
                ("두 번째 + 기록 (2%p 안이면 기록 많은 쪽)", lambda g, m: sub_next(g, m, 0.02)),
                ("두 번째 + 기록 (3%p 안)", lambda g, m: sub_next(g, m, 0.03)),
                ("두 번째 + 기록 (5%p 안)", lambda g, m: sub_next(g, m, 0.05))):
    l = []
    for g in G:
        mn = next(c for c in g["c"] if c["main"])
        s = fn(g, mn)
        if s:
            l.append(s)
    print(f"  {lab}\n     {agg(l)} 평균 배당 {sum(c['od'] for c in l) / max(len(l), 1):.2f}")
print("  두 번째로 좋은 픽 중 기록 점수별")
l2 = [sub_next(g, next(c for c in g["c"] if c["main"])) for g in G]
l2 = [c for c in l2 if c]
for lab, f in (("−1 이하", lambda v: v <= -1), ("0", lambda v: v == 0), ("+1 이상", lambda v: v >= 1), ("+2 이상", lambda v: v >= 2)):
    print(f"  {lab:6s} {agg([c for c in l2 if f(c['net'])])}")


# ── C) 메인 픽 ──
def rec_of(g, c):
    r = g["r"]
    pro = (r.get("gdir") or {}).get(key(c))
    if pro is None:
        pro = r.get("pro") if c["main"] else []
    f = {"mkt": c["mkt"], "sel": c["sel"], "fin": c["fin"], "p": c["p"], "pro": pro or []}
    try:
        cl = build.close_gap(f, {"alts": r["alts"]})
    except Exception:
        cl = r.get("cl")
    return build.rec_ok(dict(f, first=f, cl=cl, g4=r.get("g4"), lineup=True), r.get("comp"))


def main_rule(g, d, only_neg=False):
    mn = next(c for c in g["c"] if c["main"])
    if d is None or (only_neg and mn["net"] >= 0):
        return mn
    xs = [c for c in g["c"] if c["fin"] >= mn["fin"] - d]
    best = max(xs, key=lambda c: (c["net"], c["main"], c["fin"]))
    return best if best["net"] > mn["net"] else mn


print("\n[C] 3번 메인 픽 (확률 비슷한 후보 중 기록 많은 쪽)")
for lab, d, neg in (("지금", None, False), ("1%p 안", 0.01, False), ("2%p 안", 0.02, False), ("3%p 안", 0.03, False), ("5%p 안", 0.05, False),
                    ("3%p 안, 메인이 기록 반대(−)일 때만", 0.03, True), ("5%p 안, 메인이 기록 반대(−)일 때만", 0.05, True)):
    P = [(g, main_rule(g, d, neg)) for g in G]
    ch = sum(1 for g, c in P if not c["main"])
    allp = [c for g, c in P]; rc = [c for g, c in P if rec_of(g, c)]
    print(f"  {lab} (바뀐 경기 {ch})\n     전체 {agg(allp, False)}\n     추천 {agg(rc, False)}")
    if d is not None:
        chd = [(g, c) for g, c in P if not c["main"]]
        old = [next(x for x in g["c"] if x["main"]) for g, c in chd]
        print(f"     바뀐 경기만: 새 픽 {agg([c for g, c in chd], False)}\n                  원래 픽 {agg(old, False)}")
