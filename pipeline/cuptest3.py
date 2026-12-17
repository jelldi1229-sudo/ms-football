"""컵대회: 1부 팀 있는 경기 중 '승무패도 아니고 65% 미만'인 나머지에서, 같이 겹치면 잘 맞는 상황 찾기 (12-17 사용자 요청). cuptest2를 불러 같은 행을 씀."""
import os, sys, itertools
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cuptest2 as C

rows = C.rows; agg = C.agg
H = [r for r in rows if r["best"] <= 2]
BASE = [r for r in H if r["mkt"] == "승무패" or r["fin"] >= 0.65]
R = [r for r in H if not (r["mkt"] == "승무패" or r["fin"] >= 0.65)]
print("\n\n===== 3차 =====")
print("기본(1부 있음 + 승무패 또는 65%+)", agg(BASE))
print("나머지(1부 있음, 핸디·언오버 65% 미만)", agg(R))
CND = {
    "상성 픽 쪽": lambda r: "상성" in r["pro"],
    "상성+흐름/일정": lambda r: "상성" in r["pro"] and ("흐름" in r["pro"] or "일정" in r["pro"]),
    "흐름 픽 쪽": lambda r: "흐름" in r["pro"],
    "일정 픽 쪽": lambda r: "일정" in r["pro"],
    "라인업 픽 쪽": lambda r: "라인업" in r["pro"],
    "같은 방향 3+": lambda r: r["aligned"] >= 3,
    "같은 방향 4+": lambda r: r["aligned"] >= 4,
    "최종 60~65%": lambda r: r["fin"] >= 0.6,
    "최종 55% 미만": lambda r: r["fin"] < 0.55,
    "핸디": lambda r: r["mkt"] == "핸디",
    "언오버": lambda r: r["mkt"] == "언오버",
    "언더": lambda r: r["mkt"] == "언오버" and r.get("sel") == "under",
    "오버": lambda r: r["mkt"] == "언오버" and r.get("sel") == "over",
    "핸디 ±0.5~1": lambda r: r["mkt"] == "핸디" and abs(r.get("line") or 0) <= 1,
    "핸디 ±1.5+": lambda r: r["mkt"] == "핸디" and abs(r.get("line") or 0) >= 1.5,
    "핸디 마이너스(강팀 쪽)": lambda r: r["mkt"] == "핸디" and (r.get("line") or 0) < 0,
    "핸디 플러스(약팀 쪽)": lambda r: r["mkt"] == "핸디" and (r.get("line") or 0) > 0,
    "픽이 1부 팀, 상대 1부 아님": lambda r: r["pickteam"] is not None and r["pickteam"] <= 2 and r["worst"] >= 3,
    "픽이 더 강한 쪽": lambda r: r["pickteam"] is not None and r["pickteam"] == r["best"],
    "픽이 더 약한 쪽": lambda r: r["pickteam"] is not None and r["pickteam"] > r["best"],
    "둘 다 1부": lambda r: r["worst"] <= 2,
    "1부 vs 2부·그 밖": lambda r: r["worst"] >= 3,
    "1부 상위권 있음": lambda r: r["best"] == 0,
    "빅5 팀 있음": lambda r: r["big5"],
    "홈 픽": lambda r: r.get("sel") == "h",
    "원정 픽": lambda r: r.get("sel") == "a",
}
print("\n[하나씩] (나머지 안에서)")
res = {}
for k, f in CND.items():
    xs = [r for r in R if f(r)]; res[k] = xs
    print(f"  {k:22s} {agg(xs)}")
print("\n[둘 겹침] 30경기 이상, 두 시즌 모두 + 인 것만")
def ok(xs):
    e = [r for r in xs if r["date"] < C.cut]; l = [r for r in xs if r["date"] >= C.cut]
    if len(xs) < 30 or len(e) < 8 or len(l) < 8:
        return None
    pe = sum(r["profit"] for r in e) / len(e); pl = sum(r["profit"] for r in l) / len(l)
    return (pe > 0 and pl > 0, pe, pl)
for a, b in itertools.combinations(CND, 2):
    xs = [r for r in R if CND[a](r) and CND[b](r)]
    o = ok(xs)
    if o and o[0]:
        print(f"  {a} + {b}: {agg(xs)}")
print("\n[대회별 나머지]")
for c in sorted({r['comp'] for r in R}):
    print(f"  {C.ALL_COMP_KO.get(c, c):10s} {agg([r for r in R if r['comp'] == c])}")
