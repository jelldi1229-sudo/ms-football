"""감독 상성 시험 (모델에는 쓰지 않음, 결과만 출력).

두 감독이 예전에 만났을 때의 성적(어느 팀을 맡았든)이 이번 경기 결과를 미리 알려 주는지 본다.
1) 시장 배당이 예상한 승률보다 '상성이 좋은 감독' 쪽이 실제로 더 이겼는지
2) 지난 경기 시험(backtest)의 첫 픽이 상성 쪽과 같을 때 / 반대일 때 적중률·수익률
먼저 python3 pipeline/backtest.py 를 돌려 cache/backtest_rows.json 을 만든 뒤 실행.
"""
import os, sys, math, datetime as dt
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MODEL, MAIN, NOSTAT, load, parse_utc
import model as MD


def norm3(o):
    ps = [MD.am_to_p(o.get(k)) for k in ("h", "d", "a")]
    if not all(ps):
        return None
    s = sum(ps)
    return [p / s for p in ps]


def main(start="2026-07-01"):
    ms = load(os.path.join(CACHE, "matches.json"))
    C = load(os.path.join(MODEL, "coach.json"), {}) or {}
    t_start = dt.datetime.fromisoformat(start).replace(tzinfo=dt.timezone.utc)
    key = lambda nm, cid: str(cid) if cid else "n:" + str(nm)
    games = sorted([m for m in ms if m["done"] and m.get("hs") is not None and m["id"] in C], key=lambda m: m["date"])
    print("감독 기록 있는 끝난 경기", len(games), "/ 감독 기록 전체", len(C))
    hist = defaultdict(list)    # (감독A, 감독B) 정렬 → [(시각, A쪽 승1/무0/패-1, A쪽 골득실, 합계 골)]
    feat = {}
    for m in games:
        c = C[m["id"]]
        kh, ka = key(c[0], c[1]), key(c[2], c[3])
        if kh == ka:
            continue
        pair = tuple(sorted((kh, ka)))
        t = parse_utc(m["date"])
        past = hist[pair]
        if t >= t_start and m["comp"] in MAIN and m["comp"] not in NOSTAT:
            w = d = l = gd = gs = 0
            for (_, r, g, tot) in past:
                r2, g2 = (r, g) if pair[0] == kh else (-r, -g)
                w += r2 == 1; d += r2 == 0; l += r2 == -1; gd += g2; gs += tot
            feat[m["id"]] = {"n": len(past), "w": w, "d": d, "l": l, "gd": gd,
                             "tot": gs / len(past) if past else None, "m": m}
        r = (m["hs"] > m["as"]) - (m["hs"] < m["as"])
        g = m["hs"] - m["as"]
        if pair[0] != kh:
            r, g = -r, -g
        past.append((t, r, g, m["hs"] + m["as"]))
    print(f"이번 시험 기간({start}~) 경기 {len(feat)} / 두 감독이 전에 만난 적 있음 {sum(1 for f in feat.values() if f['n'])}")

    # 1) 시장 대비
    print("\n[1] 상성 좋은 감독 쪽 실제 승률 vs 배당이 본 승률")
    for nmin, emin in ((1, 1), (2, 1), (2, 2), (3, 2), (3, 3)):
        a = e = var = 0.0; n = 0; pts_a = pts_e = 0.0
        for mid, f in feat.items():
            if f["n"] < nmin or abs(f["w"] - f["l"]) < emin:
                continue
            s = MD.summ(mid) or {}
            p = norm3(s.get("odds") or {})
            if not p:
                continue
            m = f["m"]; side = 0 if f["w"] > f["l"] else 2
            res = 0 if m["hs"] > m["as"] else (1 if m["hs"] == m["as"] else 2)
            a += res == side; e += p[side]; var += p[side] * (1 - p[side]); n += 1
            pts_a += 3 * (res == side) + (res == 1); pts_e += 3 * p[side] + p[1]
        if n:
            z = (a - e) / math.sqrt(var) if var else 0
            print(f"  만난 횟수 {nmin}+ · 승수 차 {emin}+ : {n}경기 | 실제 승 {a/n*100:.1f}% vs 배당 {e/n*100:.1f}% "
                  f"(차 {(a-e)/n*100:+.1f}%p, 우연 정도 z={z:+.2f}) | 경기당 승점 {pts_a/n:.2f} vs {pts_e/n:.2f}")
    # 골 많은 상성: 예전 맞대결 평균 골 vs 실제 2.5 넘김
    for tmin in (3.0, 3.5):
        n = o = eo = 0
        for mid, f in feat.items():
            if f["n"] < 2 or f["tot"] is None or f["tot"] < tmin:
                continue
            s = MD.summ(mid) or {}
            od = s.get("odds") or {}
            if od.get("ou") != 2.5 or not od.get("over") or not od.get("under"):
                continue
            po, pu = MD.am_to_p(od["over"]), MD.am_to_p(od["under"])
            m = f["m"]; n += 1; o += (m["hs"] + m["as"]) > 2.5; eo += po / (po + pu)
        if n:
            print(f"  예전 맞대결 평균 {tmin}골+ (2번+) : {n}경기 | 실제 2.5골 넘김 {o/n*100:.1f}% vs 배당 {eo/n*100:.1f}%")
    for tmax in (2.0, 1.5):
        n = o = eo = 0
        for mid, f in feat.items():
            if f["n"] < 2 or f["tot"] is None or f["tot"] > tmax:
                continue
            s = MD.summ(mid) or {}
            od = s.get("odds") or {}
            if od.get("ou") != 2.5 or not od.get("over") or not od.get("under"):
                continue
            po, pu = MD.am_to_p(od["over"]), MD.am_to_p(od["under"])
            m = f["m"]; n += 1; o += (m["hs"] + m["as"]) < 2.5; eo += pu / (po + pu)
        if n:
            print(f"  예전 맞대결 평균 {tmax}골 이하 (2번+) : {n}경기 | 실제 2.5골 미만 {o/n*100:.1f}% vs 배당 {eo/n*100:.1f}%")

    # 2) 지난 경기 시험의 첫 픽과 비교
    rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
    rows = [r for r in rows if r.get("id")]
    print(f"\n[2] 지난 경기 시험 픽 {len(rows)}개와 비교")
    def agg(lst):
        n = len(lst)
        if not n:
            return "0경기"
        hit = sum(1 for r in lst if r["res"] > 0); miss = sum(1 for r in lst if r["res"] < 0)
        return f"{n}경기 적중률 {hit/max(hit+miss,1)*100:.1f}% 수익률 {sum(r['profit'] for r in lst)/n*100:+.1f}%"
    for nmin, emin in ((1, 1), (2, 1), (2, 2), (3, 2)):
        same, opp = [], []
        for r in rows:
            f = feat.get(r["id"])
            if not f or f["n"] < nmin or abs(f["w"] - f["l"]) < emin or abs(r.get("dir", 0)) != 1:
                continue
            cs = 1 if f["w"] > f["l"] else -1
            (same if cs == r["dir"] else opp).append(r)
        print(f"  만난 {nmin}+ · 승수 차 {emin}+ | 픽이 상성 쪽: {agg(same)} | 픽이 반대쪽: {agg(opp)}")
    none = [r for r in rows if abs(r.get("dir", 0)) == 1 and (not feat.get(r["id"]) or not feat[r["id"]]["n"])]
    print("  (참고) 두 감독이 처음 만나는 경기 픽:", agg(none))
    for tmin, tmax in ((3.0, 99), (0, 2.0)):
        same, opp = [], []
        want = 2 if tmin else -2
        for r in rows:
            f = feat.get(r["id"])
            if not f or f["n"] < 2 or f["tot"] is None or not (tmin <= f["tot"] <= tmax) or abs(r.get("dir", 0)) != 2:
                continue
            (same if r["dir"] == want else opp).append(r)
        lab = "많은" if tmin else "적은"
        print(f"  골 {lab} 상성(2번+) | 언오버 픽이 같은 쪽: {agg(same)} | 반대쪽: {agg(opp)}")


if __name__ == "__main__":
    main(*(sys.argv[1:2]))
