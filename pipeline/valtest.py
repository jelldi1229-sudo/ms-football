"""배당도 어느 정도 되고 잘 맞는 픽 찾기 (12-18 사용자: 추천 픽 배당이 너무 낮아 수익이 안 남). backtest 뒤(BT_GDIR=1).
메인(첫) 픽과 모든 후보(무승부 뺌)를 배당 구간·상황별로 보고, 배당 1.7+ 안에서 두 기간 모두 이익인 거르기를 찾음."""
import os, sys, itertools
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, COMP_KO, load
import build

rows = [r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("alts") and r.get("odds")]
cut = "2026-11-05"


def dec(am):
    if am in (None, 0):
        return None
    am = float(am)
    return 1 + (am / 100 if am > 0 else 100 / -am)


def alt_od(a, o):
    k = a["sel"] if a["mkt"] == "승무패" else (("hs" if a["sel"] == "h" else "as") if a["mkt"] == "핸디" else a["sel"])
    return dec(o.get(k))


C = []
for r in rows:
    late = r["date"] >= cut
    for a in r["alts"]:
        if a.get("fin") is None or a["sel"] == "d":
            continue
        od = alt_od(a, r["odds"])
        if not od or (a["mkt"] == "승무패" and od < 1.2):
            continue
        main = a["mkt"] == r["mkt"] and a["sel"] == r["sel"]
        res = build.settle(a, r["hs"], r["as"])
        pro = (r.get("gdir") or {}).get(f"{a['mkt']}:{a['sel']}")
        if pro is None:
            pro = r["pro"] if main else []
        f = {"mkt": a["mkt"], "sel": a["sel"], "fin": a["fin"], "p": a["p"], "pro": pro}
        try:
            rec = build.rec_ok(dict(f, first=f, cl=build.close_gap(f, {"alts": r["alts"]}), g4=r.get("g4"), lineup=True), r.get("comp"))
        except Exception:
            rec = False
        C.append(dict(mkt=a["mkt"], sel=a["sel"], line=a.get("line"), fin=a["fin"], p=a["p"], imp=a.get("imp") or 0, od=od, res=res,
                      profit={1: od - 1, 0.5: (od - 1) / 2, 0: 0, -0.5: -0.5, -1: -1}[res], main=main, pro=pro, rec=rec,
                      comp=r["comp"], late=late, aligned=r["aligned"] if main else len(pro)))


def agg(l):
    n = len(l)
    if not n:
        return "    0"
    hit = sum(c["res"] > 0 for c in l); miss = sum(c["res"] < 0 for c in l)
    roi = lambda x: f"{sum(c['profit'] for c in x) / len(x) * 100:+6.1f}" if x else "     -"
    e = [c for c in l if not c["late"]]; la = [c for c in l if c["late"]]
    return f"{n:5d}개 적중 {hit / max(hit + miss, 1) * 100:5.1f}% 수익률 {roi(l)}% (앞 {roi(e)} / 뒤 {roi(la)}) 평균 배당 {sum(c['od'] for c in l) / n:4.2f}"


M = [c for c in C if c["main"]]
REC = [c for c in M if c["rec"]]
BANDS = ((1.0, 1.4), (1.4, 1.55), (1.55, 1.7), (1.7, 1.85), (1.85, 2.0), (2.0, 2.3), (2.3, 9))
print(f"경기 {len(rows)}, 후보 {len(C)}")
for lab, S in (("추천 픽", REC), ("메인 픽 전체", M), ("모든 후보", C)):
    print(f"\n[{lab}] 배당 구간별")
    for lo, hi in BANDS:
        print(f"  {lo:.2f}~{hi:.2f}: {agg([c for c in S if lo <= c['od'] < hi])}")

CND = {
    "추천 기준": lambda c: c["rec"],
    "메인 픽": lambda c: c["main"],
    "최종 55%+": lambda c: c["fin"] >= 0.55,
    "최종 50~55%": lambda c: 0.5 <= c["fin"] < 0.55,
    "모델−배당 +3%p": lambda c: c["p"] - c["imp"] >= 0.03,
    "모델−배당 +6%p": lambda c: c["p"] - c["imp"] >= 0.06,
    "모델−배당 0~3%p": lambda c: 0 <= c["p"] - c["imp"] < 0.03,
    "상성": lambda c: "상성" in c["pro"],
    "흐름": lambda c: "흐름" in c["pro"],
    "일정": lambda c: "일정" in c["pro"],
    "라인업": lambda c: "라인업" in c["pro"],
    "홈·원정": lambda c: "홈·원정" in c["pro"],
    "그림 3+": lambda c: len(c["pro"]) >= 3,
    "그림 4+": lambda c: len(c["pro"]) >= 4,
    "승무패": lambda c: c["mkt"] == "승무패",
    "승무패 원정": lambda c: c["mkt"] == "승무패" and c["sel"] == "a",
    "핸디": lambda c: c["mkt"] == "핸디",
    "핸디 −0.5/−1": lambda c: c["mkt"] == "핸디" and (c["line"] or 0) in (-0.5, -0.75, -1, -1.0),
    "핸디 플러스": lambda c: c["mkt"] == "핸디" and (c["line"] or 0) > 0,
    "언오버": lambda c: c["mkt"] == "언오버",
    "오버": lambda c: c["mkt"] == "언오버" and c["sel"] == "over",
    "언더": lambda c: c["mkt"] == "언오버" and c["sel"] == "under",
    "세리에B·사우디·J1": lambda c: c["comp"] in ("ita.2", "ksa.1", "jpn.1"),
    "챔피언십·A리그 빼고": lambda c: c["comp"] not in ("eng.2", "aus.1"),
}
for lo in (1.6, 1.7, 1.8):
    S = [c for c in C if c["od"] >= lo and c["comp"] != "aus.1"]
    print(f"\n========== 배당 {lo}+ (모든 후보, A리그 뺌) {agg(S)}")
    print("[하나씩]")
    for k, f in CND.items():
        print(f"  {k:16s} {agg([c for c in S if f(c)])}")
    print("[둘·셋 겹침] 40개 이상, 앞·뒤 모두 +3% 이상, 수익률 순 15개")
    out = []
    keys = list(CND)
    for n in (2, 3):
        for ks in itertools.combinations(keys, n):
            xs = [c for c in S if all(CND[k](c) for k in ks)]
            e = [c for c in xs if not c["late"]]; la = [c for c in xs if c["late"]]
            if len(xs) < 40 or len(e) < 12 or len(la) < 12:
                continue
            pe = sum(c["profit"] for c in e) / len(e); pl = sum(c["profit"] for c in la) / len(la)
            if pe >= 0.03 and pl >= 0.03:
                out.append((sum(c["profit"] for c in xs) / len(xs), ks, xs))
    out.sort(key=lambda x: -x[0])
    seen = 0
    for roi, ks, xs in out:
        print(f"  {' + '.join(ks)}: {agg(xs)}")
        seen += 1
        if seen == 15:
            break
    print(f"  (조건 묶음 {sum(1 for n in (2, 3) for _ in itertools.combinations(keys, n))}개 중 {len(out)}개 통과)")
print("\n[리그별 메인 픽 배당 1.7+]")
for c0 in sorted({c["comp"] for c in M}):
    print(f"  {COMP_KO.get(c0, c0):8s} {agg([c for c in M if c['comp'] == c0 and c['od'] >= 1.7])}")
