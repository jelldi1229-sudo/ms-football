"""12-19 마핸 가능 검증 (사용자 요청: 원정이라서가 아니라 상성·맞대결 점수 차·최근 마핸 기록·결장·상대 대량 실점 등 근거를 하나씩 검증해서
'마핸까지 가능 / 승까지만(보수적)' 판단 시스템을 만들기).
대상: 백테스트 경기 중 한 팀 쪽 핸디 주 라인이 −1.5 (마핸 −1.5 = 2골 차 이상 승) 이고 배당이 있는 경기 (우리 픽과 무관하게 다 봄 → 표본 늘리기).
각 근거마다: 그 근거가 '예'일 때 실제 2골 차+ 승 비율 vs 배당이 본 확률, 마핸 수익, 앞/뒤 기간."""
import os, sys, math
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load, BIG_CLUBS
rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
ms = load(os.path.join(CACHE, "matches.json"), []) or []
cut = "2026-11-05"
def dec(a):
    try: a = float(a)
    except Exception: return None
    if not a: return None
    return 1 + (a / 100 if a > 0 else 100 / -a)
done = sorted([m for m in ms if m.get("hs") is not None and m.get("as") is not None and m.get("date")], key=lambda m: m["date"])
by_team = defaultdict(list)
for m in done:
    for s in ("h", "a"):
        tid = str((m.get(s) or {}).get("id"))
        by_team[tid].append(m)
byid = {str(m["id"]): m for m in ms}
def tgames(tid, before, n, venue=None):
    L = [m for m in by_team.get(tid, []) if m["date"] < before]
    if venue: L = [m for m in L if str(m[venue]["id"]) == tid]
    return L[-n:]
def margin(m, tid):
    return (m["hs"] - m["as"]) if str(m["h"]["id"]) == tid else (m["as"] - m["hs"])
def pois(l, k): return math.exp(-l) * l ** k / math.factorial(k)
def p2plus(lh, la, side):
    s = 0.0
    for i in range(11):
        for j in range(11):
            gd = (i - j) if side == "h" else (j - i)
            if gd >= 2: s += pois(lh, i) * pois(la, j)
    return s
