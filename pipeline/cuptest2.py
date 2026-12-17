"""컵대회 성적 올리기 시험 (12-17, 사용자: 유명한 팀 경기만 보면?).
1) 지난 시즌~이번 시즌 끝난 컵 경기 요약을 ESPN에서 받음(배당 포함된 것만 쓸 수 있음)
2) BT_CUPS 백테스트 (2025-08-01~)
3) 팀 수준별로 나눠 첫 픽 성적: 1부(유럽 10개 리그) 순위(그 경기 전까지 승점/경기)로 상위권·중상위·하위, 2부, 그 밖(아마추어·작은 리그)"""
import os, sys, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["BT_CUPS"] = "1"
from common import CACHE, CUPS, ALL_COMP_KO, load, parse_utc
import fetch_espn as FE
import backtest

ms = load(os.path.join(CACHE, "matches.json"), []) or []
t0 = dt.datetime(2025, 8, 1, tzinfo=dt.timezone.utc)
todo = [m for m in ms if m["comp"] in CUPS and m["done"] and parse_utc(m["date"]) >= t0]
got = odd = 0
for m in todo:
    s = FE.fetch_summary(m)
    got += 1
    if s and (s.get("odds") or {}).get("h"):
        odd += 1
print(f"컵 끝난 경기 {len(todo)}개, 요약 {got}, 배당 있음 {odd}")

rows = backtest.main("2025-08-01")
print("백테스트 행", len(rows))

TOP1 = {"eng.1", "esp.1", "ita.1", "ger.1", "fra.1", "por.1", "ned.1", "bel.1", "tur.1", "sco.1"}
BIG5 = {"eng.1", "esp.1", "ita.1", "ger.1", "fra.1"}
TOP2 = {"eng.2", "esp.2", "ita.2"}
byid = {m["id"]: m for m in ms}
# 리그 경기: 시즌별 팀 소속·순위 계산용
LG = [m for m in ms if m["comp"] in TOP1 | TOP2 and m["done"] and m.get("hs") is not None]


def season(d):
    return d.year if d.month >= 7 else d.year - 1


SL = {}
for m in LG:
    d = parse_utc(m["date"]); k = (m["comp"], season(d))
    SL.setdefault(k, []).append((d, m))


def level(tid, kick):
    """(구분, 리그) — 구분: 1부 상위권(1/3) / 1부 중상위 / 1부 하위 / 2부 / 그 밖"""
    s = season(kick)
    for (comp, y), L in SL.items():
        if y != s or not any(m["h"]["id"] == tid or m["a"]["id"] == tid for d, m in L):
            continue
        if comp in TOP2:
            return "2부", comp
        pts = {}; gp = {}
        for d, m in L:
            if d >= kick:
                continue
            for t, f, a in ((m["h"]["id"], m["hs"], m["as"]), (m["a"]["id"], m["as"], m["hs"])):
                pts[t] = pts.get(t, 0) + (3 if f > a else 1 if f == a else 0); gp[t] = gp.get(t, 0) + 1
        teams = {m["h"]["id"] for d, m in L} | {m["a"]["id"] for d, m in L}
        if gp.get(tid, 0) < 5:   # 시즌 초반: 지난 시즌 순위로
            prev = [(d, m) for d, m in SL.get((comp, s - 1), [])]
            pts = {}; gp = {}
            for d, m in prev:
                for t, f, a in ((m["h"]["id"], m["hs"], m["as"]), (m["a"]["id"], m["as"], m["hs"])):
                    pts[t] = pts.get(t, 0) + (3 if f > a else 1 if f == a else 0); gp[t] = gp.get(t, 0) + 1
            if tid not in gp:
                return "1부 하위", comp   # 승격 팀
        order = sorted(teams, key=lambda t: -(pts.get(t, 0) / max(gp.get(t, 0), 1)))
        r = order.index(tid) / max(len(order), 1)
        return ("1부 상위권" if r < 1 / 3 else "1부 중상위" if r < 0.5 else "1부 하위"), comp
    return "그 밖", None


RANK = {"1부 상위권": 0, "1부 중상위": 1, "1부 하위": 2, "2부": 3, "그 밖": 4}
cut = "2026-07-01"


def agg(l):
    n = len(l)
    if not n:
        return "    0"
    hit = sum(r["res"] > 0 for r in l); miss = sum(r["res"] < 0 for r in l)
    roi = lambda x: f"{sum(r['profit'] for r in x) / len(x) * 100:+6.1f}" if x else "     -"
    e = [r for r in l if r["date"] < cut]; la = [r for r in l if r["date"] >= cut]
    return f"{n:4d}경기 적중 {hit / max(hit + miss, 1) * 100:5.1f}% 수익률 {roi(l)}% (지난 시즌 {roi(e)} / 이번 {roi(la)}) 최종 확률 평균 {sum(r['fin'] for r in l) / n * 100:4.1f}%"


