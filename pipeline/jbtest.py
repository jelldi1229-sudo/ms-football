"""12-19 분석 흐름 판단(judge.py) 지난 경기 시험 (run-test 에 jbtest). 언오버 근거(홈·원정·흐름 기록)는 행에 없어서 승부 쪽만 봄."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import model as MD, judge as JD

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
CUT = "2026-11-05"
R = []
for r in rows:
    lam = r.get("lam"); o = r.get("odds") or {}
    if not lam or not o.get("h"):
        continue
    lh, la = lam["h"], lam["a"]
    M = MD.score_matrix(lh, la)
    mk = MD.markets(M, lh, la, o)
    fair = MD.fair_table(M, mk)
    d = {"h": {"ko": "홈"}, "a": {"ko": "원정"}, "an": {"lam": lam, "markets": mk, "fair": fair}}
    J = JD.judge(d)
    c = J.get("ch")
    st = J.get("strong")
    if st:
        rs = JD.grade(st, r["hs"], r["as"])
        R.append({"k": "강승부", "c": "강승부 승", "res": rs, "od": st["od"], "pm": st["pm"], "pk": st["pk"], "date": r["date"], "diff": 0, "wod": None})
    diff = J["s1"]["p"][0] - J["s1"]["p"][2]
    if not c:
        R.append({"k": J["kind"], "c": None, "date": r["date"]}); continue
    res = JD.grade(c, r["hs"], r["as"])
    R.append({"k": J["kind"], "c": c["kind"], "res": res, "od": c["od"], "pm": c["pm"], "pk": c["pk"], "date": r["date"], "diff": abs(diff),
              "wod": J["od"][0 if J["s1"]["side"] == "h" else 2] if J["s1"]["side"] != "e" else None})


def agg(xs):
    xs = [x for x in xs if x.get("c")]
    n = len(xs)
    if not n:
        return "0"
    w = sum(1 for x in xs if x["res"] > 0)
    b = [x for x in xs if x.get("od")]
    def roi(ys):
        return sum((y["od"] - 1) if y["res"] > 0 else 0 if y["res"] == 0 else -1 for y in ys) / len(ys) * 100 if ys else 0
    e = [x for x in b if x["date"] < CUT]; l = [x for x in b if x["date"] >= CUT]
    pk = [x["pk"] for x in xs if x.get("pk") is not None]
    return (f"{n}경기 {w / n * 100:.1f}% (분석 {sum(x['pm'] for x in xs) / n * 100:.0f}% 배당 {sum(pk) / len(pk) * 100 if pk else 0:.0f}%) "
            f"배당 있음 {len(b)} 수익 {roi(b):+.1f}% (앞 {roi(e):+.1f} / 뒤 {roi(l):+.1f})")


print("전체", len(R), "판단 있음", agg([x for x in R if x.get("c") != "강승부 승"]), "| 쉬기·배당 없음", sum(1 for x in R if not x.get("c")))
print("강승부 승리 픽(따로 표시, 위 전체엔 안 섞음)", agg([x for x in R if x.get("c") == "강승부 승"]))
for k in ("역배 승", "플핸", "승", "마핸", "상대 플핸", "오버", "언더"):
    print(" ", k, agg([x for x in R if x.get("c") == k]))
print("승 그대로: 우세 정도별")
for lo, hi in ((0.12, 0.18), (0.18, 0.25), (0.25, 0.35), (0.35, 1)):
    print("  ", lo, hi, agg([x for x in R if x.get("c") == "승" and lo <= x["diff"] < hi]))
print("승 그대로: 배당별")
for lo, hi in ((1.5, 1.7), (1.7, 2.0), (2.0, 2.4), (2.4, 9)):
    print("  ", lo, hi, agg([x for x in R if x.get("c") == "승" and lo <= (x["od"] or 0) < hi]))