C = []
for r in rows:
    o = r.get("odds") or {}
    sp = o.get("spread")
    if sp is None: continue
    if abs(sp + 1.5) < 1e-6: fav = "h"
    elif abs(sp - 1.5) < 1e-6: fav = "a"
    else: continue
    od = dec(o.get("hs" if fav == "h" else "as")); odo = dec(o.get("as" if fav == "h" else "hs"))
    if not od or not odo: continue
    imp = (1 / od) / (1 / od + 1 / odo)
    m = byid.get(str(r["id"]))
    if not m: continue
    ft, ot = str(m[fav]["id"]), str(m["a" if fav == "h" else "h"]["id"])
    d = r["date"]
    win2 = ((r["hs"] - r["as"]) if fav == "h" else (r["as"] - r["hs"])) >= 2
    f = {}
    L10 = tgames(ft, d, 10); Lv = tgames(ft, d, 8, fav)
    O10 = tgames(ot, d, 10); Ov = tgames(ot, d, 8, "a" if fav == "h" else "h")
    if len(L10) >= 6:
        w2 = sum(margin(x, ft) >= 2 for x in L10) / len(L10)
        f["강팀 최근10 마핸승 50%+"] = w2 >= 0.5; f["강팀 최근10 마핸승 30% 미만"] = w2 < 0.3
        f["강팀 최근10 경기당 득점 2+"] = sum((x["hs"] if str(x["h"]["id"]) == ft else x["as"]) for x in L10) / len(L10) >= 2.0
        f["강팀 최근10 무실점 5+"] = sum((x["as"] if str(x["h"]["id"]) == ft else x["hs"]) == 0 for x in L10) >= 5
    if len(Lv) >= 4:
        f["강팀 같은 장소(홈/원정) 마핸승 50%+"] = sum(margin(x, ft) >= 2 for x in Lv) / len(Lv) >= 0.5
    L5 = tgames(ft, d, 5)
    if len(L5) >= 4:
        f["강팀 최근5 마핸승 3+"] = sum(margin(x, ft) >= 2 for x in L5) >= 3
        f["강팀 최근5 1골 차 승 3+"] = sum(margin(x, ft) == 1 for x in L5) >= 3
    if len(O10) >= 6:
        l2 = sum(margin(x, ot) <= -2 for x in O10) / len(O10)
        f["약팀 최근10 2골+ 패 40%+"] = l2 >= 0.4; f["약팀 최근10 2골+ 패 20% 미만"] = l2 < 0.2
        f["약팀 최근10 경기당 실점 2+"] = sum((x["as"] if str(x["h"]["id"]) == ot else x["hs"]) for x in O10) / len(O10) >= 2.0
        f["약팀 최근10 무득점 4+"] = sum((x["hs"] if str(x["h"]["id"]) == ot else x["as"]) == 0 for x in O10) >= 4
    if len(Ov) >= 4:
        f["약팀 같은 장소 2골+ 패 50%+"] = sum(margin(x, ot) <= -2 for x in Ov) / len(Ov) >= 0.5
    H = [x for x in by_team.get(ft, []) if x["date"] < d and str(ot) in (str(x["h"]["id"]), str(x["a"]["id"]))][-6:]
    if len(H) >= 2:
        hm = [margin(x, ft) for x in H]
        f["맞대결 2골 차+ 승 절반+"] = sum(v >= 2 for v in hm) / len(hm) >= 0.5
        f["맞대결 강팀 못 이긴 적 있음"] = any(v <= 0 for v in hm)
        f["맞대결 평균 득실 +1.5+"] = sum(hm) / len(hm) >= 1.5
    mg = r.get("mg") or {}
    fi, oi = (0, 1) if fav == "h" else (1, 0)
    lu = mg.get("라인업")
    if lu:
        f["결장: 강팀 공격 5%+ 약해짐"] = lu[fi] <= math.log(0.95)
        f["결장: 약팀 결장으로 강팀 득점 5%+ 늘어남"] = lu[fi] >= math.log(1.05)
        f["결장: 약팀 공격 5%+ 약해짐"] = lu[oi] <= math.log(0.95)
    sc = mg.get("일정")
    if sc: f["일정: 강팀 쪽 유리"] = sc[fi] - sc[oi] > 0.01; f["일정: 강팀 쪽 불리"] = sc[fi] - sc[oi] < -0.01
    sy = mg.get("상성")
    if sy: f["상성: 강팀 쪽"] = sy[fi] - sy[oi] > 0.01
    lam = r.get("lam")
    if lam:
        p2 = p2plus(lam["h"], lam["a"], fav)
        f["모델 2골 차 승이 배당보다 5%p+ 높음"] = p2 - imp >= 0.05
        f["모델 2골 차 승이 배당보다 5%p+ 낮음"] = p2 - imp <= -0.05
        f["모델 기대 득점 차 1.5+"] = ((lam["h"] - lam["a"]) if fav == "h" else (lam["a"] - lam["h"])) >= 1.5
    f["원정 강팀"] = fav == "a"
    f["큰 구단"] = (m[fav].get("name") or "").lower() in BIG_CLUBS
    f["마핸 배당 2.0+"] = od >= 2.0
    f["우리 픽이 강팀 승"] = r["mkt"] == "승무패" and r["sel"] == fav
    C.append(dict(f=f, win=win2, od=od, imp=imp, late=d >= cut, prof=(od - 1) if win2 else -1, comp=r.get("comp")))
def st(S):
    n = len(S)
    if not n: return None
    e = [x for x in S if not x["late"]]; l = [x for x in S if x["late"]]
    roi = lambda q: sum(x["prof"] for x in q) / len(q) * 100 if q else float("nan")
    return n, sum(x["win"] for x in S) / n * 100, sum(x["imp"] for x in S) / n * 100, roi(S), roi(e), roi(l), len(e), len(l)
print("대상(한 팀 쪽 −1.5 핸디 + 배당):", len(C))
print("  전체: %d경기 실제 마핸 %.1f%% vs 배당 %.1f%% · 수익 %+.1f%% (앞 %+.1f / 뒤 %+.1f) 앞 %d 뒤 %d" % st(C))
keys = sorted({k for x in C for k in x["f"]})
print("\n[근거 하나씩: '예'일 때 / '아니오'일 때]")
for k in keys:
    Y = [x for x in C if x["f"].get(k) is True]; N = [x for x in C if x["f"].get(k) is False]
    sy, sn = st(Y), st(N)
    if sy and sy[0] >= 25:
        flag = "★" if sy[4] > 0 and sy[5] > 0 else ("▼" if sy[4] < 0 and sy[5] < 0 and sy[3] < -10 else " ")
        print(" %s %-30s 예 %3d경기 %5.1f%% vs %5.1f%% 수익 %+6.1f%% (앞 %+6.1f / 뒤 %+6.1f) | 아니오 %s" % ((flag, k) + sy[:6] + (("%d경기 %+.1f%%" % (sn[0], sn[3])) if sn else "-",)))
import json
os.makedirs("out", exist_ok=True); json.dump([dict(f=x["f"], win=x["win"], od=x["od"], imp=x["imp"], late=x["late"]) for x in C], open("out/mh3.json", "w"), ensure_ascii=False)