for r in rows:
    m = byid[r["id"]]; k = parse_utc(m["date"])
    lh, ch = level(m["h"]["id"], k); la, ca = level(m["a"]["id"], k)
    r["lh"], r["la"] = lh, la
    r["best"] = min(RANK[lh], RANK[la]); r["worst"] = max(RANK[lh], RANK[la])
    r["big5"] = ch in BIG5 or ca in BIG5
    side = r.get("side")
    # 픽이 어느 팀 쪽인지 (승무패·핸디만)
    r["pickteam"] = None
    if r["mkt"] in ("승무패", "핸디") and r.get("sel") in ("h", "a"):
        r["pickteam"] = RANK[lh] if r["sel"] == "h" else RANK[la]

print("\n[전체] 컵 첫 픽", agg(rows))
print("\n[두 팀 중 더 강한 쪽 수준별]")
for k, v in RANK.items():
    print(f"  {k:7s} {agg([r for r in rows if r['best'] == v])}")
print("\n[두 팀 조합]")
for lab, f in (("둘 다 1부", lambda r: r["worst"] <= 2),
               ("둘 다 1부 중상위 이상", lambda r: r["worst"] <= 1),
               ("1부 중상위 이상 vs 2부·그 밖", lambda r: r["best"] <= 1 and r["worst"] >= 3),
               ("1부 하위 vs 2부·그 밖", lambda r: r["best"] == 2 and r["worst"] >= 3),
               ("1부 팀 없음 (2부·그 밖끼리)", lambda r: r["best"] >= 3),
               ("그 밖끼리", lambda r: r["best"] == 4)):
    print(f"  {lab:22s} {agg([r for r in rows if f(r)])}")
print("\n[1부 중상위 이상 팀 포함 경기 (사용자 제안)]")
G = [r for r in rows if r["best"] <= 1]
print("  전체        ", agg(G))
print("  빅5 리그 팀 포함", agg([r for r in G if r["big5"]]))
for k in ("승무패", "핸디", "언오버"):
    print(f"  {k:6s}      ", agg([r for r in G if r["mkt"] == k]))
print("  픽이 강팀 쪽  ", agg([r for r in G if r["pickteam"] is not None and r["pickteam"] <= 1]))
print("  픽이 약팀 쪽  ", agg([r for r in G if r["pickteam"] is not None and r["pickteam"] >= 2]))
for lo, hi in ((0, .55), (.55, .6), (.6, .65), (.65, .7), (.7, 1.01)):
    print(f"  최종 확률 {lo:.2f}~{hi:.2f}", agg([r for r in G if lo <= r["fin"] < hi]))
print("\n[대회별, 1부 중상위 이상 포함 / 아님]")
for c in sorted({r["comp"] for r in rows}):
    print(f"  {ALL_COMP_KO.get(c, c):10s} 포함 {agg([r for r in G if r['comp'] == c])}\n  {'':10s} 아님 {agg([r for r in rows if r['comp'] == c and r['best'] > 1])}")
print("\n[참고: 리그 첫 픽 시험은 약 59~62%]")

# ── 2차: 1부 팀이 하나라도 있는 경기(그 밖·2부끼리 거름) + 추천 기준 ──
import build
for r in rows:
    f = {"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "pro": r.get("pro") or []}
    r["rec"] = bool(r.get("od") and build.rec_ok(dict(f, first=f, cl=r.get("cl"), g4=r.get("g4"), lineup=True), r.get("comp")))
H = [r for r in rows if r["best"] <= 2]
N = [r for r in rows if r["best"] >= 3]
print("\n[2차] 1부 팀 있는 경기", agg(H))
print("      1부 팀 없는 경기", agg(N))
for k in ("승무패", "핸디", "언오버"):
    print(f"  1부 있음 {k:4s}", agg([r for r in H if r["mkt"] == k]), "\n  1부 없음 " + k, agg([r for r in N if r["mkt"] == k]))
for lo, hi in ((0, .55), (.55, .6), (.6, .65), (.65, .7), (.7, 1.01)):
    print(f"  1부 있음 최종 확률 {lo:.2f}~{hi:.2f}", agg([r for r in H if lo <= r["fin"] < hi]))
print("  추천 기준 (컵 전체)        ", agg([r for r in rows if r["rec"]]))
print("  추천 기준 + 1부 있음       ", agg([r for r in H if r["rec"]]))
print("  추천 기준 + 1부 없음       ", agg([r for r in N if r["rec"]]))
print("  1부 있음 + 최종 65%+       ", agg([r for r in H if r["fin"] >= 0.65]))
print("  1부 있음 + 최종 60%+       ", agg([r for r in H if r["fin"] >= 0.60]))
print("  1부 있음 + 상성 픽 쪽      ", agg([r for r in H if "상성" in (r.get("pro") or [])]))
print("  1부 있음 + 상성·흐름/일정  ", agg([r for r in H if "상성" in (r.get("pro") or []) and ("흐름" in r["pro"] or "일정" in r["pro"])]))
print("  1부 있음 + 승무패 or 65%+  ", agg([r for r in H if r["mkt"] == "승무패" or r["fin"] >= 0.65]))
