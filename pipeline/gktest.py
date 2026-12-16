"""골키퍼 시험: ① 선방률이 경기마다 이어지는지 ② 선방 잘하는 골키퍼가 배당보다 실점을 줄이는지 ③ 후보 골키퍼가 나올 때 배당이 충분히 반영하는지.
그 전 경기 기록으로만 계산. 깃허브 캐시(cache/matches.json + 경기 요약)로 실행."""
import os, sys, math
from collections import defaultdict, deque
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load, parse_utc
import model as MD

ms = sorted([m for m in load(os.path.join(CACHE, "matches.json"), []) if m.get("done") and m.get("hs") is not None], key=lambda m: m["date"])
K = 60            # 선방률을 평균 쪽으로 당기는 세기 (유효 슈팅 60개만큼)
hist = defaultdict(lambda: deque(maxlen=40))      # 골키퍼 → (받은 유효 슈팅, 실점)
team_gk = defaultdict(lambda: deque(maxlen=10))   # 팀 → 최근 선발 골키퍼
tot_sot = tot_ga = 0
rows = []
for m in ms:
    s = MD.summ(m["id"])
    if not s or not s.get("rost") or not s.get("stats"):
        continue
    hid, aid = str(m["h"]["id"]), str(m["a"]["id"])
    st = s["stats"]; ro = s["rost"]
    if hid not in st or aid not in st or hid not in ro or aid not in ro:
        continue
    og = defaultdict(int)
    for e in s.get("ev") or []:
        if "own" in str(e[0]):
            og[str(e[2])] += 1      # 자책골을 넣은 쪽(기록된 팀) — 상대 득점으로 들어감
    info = {}
    for side, tid, oid, ga in (("h", hid, aid, m["as"]), ("a", aid, hid, m["hs"])):
        gks = [p for p in ro[tid]["p"] if p[3] and p[2] in ("G", "GK")]
        sot = st[oid].get("shotsOnTarget")
        if not gks or sot is None:
            info = None; break
        g = gks[0][0]
        H = hist[g]; n_sot = sum(x[0] for x in H); n_ga = sum(x[1] for x in H)
        avg = 1 - (tot_ga / tot_sot) if tot_sot > 500 else 0.70
        sv = (n_sot - n_ga + K * avg) / (n_sot + K) if True else None
        reg = None
        T = team_gk[tid]
        if len(T) >= 6:
            from collections import Counter
            c = Counter(T).most_common(1)[0]
            reg = c[0] if c[1] >= 6 else None
        ga_real = max(0, ga - og.get(tid, 0) * 0)   # 자책골 구분이 확실치 않아 실점 그대로 씀
        info[side] = {"gk": g, "sv": sv, "n": n_sot, "avg": avg, "sot": sot, "ga": ga_real, "backup": reg is not None and g != reg, "regn": len(hist[reg]) if reg else 0}
    if not info:
        continue
    o = s.get("odds") or {}
    rows.append({"m": m, "i": info, "o": o, "d": m["date"]})
    for side, tid in (("h", hid), ("a", aid)):
        x = info[side]
        hist[x["gk"]].append((x["sot"], x["ga"])); team_gk[tid].append(x["gk"])
        tot_sot += x["sot"]; tot_ga += x["ga"]
print("경기", len(rows), "평균 선방률", round(1 - tot_ga / max(tot_sot, 1), 3))

print("\n① 그 전 기록 선방률(유효 슈팅 40개 이상) → 그 경기 실제 선방률")
B = defaultdict(lambda: [0, 0, 0])
for r in rows:
    for side in "ha":
        x = r["i"][side]
        if x["n"] < 40 or x["sot"] == 0: continue
        q = min(4, max(0, int((x["sv"] - x["avg"] + 0.05) / 0.025)))   # 평균−5%p부터 2.5%p 칸
        B[q][0] += x["sot"]; B[q][1] += x["ga"]; B[q][2] += 1
for q in sorted(B):
    sot, ga, n = B[q]
    print(f"  칸 {q} (평균 대비 {-5+2.5*q:+.1f}~{-2.5+2.5*q:+.1f}%p): {n}번 · 실제 선방률 {1-ga/sot:.3f}")

def p3(o):
    ps = [MD.am_to_p(o.get(k)) for k in ("h", "d", "a")]
    if not all(ps): return None
    t = sum(ps); return [x / t for x in ps]
