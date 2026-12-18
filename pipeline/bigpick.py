"""12-18 승무패 근거 시험: (2) 큰 구단 쪽 픽 (5) 무승부 — 우리 지난 경기 시험(backtest_rows)으로."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import build
from mktest import big, dec

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
ms = {m["id"]: m for m in (load(os.path.join(CACHE, "matches.json"), []) or [])}
cut = "2026-11-05"


def isrec(r):
    f = {"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "pro": r.get("pro") or [], "od": r.get("od"), "line": r.get("line")}
    p = dict(f, first=f, cl=r.get("cl"), g4=r.get("g4"), lineup=True)
    return build.rec_ok(p, r.get("comp")) or build.val_ok(p, r.get("comp"))


def agg(L):
    n = len(L)
    if not n: return "0경기"
    hit = sum(1 for x in L if x[0] > 0); miss = sum(1 for x in L if x[0] < 0)
    a = [x[1] for x in L if x[2] < cut]; b = [x[1] for x in L if x[2] >= cut]
    f = lambda v: f"{sum(v)/len(v)*100:+.1f}%" if v else "-"
    return f"{n}경기 적중 {hit/max(hit+miss,1)*100:.1f}% 수익률 {sum(x[1] for x in L)/n*100:+.1f}% (앞 {f(a)} / 뒤 {f(b)})"


def prof(res, od):
    return {1: od - 1, 0.5: (od - 1) / 2, 0: 0, -0.5: -0.5, -1: -1}[res]


G = {}
for r in rows:
    m = ms.get(r["id"])
    if not m or r.get("od") is None: continue
    hb, ab = big(m["h"]["name"]), big(m["a"]["name"])
    x = (r["res"], r["profit"], m["date"])
    rc = isrec(r)
    if hb == ab:
        k = "큰 구단 없음(또는 둘 다)"
    elif r["mkt"] == "언오버":
        k = "큰 구단 경기 · 언오버 픽"
    else:
        bs = "h" if hb else "a"
        k = "큰 구단 경기 · 큰 구단 쪽 픽" if r.get("sel") == bs else "큰 구단 경기 · 상대 쪽 픽"
        k2 = k + f" · {r['mkt']}"
        G.setdefault(k2, []).append(x)
        if rc: G.setdefault("[추천] " + k2, []).append(x)
    G.setdefault(k, []).append(x)
    if rc: G.setdefault("[추천] " + k, []).append(x)
print("[2] 큰 구단 — 우리 첫 픽")
for k in sorted(G): print(f"  {k}: {agg(G[k])}")

# 큰 구단 승 후보(승무패) — 최종 확률 구간별, 우리 픽 여부와 상관없이
C = {}
for r in rows:
    m = ms.get(r["id"]); o = r.get("odds") or {}
    if not m: continue
    hb, ab = big(m["h"]["name"]), big(m["a"]["name"])
    if hb == ab: continue
    bs = "h" if hb else "a"
    for a in r.get("alts") or []:
        if a["mkt"] != "승무패" or a["sel"] != bs or a.get("fin") is None: continue
        od = dec(o.get(bs))
        if not od: continue
        res = 1 if (r["hs"] > r["as"] if bs == "h" else r["hs"] < r["as"]) else -1
        fb = "70%+" if a["fin"] >= .7 else ("60~70%" if a["fin"] >= .6 else ("50~60%" if a["fin"] >= .5 else "50% 미만"))
        C.setdefault(fb, []).append((res, prof(res, od), m["date"]))
        if a.get("p") is not None and a.get("imp") is not None and a["p"] > a["imp"]:
            C.setdefault("모델이 배당보다 높게 봄", []).append((res, prof(res, od), m["date"]))
        else:
            C.setdefault("모델이 배당보다 낮게 봄", []).append((res, prof(res, od), m["date"]))
print("\n  큰 구단 승(승무패)에 걸면 — 최종 확률별")
for k in sorted(C): print(f"    {k}: {agg(C[k])}")

# (5) 무승부
print("\n[5] 무승부")
D = {}
for r in rows:
    m = ms.get(r["id"]); o = r.get("odds") or {}
    if not m: continue
    a = {x["sel"]: x for x in r.get("alts") or [] if x["mkt"] == "승무패"}.get("d")
    od = dec(o.get("d"))
    if not a or not od or a.get("imp") is None: continue
    res = 1 if r["hs"] == r["as"] else -1
    x = (res, prof(res, od), m["date"], a["p"], a["imp"])
    D.setdefault("전체", []).append(x)
    D.setdefault("대회 " + r["comp"], []).append(x)
    if a["imp"] >= .30: D.setdefault("배당 무 30%+", []).append(x)
    if a["imp"] >= .30 and r["comp"] == "ita.2": D.setdefault("세리에B 배당 무 30%+", []).append(x)
    if a["p"] - a["imp"] >= .03: D.setdefault("모델이 무를 배당보다 3%p+ 높게", []).append(x)
    if a["p"] - a["imp"] <= -.03: D.setdefault("모델이 무를 배당보다 3%p+ 낮게", []).append(x)
for k in sorted(D):
    L = D[k]; n = len(L)
    print(f"  {k}: {agg([y[:3] for y in L])} · 실제 무 {sum(1 for y in L if y[0] > 0)/n*100:.1f}% 모델 {sum(y[3] for y in L)/n*100:.1f}% 배당 {sum(y[4] for y in L)/n*100:.1f}%")
print("  우리 첫 픽 중 무승부 픽:", agg([(r["res"], r["profit"], ms[r["id"]]["date"]) for r in rows if r["mkt"] == "승무패" and r.get("sel") == "d" and r["id"] in ms]))
