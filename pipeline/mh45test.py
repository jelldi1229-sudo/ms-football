"""마핸 라인 × 그림 수 (run-test 에 mh45test)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
from c8cond import kind
import al45 as A
R = [r for r in load(os.path.join(CACHE, "backtest_rows.json"), []) or [] if r.get("od") and r.get("comp") != "aus.1" and r["mkt"] == "핸디" and r["date"] < "2026-12-12" and kind(r) == "마핸"]
for r in R: r["l"] = r["line"] if r["sel"] == "h" else -r["line"]
CUT = "2026-11-05"
for l in (-0.5, -1.5, -2.5):
    for al in (5, 4, 3, 2, 1, 0):
        X = [r for r in R if r["l"] == l and r["aligned"] == al]
        if X: print("@@", l, al, A.st(X, CUT), "| 홈", A.st([r for r in X if r["sel"] == "h"]), "| 원정", A.st([r for r in X if r["sel"] == "a"]), "| 미적중 중 무", sum(1 for r in X if r["res"] < 0 and r["hs"] == r["as"]))
