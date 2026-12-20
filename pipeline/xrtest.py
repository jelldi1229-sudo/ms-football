"""12-20 분석 흐름 '엇갈림' 규칙 시험 (run-test 에 xrtest).
로마–유벤투스처럼 분석 승 확률은 한쪽인데 근거(그림)는 반대쪽이 더 많을 때, 차이가 작으면 팽팽으로 보고 언오버로 넘기기.
backtest 행의 jd(그림 쪽 s, 언오버 근거 d)로 judge 를 다시 돌림."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import model as MD, judge as JD

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
CUT = "2026-11-05"
_ITEMS = []
JD.ou_part = lambda *a, **k: [dict(x) for x in _ITEMS]
SIDE0 = JD.SIDE_T


def run(r, force_e=False):
    lam = r["lam"]; o = r.get("odds") or {}
    lh, la = lam["h"], lam["a"]
    M = MD.score_matrix(lh, la)
    mk = MD.markets(M, lh, la, o)
    an = {"lam": lam, "markets": mk, "fair": MD.fair_table(M, mk),
          "factors": [{"s": x[0], "g": x[1], "t": x[1]} for x in r["jd"]["f"]]}
    _ITEMS[:] = [{"t": "", "d": x[0], "ref": x[1]} for x in r["jd"]["ou"]]
    if force_e:
        JD.SIDE_T = 9
    try:
        return JD.judge({"h": {"ko": "홈"}, "a": {"ko": "원정"}, "an": an})
    finally:
        JD.SIDE_T = SIDE0


def res_of(J, r):
    c = J.get("ch") if J else None
    if not c:
        return None
    return {"c": c["kind"], "res": JD.grade(c, r["hs"], r["as"]), "od": c.get("od"), "pm": c["pm"], "date": r["date"]}


def roi(ys):
    ys = [y for y in ys if y and y.get("od")]
    return (sum((y["od"] - 1) if y["res"] > 0 else 0 if y["res"] == 0 else -1 for y in ys) / len(ys) * 100) if ys else 0.0


def agg(xs):
    xs = [x for x in xs if x]
    n = len(xs)
    if not n:
        return "0"
    w = sum(1 for x in xs if x["res"] > 0)
    b = [x for x in xs if x.get("od")]
    e = [x for x in b if x["date"] < CUT]; l = [x for x in b if x["date"] >= CUT]
    return f"{n}경기 {w / n * 100:.1f}% 배당 있음 {len(b)} 수익 {roi(b):+.1f}% (앞 {roi(e):+.1f} / 뒤 {roi(l):+.1f})"


base = []
for r in rows:
    if not r.get("lam") or not (r.get("odds") or {}).get("h") or not r.get("jd"):
        continue
    J = run(r)
    if not J or "s1" not in J:
        continue
    s1 = J["s1"]
    fs = [x[0] for x in r["jd"]["f"]]
    wh = sum(s for s in fs if s >= 0.008); wa = sum(-s for s in fs if s <= -0.008)
    base.append({"r": r, "J": J, "side": s1["side"], "diff": abs(s1["p"][0] - s1["p"][2]), "nh": s1["nh"], "na": s1["na"], "wh": wh, "wa": wa,
                 "b": res_of(J, r)})

print("행", len(rows), "판단", len(base))
print("지금 전체(분석 흐름 픽)", agg([x["b"] for x in base]))
fav = [x for x in base if x["side"] != "e"]
def against(x, how):
    if how == "count":
        mine, other = (x["nh"], x["na"]) if x["side"] == "h" else (x["na"], x["nh"])
        return other > mine
    if how == "count2":
        mine, other = (x["nh"], x["na"]) if x["side"] == "h" else (x["na"], x["nh"])
        return other >= mine + 2
    mine, other = (x["wh"], x["wa"]) if x["side"] == "h" else (x["wa"], x["wh"])
    return other > mine
print("우세 쪽이 있는 경기", len(fav))
for how, nm in (("count", "근거 개수가 반대쪽이 더 많음"), ("count2", "반대쪽이 2개 이상 더 많음"), ("w", "근거 세기 합이 반대쪽이 더 큼")):
    print(f"\n== {nm} ==")
    for T in (0.15, 0.20, 0.25, 1.0):
        hit = [x for x in fav if x["diff"] < T and against(x, how)]
        if not hit:
            print(f"  차이 {T * 100:.0f}%p 미만: 0경기"); continue
        new = []
        for x in hit:
            J2 = run(x["r"], force_e=True)
            x["n"] = res_of(J2, x["r"])
        old_side = [x["b"] for x in hit]
        new_pick = [x["n"] for x in hit if x["n"]]
        skip = sum(1 for x in hit if not x["n"])
        # 전체: 바뀐 경기만 새 판단으로
        idset = {id(x) for x in hit}
        allv = [(x["n"] if id(x) in idset else x["b"]) for x in base]
        print(f"  차이 {T * 100:.0f}%p 미만 {len(hit)}경기")
        print(f"     원래 판단(대부분 승부 쪽): {agg(old_side)}")
        print(f"     팽팽 처리 뒤: 언오버로 {len(new_pick)} · 쉬기 {skip} → {agg(new_pick)}")
        print(f"     그 경기 원래 판단 중 언오버로 간 것 {sum(1 for x in hit if x['b'] and x['b']['c'] in ('오버', '언더'))}")
        print(f"     전체: {agg(allv)}")
# 반대로: 우세 쪽 근거가 더 많은 경우(맞는 그림) 성적
print("\n참고: 우세 쪽과 근거가 같은 쪽 vs 엇갈림 (승부 쪽 픽만)")
for nm, f in (("같은 쪽(근거 개수 우세 쪽이 많거나 같음)", lambda x: not against(x, "count")), ("엇갈림", lambda x: against(x, "count"))):
    xs = [x["b"] for x in fav if f(x) and x["b"] and x["b"]["c"] not in ("오버", "언더")]
    print(" ", nm, agg(xs))
    for lo, hi in ((0.12, 0.18), (0.18, 0.25), (0.25, 1)):
        print("     차이", lo, hi, agg([x["b"] for x in fav if f(x) and lo <= x["diff"] < hi and x["b"] and x["b"]["c"] not in ("오버", "언더")]))
