"""12-20 표시 후보 8가지를 지난 경기 시험(라인업 확정 상태·마감 배당)으로 판정 (run-test 에 c8test)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import c8cond as C

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
R = []
for r in rows:
    jd = r.get("jd")
    if not jd or not r.get("od"):
        continue
    F = [{"s": x[0], "g": x[1], "o": x[2], "t": x[3]} for x in jd["f"]]
    ou = [{"d": x[0], "ref": x[1], "t": x[2]} for x in jd["ou"]]
    p = {"mkt": r["mkt"], "sel": r["sel"], "line": r.get("line"), "od": r["od"], "aligned": r.get("aligned"), "edge": r.get("edge")}
    k, c = C.conds(p, F, ou, r.get("lam"), jd.get("mT"))
    R.append({"k": k, "c": c, "res": r["res"], "od": r["od"], "date": r["date"], "draw": r["hs"] == r["as"]})
print("행", len(rows), "판정", len(R))
C.report(R, early_cut="2026-11-05", title="지난 경기 시험 (라인업 확정 상태 · 마감 배당, 2026-09-20~)")
