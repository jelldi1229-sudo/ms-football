"""12-18 홈 '오늘의 조합' 강승부·중승부·금액조절을 지난 경기 회차마다 다시 만들어 조합 성적 보기."""
import os, sys, datetime as dt
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, NOSTAT, CUPS, load
import build

rows = [r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("od") and r.get("comp") not in CUPS]
ms = {m["id"]: m for m in (load(os.path.join(CACHE, "matches.json"), []) or [])}
cut = "2026-11-05"


def bday(s):
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00")) + dt.timedelta(hours=-1)
    return (t.date() + dt.timedelta(days=1)).isoformat()


def rec(r, odds_rule):
    f = {"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "pro": r.get("pro") or [],
         "od": r.get("od") if odds_rule else None, "line": r.get("line")}
    p = dict(f, first=f, cl=r.get("cl"), g4=r.get("g4"), lineup=True)
    if r.get("comp") in NOSTAT: return False
    return build.rec_ok(p, r.get("comp"))


def tier(r):
    fin, al, pro = r["fin"], r.get("aligned") or 0, r.get("pro") or []
    if fin >= .7 or (fin >= .65 and al >= 4): return "s"
    if fin >= .6 and all(x in pro for x in ("상성", "흐름", "일정")): return "m"
    return "a"


def ret(r):
    return {1: r["od"], 0.5: (r["od"] + 1) / 2, 0: 1, -0.5: 0.5, -1: 0}[r["res"]]


def run(nm, odds_rule):
    D = defaultdict(list)
    for r in rows:
        m = ms.get(r["id"])
        if m and rec(r, odds_rule):
            D[bday(m["date"])].append(dict(r, t=tier(r)))
    out = {"s": [], "m": [], "a": []}; legs = {"s": [], "m": [], "a": []}
    for d in sorted(D):
        P = sorted(D[d], key=lambda r: -r["fin"])
        S = [r for r in P if r["t"] == "s"]; M = [r for r in P if r["t"] == "m"]; A = [r for r in P if r["t"] == "a"]
        used = set()
        s2 = S[:2] if len(S) >= 2 else None
        if s2: used |= {r["id"] for r in s2}
        m2 = M[:2] if len(M) >= 2 else None
        sub = None
        if m2:
            used |= {r["id"] for r in m2}
            sub = next((r for r in P if r["id"] not in used), None)
            if sub: used.add(sub["id"])
        a2 = [r for r in A if r["id"] not in used]; aa = a2[:2] if len(a2) >= 2 else None
        for k, L in (("s", s2), ("m", (m2 + [sub]) if m2 and sub else m2), ("a", aa)):
            if not L: continue
            R = 1
            for r in L: R *= ret(r)
            od = 1
            for r in L: od *= r["od"]
            out[k].append((R, d, od)); legs[k] += [(r["res"], d) for r in L]
    print(f"\n[{nm}] 회차 {len(D)}개")
    for k, lab in (("s", "강승부 (두 폴더)"), ("m", "중승부 (두 폴더 + 서브)"), ("a", "금액조절 (두 폴더)")):
        L = out[k]
        if not L: print(f"  {lab}: 없음"); continue
        n = len(L); w = sum(1 for x in L if x[0] > 1); z = sum(1 for x in L if x[0] == 0)
        f = lambda v: f"{(sum(x[0] for x in v)/len(v)-1)*100:+.1f}%" if v else "-"
        e = [x for x in L if x[1] < cut]; b = [x for x in L if x[1] >= cut]
        lg = legs[k]; lh = sum(1 for x in lg if x[0] > 0); lm = sum(1 for x in lg if x[0] < 0)
        print(f"  {lab}: {n}회 중 {w}회 적중({w/n*100:.0f}%), 모두 잃음 {z}회, 수익률 {f(L)} (앞 {f(e)} / 뒤 {f(b)}), 평균 총 배당 {sum(x[2] for x in L)/n:.2f}")
        print(f"     낱개 픽 {len(lg)}개 {lh}적중 {lm}미적중 ({lh/max(lh+lm,1)*100:.1f}%)")


run("홈 지금 기준 (배당 1.55~1.70 안 뺌)", False)
run("추천 탭 기준 (배당 1.55~1.70 뺌)", True)
