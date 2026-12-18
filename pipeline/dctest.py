"""12-19 반대쪽 +0.5(승 또는 무) 후보 넣기 시험 (사용자: 앤트워프–뢰번, 상성이 앤트워프 홈 우세인데 뢰번 +0.5 픽).
지금 핸디 후보는 배당 주 라인 하나뿐 → 홈 기준 −0.5 경기면 '원정 +0.5'만 있고 '홈 +0.5(홈 승 또는 무)'는 후보가 아님.
승무패 배당으로 '승 또는 무'를 만들어 후보에 넣으면 어떤지."""
import os, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import build
rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
cut = "2026-11-05"
def dec(a):
    try: a = float(a)
    except Exception: return None
    if not a: return None
    return 1 + (a / 100 if a > 0 else 100 / -a)
def x12(r):
    d = {a["sel"]: a for a in (r.get("alts") or []) if a["mkt"] == "승무패"}
    return d if all(k in d for k in "hda") else None
def dc_cands(r):
    X = x12(r); o = r.get("odds") or {}
    if not X: return []
    line = None
    for a in r.get("alts") or []:
        if a["mkt"] == "핸디": line = a.get("line"); break
    out = []
    for s, w in (("h", "h"), ("a", "a")):
        if line is not None and ((s == "h" and abs(line - 0.5) < 1e-6) or (s == "a" and abs(line + 0.5) < 1e-6)):
            continue   # 이미 같은 후보(+0.5)가 있음
        dw, dd = dec(o.get(w)), dec(o.get("d"))
        if not dw or not dd: continue
        od = 1 / (1 / dw + 1 / dd)
        p = X[w]["p"] + X["d"]["p"]; imp = (X[w].get("imp") or 0) + (X["d"].get("imp") or 0)
        if not imp: continue
        g = (r.get("gdir") or {}).get(f"핸디:{s}") or (r.get("gdir") or {}).get(f"승무패:{s}") or []
        out.append({"mkt": "핸디", "sel": s, "dc": True, "p": p, "imp": imp, "fin": 0.5 * p + 0.5 * imp, "od": od, "pro": g})
    return out
def dc_res(s, r):
    return 1 if (r["hs"] >= r["as"] if s == "h" else r["as"] >= r["hs"]) else -1
def show(name, L):
    n = len(L)
    if not n: print(f"  {name}: 0"); return
    hit = sum(x[0] > 0 for x in L); miss = sum(x[0] < 0 for x in L)
    e = [x for x in L if not x[2]]; l = [x for x in L if x[2]]
    roi = lambda q: f"{sum(x[1] for x in q)/len(q)*100:+.1f}" if q else "-"
    print(f"  {name}: {n}경기 {hit/max(1,hit+miss)*100:.1f}% 수익 {roi(L)}% (앞 {roi(e)} / 뒤 {roi(l)})")
def run(name, choose):
    allp, chg_new, chg_old, rec = [], [], [], []
    for r in rows:
        late = r["date"] >= cut
        c = choose(r)
        if c:
            res = dc_res(c["sel"], r); prof = c["od"] - 1 if res > 0 else -1
            chg_new.append((res, prof, late)); chg_old.append((r["res"], r["profit"], late))
            allp.append((res, prof, late)); f = c
        else:
            allp.append((r["res"], r["profit"], late)); f = {"mkt": r["mkt"], "sel": r["sel"], "fin": r["fin"], "p": r["p"], "pro": r.get("pro") or [], "od": r["od"]}
            res, prof = r["res"], r["profit"]
        ok = build.rec_ok(dict(f, first=f, cl=r.get("cl"), g4=(None if c else r.get("g4")), lineup=True), r.get("comp"))
        if ok: rec.append((res, prof, late))
    print(f"\n[{name}]"); show("전체", allp); show("바뀐 경기 · 새 픽", chg_new); show("바뀐 경기 · 원래 픽", chg_old); show("추천 기준", rec)
run("지금 (바꾸지 않음)", lambda r: None)
for m in (0.0, 0.02, 0.04):
    def ch(r, m=m):
        C = [c for c in dc_cands(r) if c["od"] >= 1.2 and c["fin"] > r["fin"] + m]
        return max(C, key=lambda c: c["fin"]) if C else None
    run(f"승 또는 무 후보 넣기 (원래 픽보다 {int(m*100)}%p+ 높을 때)", ch)
