"""지난 경기에서 그림 4/5·5/5 픽의 조건별 성적 (run-test 에 al45test)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import al45 as A
R = []
for r in load(os.path.join(CACHE, "backtest_rows.json"), []) or []:
    jd = r.get("jd")
    if not jd or not r.get("od") or r.get("comp") == "aus.1": continue
    F = [{"s": x[0], "g": x[1], "o": x[2], "t": x[3]} for x in jd["f"]]
    k, o, _ = A.feats({q: r.get(q) for q in ("mkt", "sel", "line", "od", "aligned", "edge", "fin", "imp")}, F)
    R.append({"k": k, "o": o, "al": r.get("aligned"), "res": r["res"], "od": r["od"], "date": r["date"], "draw": r["hs"] == r["as"]})
CUT = "2026-11-05"
print("행", len(R), R and {k: v for k, v in R[0].items() if k != "o"})
for al in ((4, 5), (5,), (4,), (3,)):
    X = [x for x in R if x["al"] in al]
    print(f"\n##### 그림 {al} 전체 {A.st(X, CUT)}")
    for kk in (None, "플핸", "승", "마핸", "오버", "언더"):
        Y = [x for x in X if kk is None or x["k"] == kk]
        if al != (4, 5) and kk: continue
        print(f"--- {kk or '모든 종류'} {A.st(Y, CUT)}")
        for n in sorted({n for x in Y for n in x["o"]}):
            Z = [x for x in Y if n in x["o"]]
            if len(Z) >= 15: print(f"  {n}: {A.st(Z, CUT)}")
