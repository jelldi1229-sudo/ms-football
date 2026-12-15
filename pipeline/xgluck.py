"""운 좋은 팀 시험 (모델에는 쓰지 않음, 결과만 출력).

슈팅으로 만든 기대 득점(유효 0.30, 빗나간 0.03)보다 실제 골을 많이 넣고 덜 먹은 팀 = 운이 좋았던 팀.
그런 팀이 다음 경기에서 배당 예상보다 못하는지, 지난 경기 시험의 첫 픽과 같은/반대 쪽일 때 성적을 본다.
먼저 python3 pipeline/backtest.py 로 cache/backtest_rows.json 을 만든 뒤 실행.
"""
import os, sys, math, datetime as dt
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MAIN, NOSTAT, load, parse_utc
import model as MD

N = 6


def norm3(o):
    ps = [MD.am_to_p(o.get(k)) for k in ("h", "d", "a")]
    if not all(ps):
        return None
    s = sum(ps)
    return [p / s for p in ps]


def main(start="2026-09-20"):
    ms = load(os.path.join(CACHE, "matches.json"))
    t0 = dt.datetime.fromisoformat(start).replace(tzinfo=dt.timezone.utc)
    done = sorted([m for m in ms if m["done"] and m.get("hs") is not None and m["comp"] in MAIN], key=lambda m: m["date"])
    gs = xs = 0.0
    for m in done:
        x = MD.shot_xg(m)
        if x:
            gs += m["hs"] + m["as"]; xs += x[0] + x[1]
    k = gs / max(xs, 1e-9)   # 공식이 골을 조금 많게 잡으므로 실제 골 수에 맞춤
    print(f"실제 골 / 기대 득점 = {k:.2f} → 기대 득점에 {k:.2f}을 곱해서 씀")
    log = defaultdict(list)   # 팀 → [(골, 기대골, 실점, 기대실점)]
    feat = {}
    for m in done:
        h, a = m["h"]["id"], m["a"]["id"]
        if parse_utc(m["date"]) >= t0 and m["comp"] not in NOSTAT and len(log[h]) >= N and len(log[a]) >= N:
            def luck(t):
                L = log[t][-N:]
                return (sum(x[0] - x[1] for x in L) / N, sum(x[2] - x[3] for x in L) / N)
            (ah, dh), (aa, da) = luck(h), luck(a)
            feat[m["id"]] = {"m": m, "lh": ah - dh, "la": aa - da, "att": ah + aa, "dfn": dh + da}
        x = MD.shot_xg(m)
        if x:
            x = (x[0] * k, x[1] * k)
            log[h].append((m["hs"], x[0], m["as"], x[1])); log[a].append((m["as"], x[1], m["hs"], x[0]))
    print(f"시험 경기 {len(feat)} (양 팀 모두 최근 {N}경기 슈팅 기록 있음)")

    print("\n[1] 운 차이(최근 경기당 골득실 - 기대 골득실)가 큰 경기: 운 나빴던 쪽 실제 승률 vs 배당")
    for th in (0.3, 0.5, 0.8, 1.0):
        n = a = e = var = 0; pa = pe = 0.0
        for mid, f in feat.items():
            d = f["lh"] - f["la"]
            if abs(d) < th:
                continue
            p = norm3((MD.summ(mid) or {}).get("odds") or {})
            if not p:
                continue
            m = f["m"]; side = 2 if d > 0 else 0          # 운 나빴던 쪽
            res = 0 if m["hs"] > m["as"] else (1 if m["hs"] == m["as"] else 2)
            n += 1; a += res == side; e += p[side]; var += p[side] * (1 - p[side])
            pa += 3 * (res == side) + (res == 1); pe += 3 * p[side] + p[1]
        if n:
            print(f"  운 차이 {th}+ : {n}경기 | 운 나빴던 쪽 실제 승 {a/n*100:.1f}% vs 배당 {e/n*100:.1f}% "
                  f"(차 {(a-e)/n*100:+.1f}%p, z={(a-e)/math.sqrt(var):+.2f}) | 승점 {pa/n:.2f} vs {pe/n:.2f}")
    print("\n[1-2] 두 팀 공격 운 합(최근 골 - 기대 득점): 운 좋게 많이 넣던 두 팀 → 2.5골 넘김 실제 vs 배당")
    for lo, hi in ((0.5, 99), (0.3, 99), (-99, -0.3), (-99, -0.5)):
        n = o = eo = 0
        for mid, f in feat.items():
            if not (lo <= f["att"] <= hi):
                continue
            od = (MD.summ(mid) or {}).get("odds") or {}
            if od.get("ou") != 2.5 or not od.get("over") or not od.get("under"):
                continue
            po, pu = MD.am_to_p(od["over"]), MD.am_to_p(od["under"])
            m = f["m"]; n += 1; o += (m["hs"] + m["as"]) > 2.5; eo += po / (po + pu)
        if n:
            lab = f"{lo}+" if hi == 99 else f"{hi} 이하"
            print(f"  공격 운 합 {lab}: {n}경기 | 실제 오버 {o/n*100:.1f}% vs 배당 {eo/n*100:.1f}%")

    rows = [r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("id") in feat]
    def agg(lst):
        n = len(lst)
        if not n:
            return "0경기"
        hit = sum(1 for r in lst if r["res"] > 0); miss = sum(1 for r in lst if r["res"] < 0)
        return f"{n}경기 적중률 {hit/max(hit+miss,1)*100:.1f}% 수익률 {sum(r['profit'] for r in lst)/n*100:+.1f}%"
    print(f"\n[2] 지난 경기 시험 첫 픽 {len(rows)}개와 비교 (승무패·핸디 쪽 픽)")
    for th in (0.3, 0.5, 0.8):
        good, bad = [], []
        for r in rows:
            f = feat[r["id"]]; d = f["lh"] - f["la"]
            if abs(d) < th or abs(r.get("dir", 0)) != 1:
                continue
            unlucky = -1 if d > 0 else 1
            (good if r["dir"] == unlucky else bad).append(r)
        print(f"  운 차이 {th}+ | 픽이 운 나빴던 쪽: {agg(good)} | 픽이 운 좋았던 쪽: {agg(bad)}")
    for th in (0.3, 0.5):
        same, opp = [], []
        for r in rows:
            f = feat[r["id"]]
            if abs(f["att"]) < th or abs(r.get("dir", 0)) != 2:
                continue
            want = -2 if f["att"] > 0 else 2      # 운 좋게 많이 넣던 팀들 → 언더 쪽이 '회귀' 방향
            (same if r["dir"] == want else opp).append(r)
        print(f"  공격 운 합 {th}+ | 언오버 픽이 되돌림 쪽: {agg(same)} | 반대쪽: {agg(opp)}")
    print("\n[3] 추천에 가까운 픽(상성+흐름 같은 쪽)에서 '되돌림 반대쪽 언오버'를 뺐을 때")
    for th in (0.3, 0.5):
        for lab, cond in (("상성+흐름", lambda r: "상성" in r["pro"] and "흐름" in r["pro"]),
                          ("상성+흐름+일정", lambda r: "상성" in r["pro"] and "흐름" in r["pro"] and "일정" in r["pro"]),
                          ("전체", lambda r: True)):
            base = [r for r in rows if cond(r)]
            def against(r):
                f = feat[r["id"]]
                return abs(r.get("dir", 0)) == 2 and abs(f["att"]) >= th and r["dir"] != (-2 if f["att"] > 0 else 2)
            kept = [r for r in base if not against(r)]
            print(f"  기준 {th} · {lab}: 지금 {agg(base)} → 뺀 뒤 {agg(kept)} (뺀 {len(base)-len(kept)}개: {agg([r for r in base if against(r)])})")


if __name__ == "__main__":
    main(*(sys.argv[1:2]))