def ch_h2h(r):
    C = [c for c in dc_cands(r) if c["od"] >= 1.2 and "상성" in c["pro"] and "상성" not in (r.get("pro") or []) and c["fin"] > r["fin"] - 0.03]
    return max(C, key=lambda c: c["fin"]) if C else None
run("상성 쪽 '승 또는 무' (지금 픽에 상성이 없고, 최종 확률 차이 3%p 안)", ch_h2h)
def ch_h2h2(r):
    C = [c for c in dc_cands(r) if c["od"] >= 1.2 and "상성" in c["pro"] and "상성" not in (r.get("pro") or [])]
    return max(C, key=lambda c: c["fin"]) if C else None
run("상성 쪽 '승 또는 무' (지금 픽에 상성이 없으면 무조건)", ch_h2h2)
# 지금 픽이 '+0.5' 핸디인데 모델은 반대 팀이 더 이길 거라 본 경우 (앤트워프–뢰번 같은 모양)
def ch_flip(r):
    if r["mkt"] != "핸디" or r.get("line") is None: return None
    X = x12(r)
    if not X: return None
    mine = r["sel"]; oth = "a" if mine == "h" else "h"
    my_line = r["line"] if mine == "h" else -r["line"]
    if abs(my_line - 0.5) > 1e-6: return None
    if X[oth]["p"] <= X[mine]["p"]: return None
    C = [c for c in dc_cands(r) if c["sel"] == oth and c["od"] >= 1.2]
    return C[0] if C else None
run("지금 픽이 '+0.5'인데 모델은 상대가 더 이긴다고 볼 때 → 상대 '승 또는 무'", ch_flip)
n_flip = sum(1 for r in rows if ch_flip(r)); print("  (해당 경기", n_flip, ")")
# 12-19 사용자 설명: 두 팀 +0.5 배당이 비슷하면, 승 또는 무를 할 가능성이 더 큰 팀의 +0.5가 낫다 (배당 비슷할 때만)
def ch_same(r, gap=0.10, need_h2h=False, need_fin=True):
    if r["mkt"] != "핸디" or r.get("line") is None: return None
    mine = r["sel"]; my_line = r["line"] if mine == "h" else -r["line"]
    if abs(my_line - 0.5) > 1e-6: return None
    oth = "a" if mine == "h" else "h"
    C = [c for c in dc_cands(r) if c["sel"] == oth and abs(c["od"] - r["od"]) <= gap]
    if not C: return None
    c = C[0]
    if need_fin and c["fin"] <= r["fin"]: return None
    if need_h2h and "상성" not in c["pro"]: return None
    return c
for gap in (0.05, 0.10, 0.15):
    run(f"두 팀 +0.5 배당 차이 {gap} 안 + 상대 +0.5 최종 확률이 더 높음 → 상대 +0.5", lambda r, g=gap: ch_same(r, g))
    print("  (해당 경기", sum(1 for r in rows if ch_same(r, gap)), ")")
run("두 팀 +0.5 배당 차이 0.10 안 + 상대 +0.5가 상성 쪽 + 최종 확률 더 높음", lambda r: ch_same(r, 0.10, True))
print("  (해당 경기", sum(1 for r in rows if ch_same(r, 0.10, True)), ")")
run("두 팀 +0.5 배당 차이 0.10 안 + 상대 +0.5가 상성 쪽 (확률 상관없이)", lambda r: ch_same(r, 0.10, True, False))
print("  (해당 경기", sum(1 for r in rows if ch_same(r, 0.10, True, False)), ")")
# 두 팀 +0.5 배당이 비슷한 경기 전체에서: 어느 쪽 +0.5가 더 맞았나
S = [(r, ch_same(r, 0.10, False, False)) for r in rows]
S = [(r, c) for r, c in S if c]
print("\n[두 팀 +0.5 배당 차이 0.10 안인 경기", len(S), "]")
for name, f in (("우리 +0.5 픽", lambda r, c: (r["res"], r["profit"])), ("상대 +0.5", lambda r, c: (dc_res(c["sel"], r), (c["od"] - 1) if dc_res(c["sel"], r) > 0 else -1))):
    L = [f(r, c) + (r["date"] >= cut,) for r, c in S]; show(name, L)
