"""지난 경기 시험 결과(cache/backtest_rows.json)에 지금 추천 기준(build.rec_ok)을 거의 그대로 대어 본다.
(라인업 뒤 바뀜 '패스'는 시험에서 알 수 없어 빼고 봄)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import build

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
rec = []
for r in rows:
    f = {"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "pro": r.get("pro") or [], "od": r.get("od"), "line": r.get("line")}
    p = dict(f, first=f, cl=r.get("cl"), g4=r.get("g4"), lineup=True)
    if build.rec_ok(p, r.get("comp")) or build.val_ok(p, r.get("comp")):
        rec.append(r)


def agg(lst):
    n = len(lst)
    if not n:
        return "0경기"
    hit = sum(1 for r in lst if r["res"] > 0); miss = sum(1 for r in lst if r["res"] < 0)
    return f"{n}경기 적중률 {hit/max(hit+miss,1)*100:.1f}% 수익률 {sum(r['profit'] for r in lst)/n*100:+.1f}%"


print("추천 기준 통과(원래+1.7+ 합침, 지금 기준):", agg(rec))
for k in ("승무패", "핸디", "언오버"):
    print("  ", k, agg([r for r in rec if r["mkt"] == k]))

# 기간 나눠 보기 (우연인지 확인)
import model as MD
ms = {m["id"]: m for m in (load(os.path.join(CACHE, "matches.json"), []) or [])}
cut = "2026-11-05"
for lab, cond in (("앞 기간(~11-04)", lambda r: ms[r["id"]]["date"] < cut), ("뒤 기간(11-05~)", lambda r: ms[r["id"]]["date"] >= cut)):
    print(f"[{lab}] 전체 {agg([r for r in rows if cond(r)])} | 추천 기준 {agg([r for r in rec if cond(r)])}")

# 12-18 승무패 확률 정확도 (경기마다 모델·최종 승무패 확률의 틀린 정도, 낮을수록 좋음)
import math
def x12(r):
    x = {a["sel"]: a for a in r.get("alts") or [] if a["mkt"] == "승무패"}
    if not all(k in x for k in "hda"): return None
    hs, as_ = r["hs"], r["as"]; k = "h" if hs > as_ else ("d" if hs == as_ else "a")
    pm = [x[c]["p"] for c in "hda"]; t = sum(pm); pm = [v / t for v in pm]
    out = {"m": -math.log(max(1e-6, pm["hda".index(k)]))}
    if all(x[c].get("imp") is not None for c in "hda"):
        q = [(x[c]["p"] + x[c]["imp"]) / 2 for c in "hda"]; t = sum(q); q = [v / t for v in q]
        out["f"] = -math.log(max(1e-6, q["hda".index(k)]))
    return out
for lab, cond in (("전체", lambda r: True), ("앞", lambda r: ms[r["id"]]["date"] < cut), ("뒤", lambda r: ms[r["id"]]["date"] >= cut)):
    L = [v for v in (x12(r) for r in rows if cond(r)) if v]
    F = [v["f"] for v in L if "f" in v]
    print(f"승무패 틀린 정도 [{lab}] 모델 {sum(v['m'] for v in L)/len(L):.4f} ({len(L)}경기) 최종 {sum(F)/max(len(F),1):.4f}")

# 12-19 언오버·핸디 확률 정확도 (모델 / 모델+배당 반반)
def bin_ll(r, mkt, sel_yes):
    a = {x["sel"]: x for x in r.get("alts") or [] if x["mkt"] == mkt}
    if sel_yes not in a or a[sel_yes].get("line") is None:
        return None
    ln = a[sel_yes]["line"]
    if (ln * 2) % 2 != 1:
        return None
    hs, as_ = r["hs"], r["as"]
    y = (hs + as_ > ln) if mkt == "언오버" else (hs - as_ + ln > 0)
    p = a[sel_yes]["p"]; q = a[sel_yes].get("imp")
    other = "under" if mkt == "언오버" else "a"
    if other in a and a[other].get("p") is not None:
        p = p / (p + a[other]["p"])
        if q is not None and a[other].get("imp") is not None:
            q = q / (q + a[other]["imp"])
    out = {"m": -math.log(max(1e-6, p if y else 1 - p))}
    if q is not None:
        f = (p + q) / 2
        out["f"] = -math.log(max(1e-6, f if y else 1 - f)); out["q"] = -math.log(max(1e-6, q if y else 1 - q))
    return out
for mkt, sy in (("언오버", "over"), ("핸디", "h")):
    for lab, cond in (("전체", lambda r: True), ("앞", lambda r: ms[r["id"]]["date"] < cut), ("뒤", lambda r: ms[r["id"]]["date"] >= cut)):
        L = [v for v in (bin_ll(r, mkt, sy) for r in rows if cond(r)) if v]
        F = [v for v in L if "f" in v]
        print(f"{mkt} 틀린 정도 [{lab}] 모델 {sum(v['m'] for v in L)/max(len(L),1):.4f} ({len(L)}경기) 최종 {sum(v['f'] for v in F)/max(len(F),1):.4f} 배당 {sum(v['q'] for v in F)/max(len(F),1):.4f}")
