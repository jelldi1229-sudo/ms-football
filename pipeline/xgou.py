"""12-19 시험: 두 팀 모두 최근 FotMob 기대 득점보다 골을 덜 넣었으면(공격 운 나쁨) → 오버가 더 나오나?
xglfm 결과(203경기 오버 57.6% vs 배당 51.3%)를 기간·시즌·기준·라인별로 나누고, 우리 첫 픽·추천에 넣으면 어떤지 본다.
모델에는 안 씀. 먼저 backtest.py 로 cache/backtest_rows.json 을 만든 뒤 실행 (run-test 에 xgou)."""
import os, sys, math, datetime as dt
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MAIN, NOSTAT, load, parse_utc
import model as MD
import build

N = 6
SH = 8.0
START = "2025-08-01"
CUT = dt.datetime(2026, 11, 5, tzinfo=dt.timezone.utc)
S26 = dt.datetime(2026, 7, 1, tzinfo=dt.timezone.utc)


def dec(am):
    try:
        am = float(am)
    except Exception:
        return None
    return 1 + (am / 100 if am > 0 else 100 / -am)


def main():
    ms = load(os.path.join(CACHE, "matches.json"))
    t0 = dt.datetime.fromisoformat(START).replace(tzinfo=dt.timezone.utc)
    done = sorted([m for m in ms if m["done"] and m.get("hs") is not None and m["comp"] in MAIN], key=lambda m: m["date"])
    gs = xs = 0.0
    for m in done:
        x = MD.fm_xg(m)
        if x:
            gs += m["hs"] + m["as"]; xs += x[0] + x[1]
    k = gs / max(xs, 1e-9)
    print(f"실제 골 / 기대 득점 = {k:.2f}")
    log = defaultdict(list); tot = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
    feat = {}

    def fconv(t):
        v = tot[t]; return (v[0] + SH) / (v[1] + SH)

    def dconv(o):
        v = tot[o]; return (v[2] + SH) / (v[3] + SH)
    for m in done:
        h, a = m["h"]["id"], m["a"]["id"]
        T = parse_utc(m["date"])
        if T >= t0 and m["comp"] not in NOSTAT and len(log[h]) >= N and len(log[a]) >= N:
            def att(t):
                L = log[t][-N:]; return sum(x[0] - x[1] for x in L) / N
            def att2(t):
                L = log[t][-N:]; return sum(x[0] - x[1] * dconv(x[4]) * fconv(t) for x in L) / N
            def dfn(t):
                L = log[t][-N:]; return sum(x[2] - x[3] for x in L) / N
            feat[m["id"]] = {"m": m, "T": T, "att": att(h) + att(a), "ah": att(h), "aa": att(a),
                             "att2": att2(h) + att2(a), "dfn": dfn(h) + dfn(a)}
        x = MD.fm_xg(m)
        if x:
            x = (x[0] * k, x[1] * k)
            log[h].append((m["hs"], x[0], m["as"], x[1], a, T)); log[a].append((m["as"], x[1], m["hs"], x[0], h, T))
            for t, g, xg, c, xc in ((h, m["hs"], x[0], m["as"], x[1]), (a, m["as"], x[1], m["hs"], x[0])):
                v = tot[t]; v[0] += g; v[1] += xg; v[2] += c; v[3] += xc
    print(f"시험 경기 {len(feat)} (두 팀 모두 최근 {N}경기 기대 득점 있음)")

    # 경기마다 언오버 배당 (주 라인)
    ou = {}
    for mid, f in feat.items():
        od = (MD.summ(mid) or {}).get("odds") or {}
        ln, o_, u_ = od.get("ou"), od.get("over"), od.get("under")
        if ln is None or not o_ or not u_ or (float(ln) * 4) % 2 == 1:
            continue
        po, pu = MD.am_to_p(o_), MD.am_to_p(u_)
        if not po or not pu:
            continue
        ou[mid] = (float(ln), po / (po + pu), dec(o_), dec(u_))
    print(f"언오버 배당 있는 경기 {len(ou)}")

    def per(T):
        return "지난 시즌" if T < S26 else ("이번 앞(~11-04)" if T < CUT else "이번 뒤(11-05~)")

    def stat(ids, side="o"):
        n = hit = push = 0; e = 0.0; pr = 0.0
        for mid in ids:
            ln, po, do, du = ou[mid]; m = feat[mid]["m"]; g = m["hs"] + m["as"]
            n += 1
            win = g > ln if side == "o" else g < ln
            if g == ln:
                push += 1; continue
            hit += win; e += po if side == "o" else 1 - po
            pr += ((do if side == "o" else du) - 1) if win else -1
        if not n:
            return "0경기"
        nn = max(n - push, 1)
        return f"{n}경기 {'오버' if side=='o' else '언더'} {hit/nn*100:.1f}% vs 배당 {e/nn*100:.1f}% 수익률 {pr/n*100:+.1f}%"

    def split(ids, side="o"):
        out = [f"전체 {stat(ids, side)}"]
        for p in ("지난 시즌", "이번 앞(~11-04)", "이번 뒤(11-05~)"):
            out.append(f"{p} {stat([i for i in ids if per(feat[i]['T']) == p], side)}")
        return "\n      ".join(out)

    base = [i for i in feat if i in ou]
    print("\n[0] 기준 (모든 경기 오버에 걸면)\n      " + split(base))
    print("\n[1] 두 팀 공격 운 합(최근 골 − 기대 득점, 경기당) 기준별 → 오버")
    for lab, cond in (("−0.3 이하", lambda f: f["att"] <= -0.3), ("−0.5 이하", lambda f: f["att"] <= -0.5),
                      ("−0.8 이하", lambda f: f["att"] <= -0.8), ("−1.0 이하", lambda f: f["att"] <= -1.0),
                      ("−0.5~−0.3", lambda f: -0.5 < f["att"] <= -0.3), ("+0.5 이상(반대)", lambda f: f["att"] >= 0.5),
                      ("두 팀 각각 −0.2 이하", lambda f: f["ah"] <= -0.2 and f["aa"] <= -0.2),
                      ("두 팀 각각 −0.3 이하", lambda f: f["ah"] <= -0.3 and f["aa"] <= -0.3)):
        ids = [i for i in base if cond(feat[i])]
        print(f"  {lab}\n      " + split(ids))
    print("\n[2] 상대 수비·원래 마무리 실력까지 빼고 본 운(att2) → 오버")
    for th in (-0.3, -0.5, -0.8):
        ids = [i for i in base if feat[i]["att2"] <= th]
        print(f"  {th} 이하\n      " + split(ids))
    print("\n[3] 라인별 (공격 운 합 −0.5 이하)")
    for ln in (1.5, 2.5, 3.5):
        ids = [i for i in base if feat[i]["att"] <= -0.5 and ou[i][0] == ln]
        print(f"  라인 {ln}\n      " + split(ids))
    print("\n[4] 수비 운까지 같이 (두 팀 최근 실점 − 기대 실점)")
    for lab, cond in (("공격 −0.5 이하 + 수비 운 −0.3 이하(덜 먹음)", lambda f: f["att"] <= -0.5 and f["dfn"] <= -0.3),
                      ("공격 −0.5 이하 + 수비 운 −0.3 초과", lambda f: f["att"] <= -0.5 and f["dfn"] > -0.3),
                      ("공격+수비 운 합 −0.8 이하(골이 덜 나온 경기들)", lambda f: f["att"] + f["dfn"] <= -0.8)):
        ids = [i for i in base if cond(feat[i])]
        print(f"  {lab}\n      " + split(ids))

    # 우리 첫 픽과 비교 (이번 시즌 시험 행)
    rows = [r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("id") in feat]
    rec = set()
    for r in rows:
        f0 = {"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "pro": r.get("pro") or [], "od": r.get("od"), "line": r.get("line")}
        p = dict(f0, first=f0, cl=r.get("cl"), g4=r.get("g4"), lineup=True)
        if build.rec_ok(p, r.get("comp")) or build.val_ok(p, r.get("comp")):
            rec.add(r["id"])

    def agg(lst):
        n = len(lst)
        if not n:
            return "0경기"
        hit = sum(1 for r in lst if r["res"] > 0); miss = sum(1 for r in lst if r["res"] < 0)
        return f"{n}경기 {hit/max(hit+miss,1)*100:.1f}% {sum(r['profit'] for r in lst)/n*100:+.1f}%"
    print(f"\n[5] 우리 첫 픽(이번 시즌 시험 {len(rows)}개)에서 공격 운 합 −0.5 이하 경기")
    for th in (-0.3, -0.5, -0.8):
        sig = [r for r in rows if feat[r["id"]]["att"] <= th]
        un = [r for r in sig if r.get("dir") == -2]
        ov = [r for r in sig if r.get("dir") == 2]
        ot = [r for r in sig if r["mkt"] != "언오버"]
        print(f"  기준 {th}: 언더 픽 {agg(un)} | 오버 픽 {agg(ov)} | 다른 종류 {agg(ot)}")
        # 언더 픽을 오버(같은 경기 주 라인)로 바꿨다면
        sw = [r["id"] for r in un if r["id"] in ou]
        print(f"     언더 픽을 오버로 바꾸면: {stat(sw)}")
        for lab, S in (("앞", lambda T: T < CUT), ("뒤", lambda T: T >= CUT)):
            u2 = [r for r in un if S(feat[r["id"]]["T"])]
            print(f"     {lab} 기간 언더 픽 {agg(u2)} → 오버로 {stat([r['id'] for r in u2 if r['id'] in ou])}")
        ru = [r for r in un if r["id"] in rec]
        print(f"     그중 추천 통과 언더 픽 {agg(ru)}")
    print("\n[6] 추천 전체 vs 신호 경기에서 언더 추천 빼기")
    allr = [r for r in rows if r["id"] in rec]
    for th in (-0.5, -0.8):
        bad = [r for r in allr if feat[r["id"]]["att"] <= th and r.get("dir") == -2]
        keep = [r for r in allr if r not in bad]
        print(f"  기준 {th}: 지금 {agg(allr)} → 뺀 뒤 {agg(keep)} (뺀 {agg(bad)})")
        for lab, S in (("앞", lambda T: T < CUT), ("뒤", lambda T: T >= CUT)):
            a1 = [r for r in allr if S(feat[r["id"]]["T"])]; k1 = [r for r in keep if S(feat[r["id"]]["T"])]
            print(f"     {lab}: {agg(a1)} → {agg(k1)}")


if __name__ == "__main__":
    main()
