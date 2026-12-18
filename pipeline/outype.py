"""12-18 언오버 첫 픽인데 다른 종류(승무패·핸디) 최고 후보와 최종 확률 차이가 작으면 그쪽을 고르면? (backtest 뒤, BT_GDIR=1)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import build

rows = [r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("alts") and r.get("odds") and r.get("od")]
cut = "2026-11-05"


def dec(am):
    if am in (None, 0): return None
    am = float(am); return 1 + (am / 100 if am > 0 else 100 / -am)


def alt_od(a, o):
    k = a["sel"] if a["mkt"] == "승무패" else (("hs" if a["sel"] == "h" else "as") if a["mkt"] == "핸디" else a["sel"])
    return dec(o.get(k))


def prof(res, od):
    return {1: od - 1, 0.5: (od - 1) / 2, 0: 0, -0.5: -0.5, -1: -1}[res]


def cand(r):
    """다른 종류 중 최종 확률 가장 높은 후보 (배당 있고, 승무패 1.20 미만 뺌)"""
    best = None
    for a in r["alts"]:
        if a["mkt"] == "언오버" or a.get("fin") is None: continue
        od = alt_od(a, r["odds"])
        if not od or (a["mkt"] == "승무패" and od < 1.2): continue
        if a["mkt"] == "핸디" and a.get("line") is None: continue
        if best is None or a["fin"] > best[0]["fin"]: best = (a, od)
    return best


def is_rec(r, f, pro):
    f = dict(f, pro=pro or [])
    try:
        cl = build.close_gap(f, {"alts": r["alts"]})
    except Exception:
        cl = r.get("cl")
    p = dict(f, first=f, cl=cl, g4=r.get("g4"), lineup=True)
    return build.rec_ok(p, r.get("comp")) or build.val_ok(p, r.get("comp"))


def agg(L):
    n = len(L)
    if not n: return "0경기"
    hit = sum(1 for x in L if x[0] > 0); miss = sum(1 for x in L if x[0] < 0)
    a = [x[1] for x in L if x[2] < cut]; b = [x[1] for x in L if x[2] >= cut]
    f = lambda v: f"{sum(v)/len(v)*100:+.1f}%" if v else "-"
    return f"{n}경기 적중 {hit/max(hit+miss,1)*100:.1f}% 수익률 {sum(x[1] for x in L)/n*100:+.1f}% (앞 {f(a)} / 뒤 {f(b)})"


def main_of(r):
    f = {"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "od": r.get("od"), "line": r.get("line")}
    return f, (r["res"], r["profit"], r["date"]), r.get("pro") or []


ou = [r for r in rows if r["mkt"] == "언오버"]
print(f"전체 {len(rows)}경기, 언오버 첫 픽 {len(ou)}경기:", agg([main_of(r)[1] for r in ou]))
gaps = []
for r in ou:
    c = cand(r)
    if c: gaps.append(r["fin"] - c[0]["fin"])
gaps.sort()
print("  다른 종류와 차이 중앙값", round(gaps[len(gaps) // 2] * 100, 1), "%p")

for d in (None, 0.01, 0.02, 0.03, 0.05, 0.08):
    allp, recp, sw_keep, sw_new = [], [], [], []
    for r in rows:
        f, x, pro = main_of(r)
        c = cand(r) if r["mkt"] == "언오버" and d is not None else None
        if c and r["fin"] - c[0]["fin"] <= d:
            a, od = c
            res = build.settle(a, r["hs"], r["as"])
            if res is None:
                c = None
            else:
                sw_keep.append(x)
                x = (res, prof(res, od), r["date"])
                sw_new.append(x)
                f = {"mkt": a["mkt"], "sel": a["sel"], "fin": a["fin"], "p": a.get("p"), "od": od, "line": a.get("line")}
                pro = (r.get("gdir") or {}).get(f"{a['mkt']}:{a['sel']}") or []
        allp.append(x)
        if is_rec(r, f, pro): recp.append(x)
    lab = "지금(언오버 그대로)" if d is None else f"차이 {d*100:.0f}%p 안이면 바꿈"
    print(f"\n[{lab}]")
    print("  전체 첫 픽:", agg(allp))
    print("  추천(원래+1.7+):", agg(recp))
    if sw_keep:
        print(f"  바뀐 {len(sw_keep)}경기 — 언오버 그대로였다면:", agg(sw_keep))
        print(f"                     바꾼 픽:", agg(sw_new))
