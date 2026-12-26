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
print("\n@@ 12-12 전 경기만 (실제 분석 경기와 안 겹치게)")
R0 = [x for x in R if x["date"] < "2026-12-12"]
print("@@ 남은 경기", len(R0), "마지막 날짜", max(x["date"] for x in R)[:10])
for al in ((4, 5), (5,), (4,), (3,)):
    X = [x for x in R0 if x["al"] in al]
    print("@@", al, A.st(X, CUT))
    for kk in (None, "플핸", "승", "마핸", "오버", "언더"):
        Y = [x for x in X if kk is None or x["k"] == kk]
        print("@@  ", kk or "모두", A.st(Y, CUT))
        for n in ("모델−배당 0 미만%p", "모델−배당 0~4%p", "모델−배당 4~8%p", "모델−배당 8~12%p", "모델−배당 12+%p", "배당도 55%+ 로 봄", "배당은 55% 미만",
                  "반대: 맞대결 경기 내용", "반대: 상대·우리 연승무패", "우리 편: 흐름 주축 빠짐", "우리 편: 맞대결 연속 기록", "가장 큰 그림: 상성", "강한 그림: 상성",
                  "0.03+ 그림 0개", "0.03+ 그림 1개", "반대 근거 보통"):
            Z = [x for x in Y if n in x["o"]]
            if len(Z) >= 8: print("@@      ", n, A.st(Z, CUT))
