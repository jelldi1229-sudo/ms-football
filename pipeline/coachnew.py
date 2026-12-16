"""감독 시험 한 번에: ① 감독 상성 2차(coachtest) ② 새 감독 부임 직후 효과. 먼저 backtest.py."""
import os, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MODEL, load, parse_utc
import model as MD
import coachtest

if os.environ.get("PART") != "2":
    print("=" * 20, "① 감독 상성 2차", "=" * 20)
    coachtest.main("2026-07-01")

print("\n" + "=" * 20, "② 새 감독 부임 직후", "=" * 20)
ms = load(os.path.join(CACHE, "matches.json")); C = load(os.path.join(MODEL, "coach.json"), {}) or {}
games = sorted([m for m in ms if m["done"] and m.get("hs") is not None and m["id"] in C], key=lambda m: m["date"])
key = lambda nm, cid: str(cid) if cid else "n:" + str(nm)
last = {}; streak = defaultdict(int); prev_form = {}
recs = []   # (경기 번호, 쪽, 부임 몇 번째 경기, 시즌 구분, 결과, 배당 확률, 배당)
hist = defaultdict(list)
for m in games:
    c = C[m["id"]]; t = parse_utc(m["date"])
    for side, tid, ck in (("h", (m["h"] or {}).get("id") if isinstance(m["h"], dict) else m["h"], key(c[0], c[1])), ("a", (m["a"] or {}).get("id") if isinstance(m["a"], dict) else m["a"], key(c[2], c[3]))):
        pv = last.get(tid)
        if pv is None:
            streak[tid] = 99    # 처음 보는 팀은 '부임 직후' 아님
        elif pv[0] != ck and (t - pv[1]).days < 60:
            streak[tid] = 1; prev_form[tid] = hist[tid][-5:]
        else:
            streak[tid] += 1
        last[tid] = (ck, t)
        res = (m["hs"] > m["as"]) - (m["hs"] < m["as"]); res = res if side == "h" else -res
        hist[tid].append(res)
        if streak[tid] <= 8:
            s = MD.summ(m["id"]) or {}; o = s.get("odds") or {}
            ps = [MD.am_to_p(o.get(k)) for k in ("h", "d", "a")]
            if all(ps):
                tot = sum(ps); p = (ps[0] if side == "h" else ps[2]) / tot
                dec = 1 / (ps[0] if side == "h" else ps[2])
                pf = prev_form.get(tid) or []
                po = (ps[2] if side == "h" else ps[0]) / tot; deco = 1 / (ps[2] if side == "h" else ps[0])
                recs.append({"k": streak[tid], "side": side, "w": res == 1, "nl": res >= 0, "l": res == -1, "p": p, "dec": dec, "po": po, "deco": deco, "t": t, "bad": len(pf) >= 3 and sum(x == 1 for x in pf) <= 1, "comp": m["comp"], "tid": tid, "ck": ck})
print("부임 직후 1~8번째 경기(배당 있음)", len(recs), "· 감독 바뀐 횟수", sum(1 for r in recs if r["k"] == 1))
def show(name, R):
    if len(R) < 20: print(f"  {name}: {len(R)}경기(적음)"); return
    n = len(R); w = sum(r["w"] for r in R); e = sum(r["p"] for r in R); var = sum(r["p"]*(1-r["p"]) for r in R)
    roi = sum((r["dec"]-1) if r["w"] else -1 for r in R) / n * 100
    print(f"  {name}: {n}경기 · 승 {w/n*100:.1f}% vs 배당 {e/n*100:.1f}% (z={(w-e)/var**.5:+.2f}) · 안 짐 {sum(r['nl'] for r in R)/n*100:.0f}% · 승 걸면 수익률(덤 포함 배당) {roi:+.1f}%")
for a, b in ((1, 1), (1, 3), (1, 5), (2, 5), (6, 8)):
    show(f"부임 {a}~{b}번째 경기", [r for r in recs if a <= r["k"] <= b])
show("부임 1~5번째 · 홈", [r for r in recs if r["k"] <= 5 and r["side"] == "h"]); show("부임 1~5번째 · 원정", [r for r in recs if r["k"] <= 5 and r["side"] == "a"])
show("부임 1~5번째 · 전 감독 마지막 5경기 1승 이하였던 팀", [r for r in recs if r["k"] <= 5 and r["bad"]])
import datetime as dt
cut = dt.datetime(2025, 7, 1, tzinfo=dt.timezone.utc)
show("부임 1~5번째 · 2025-07 전", [r for r in recs if r["k"] <= 5 and r["t"] < cut]); show("부임 1~5번째 · 2025-07 뒤", [r for r in recs if r["k"] <= 5 and r["t"] >= cut])

# 상대 쪽에 걸면 + 진짜 부임(같은 감독이 5경기 이상 이어서 맡음)만
print("\n[상대 팀 승에 걸면]")
run = defaultdict(int)
for r in recs: run[(r["tid"], r["ck"])] = max(run[(r["tid"], r["ck"])], r["k"])
def opp(name, R):
    if len(R) < 20: print(f"  {name}: {len(R)}경기(적음)"); return
    n = len(R); l = sum(r["l"] for r in R); e = sum(r["po"] for r in R)
    roi = sum((r["deco"]-1) if r["l"] else -1 for r in R) / n * 100
    print(f"  {name}: {n}경기 · 상대 승 {l/n*100:.1f}% vs 배당 {e/n*100:.1f}% · 상대 승 걸면 수익률(덤 포함) {roi:+.1f}%")
opp("부임 1~3번째", [r for r in recs if r["k"] <= 3]); opp("부임 1~5번째", [r for r in recs if r["k"] <= 5])
real = [r for r in recs if run[(r["tid"], r["ck"])] >= 8]
print("같은 감독이 8경기 이상 이어 맡은 '진짜 부임'만:", sum(1 for r in real if r["k"] == 1), "번")
show("진짜 부임 1~3번째", [r for r in real if r["k"] <= 3]); show("진짜 부임 1~5번째", [r for r in real if r["k"] <= 5])
opp("진짜 부임 1~5번째", [r for r in real if r["k"] <= 5])
fake = [r for r in recs if run[(r["tid"], r["ck"])] < 5]
show("잠깐 맡은 감독(대행·징계 등) 경기", fake)