def pov(o):
    a, b = MD.am_to_p(o.get("over")), MD.am_to_p(o.get("under"))
    return (a / (a + b), o.get("ou")) if a and b and o.get("ou") else None

print("\n② 두 골키퍼 선방 실력 합(평균 대비) → 오버(배당 라인) 실제 vs 배당")
R2 = [r for r in rows if pov(r["o"]) and r["i"]["h"]["n"] >= 40 and r["i"]["a"]["n"] >= 40]
for r in R2: r["ss"] = (r["i"]["h"]["sv"] - r["i"]["h"]["avg"]) + (r["i"]["a"]["sv"] - r["i"]["a"]["avg"])
R2.sort(key=lambda r: r["ss"])
cut = "2026-11-05"
for k in range(5):
    Y = R2[k * len(R2) // 5:(k + 1) * len(R2) // 5]
    act = [1 if r["m"]["hs"] + r["m"]["as"] > pov(r["o"])[1] else 0 for r in Y if r["m"]["hs"] + r["m"]["as"] != pov(r["o"])[1]]
    imp = sum(pov(r["o"])[0] for r in Y) / len(Y)
    print(f"  {k+1}단계 (합 {Y[0]['ss']*100:+.1f}~{Y[-1]['ss']*100:+.1f}%p): {len(Y)}경기 · 오버 실제 {sum(act)/len(act)*100:.1f}% vs 배당 {imp*100:.1f}% · 평균 골 {sum(r['m']['hs']+r['m']['as'] for r in Y)/len(Y):.2f}")

print("\n③ 골키퍼 실력 차 (홈 − 원정) → 홈 승 실제 vs 배당")
R3 = [r for r in rows if p3(r["o"]) and r["i"]["h"]["n"] >= 40 and r["i"]["a"]["n"] >= 40]
for r in R3: r["dd"] = r["i"]["h"]["sv"] - r["i"]["a"]["sv"]
R3.sort(key=lambda r: r["dd"])
for k in range(5):
    Y = R3[k * len(R3) // 5:(k + 1) * len(R3) // 5]
    w = sum(r["m"]["hs"] > r["m"]["as"] for r in Y) / len(Y); e = sum(p3(r["o"])[0] for r in Y) / len(Y)
    a_ = [r for r in Y if r["d"] < cut]; b_ = [r for r in Y if r["d"] >= cut]
    da = (sum(r["m"]["hs"] > r["m"]["as"] for r in a_) / len(a_) - sum(p3(r["o"])[0] for r in a_) / len(a_)) * 100 if a_ else 0
    db = (sum(r["m"]["hs"] > r["m"]["as"] for r in b_) / len(b_) - sum(p3(r["o"])[0] for r in b_) / len(b_)) * 100 if b_ else 0
    print(f"  {k+1}단계 (차 {Y[0]['dd']*100:+.1f}~{Y[-1]['dd']*100:+.1f}%p): {len(Y)}경기 · 홈 승 {w*100:.1f}% vs 배당 {e*100:.1f}% (앞 {da:+.1f} 뒤 {db:+.1f})")

print("\n④ 후보 골키퍼 선발 (최근 10경기 중 6번+ 나온 주전이 아닌 골키퍼)")
for side in ("h", "a"):
    Y = [r for r in rows if r["i"][side]["backup"] and p3(r["o"])]
    N = [r for r in rows if not r["i"][side]["backup"] and p3(r["o"])]
    def st_(Z):
        if not Z: return "없음"
        win = sum((r["m"]["hs"] > r["m"]["as"]) if side == "h" else (r["m"]["as"] > r["m"]["hs"]) for r in Z) / len(Z)
        imp = sum(p3(r["o"])[0 if side == "h" else 2] for r in Z) / len(Z)
        ga = sum(r["i"][side]["ga"] for r in Z) / len(Z)
        lose = sum((r["m"]["hs"] < r["m"]["as"]) if side == "h" else (r["m"]["as"] < r["m"]["hs"]) for r in Z) / len(Z)
        il = sum(p3(r["o"])[2 if side == "h" else 0] for r in Z) / len(Z)
        return f"{len(Z)}경기 · 실점 {ga:.2f} · 그 팀 승 {win*100:.1f}% vs 배당 {imp*100:.1f}% · 패 {lose*100:.1f}% vs 배당 {il*100:.1f}%"
    print(f"  {'홈' if side=='h' else '원정'} 후보 골키퍼: {st_(Y)}")
    print(f"  {'홈' if side=='h' else '원정'} 주전 그대로: {st_(N)}")
