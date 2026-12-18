"""12-19 마핸 가능 검증 카드 (사용자 요청).
경기마다 강팀(핸디 주 라인이 −1 이하인 쪽, 또는 우리 픽이 승인 팀)에 대해 '2골 차 이상 승(마핸)'에 대한 근거를 하나씩 보여 주고,
근거마다 지난 경기 시험 결과(mh3test.py, 한 팀 쪽 −1.5 배당이 있던 331경기, 그 경기 전 결과만)를 붙임.
시험에서 앞·뒤 기간 모두 이익인 근거는 0개 → 판단은 '승까지만'이 기본. 픽·추천은 안 바꿈.
결과: site/data/mh.json {경기번호: {...}}"""
import os, json, math, glob, datetime as dt
from collections import defaultdict
from common import DATA, BIG_CLUBS, parse_utc

BASE = "시험 331경기: 마핸 실제 43.5% vs 배당 46.6%, 수익 −13.7%"
# 근거 이름: (시험 결과 문구, 수익률) — mh3test 12-19
T = {
    "f_w2_hi": ("98경기 −15.6%", -15.6), "f_w2_lo": ("87경기 −12.5%", -12.5),
    "f_venue": ("119경기 −11.3%", -11.3), "f_l5_w2": ("97경기 −14.9%", -14.9), "f_l5_w1": ("34경기 −7.0%", -7.0),
    "f_gf2": ("199경기 −7.0%", -7.0), "f_gf2_no": ("131경기 −25.0%", -25.0), "f_cs5": ("73경기 −26.2%", -26.2),
    "o_l2_hi": ("72경기 −24.2%", -24.2), "o_l2_lo": ("103경기 −25.4%", -25.4), "o_ga2": ("88경기 −20.8%", -20.8),
    "o_fts": ("116경기 −8.1%", -8.1), "o_venue": ("47경기 −46.6%", -46.6),
    "h_w2": ("108경기 −10.4%", -10.4), "h_nowin": ("229경기 −11.2%", -11.2), "h_avg": ("77경기 −7.6%", -7.6),
    "lu_fav": ("167경기 −12.3%", -12.3), "lu_opp": ("37경기 −8.6%", -8.6), "lu_oatt": ("183경기 −10.8%", -10.8),
    "sy": ("98경기 −18.3%", -18.3), "sc_bad": ("80경기 −15.2%", -15.2),
    "m_hi": ("52경기 −13.2% (앞 +10.7 / 뒤 −37.2)", -13.2), "m_lo": ("164경기 −19.5%", -19.5), "m_gd": ("99경기 −16.7%", -16.7),
    "away": ("96경기 −8.2%", -8.2), "big": ("144경기 −12.0%", -12.0), "pickw": ("236경기 −8.8%", -8.8),
}


def pois(l, k):
    return math.exp(-l) * l ** k / math.factorial(k)


def dist(lh, la, side):
    P = defaultdict(float)
    for i in range(12):
        for j in range(12):
            P[(i - j) if side == "h" else (j - i)] += pois(lh, i) * pois(la, j)
    return P


def am_dec(a):
    try:
        a = float(a)
    except Exception:
        return None
    if not a:
        return None
    return 1 + (a / 100 if a > 0 else 100 / -a)


def run(ms, now):
    done = sorted([m for m in ms if m.get("done") and m.get("hs") is not None and m.get("as") is not None], key=lambda m: m["date"])
    bt = defaultdict(list)
    for m in done:
        for s in ("h", "a"):
            bt[str(m[s]["id"])].append(m)

    def games(tid, n, venue=None):
        L = bt.get(tid, [])
        if venue:
            L = [m for m in L if str(m[venue]["id"]) == tid]
        return L[-n:]

    def mg_(m, tid):
        return (m["hs"] - m["as"]) if str(m["h"]["id"]) == tid else (m["as"] - m["hs"])

    def gf(m, tid):
        return m["hs"] if str(m["h"]["id"]) == tid else m["as"]

    def ga(m, tid):
        return m["as"] if str(m["h"]["id"]) == tid else m["hs"]

    out = {}
    up = [m for m in ms if not m.get("done") and now - dt.timedelta(hours=3) < parse_utc(m["date"]) < now + dt.timedelta(days=3)]
    for m in up:
        try:
            d = json.load(open(os.path.join(DATA, "g", f"{m['id']}.json")))
        except Exception:
            continue
        an = d.get("an") or {}
        mk = an.get("markets") or {}
        ah = mk.get("ah") or {}
        line = ah.get("line")
        P = an.get("pick") or {}
        F = an.get("first") or {}
        fav = None
        if line is not None and line <= -1:
            fav = "h"
        elif line is not None and line >= 1:
            fav = "a"
        for pk in (F, P):
            if not fav and pk.get("mkt") == "승무패" and pk.get("sel") in ("h", "a"):
                fav = pk["sel"]
        if not fav:
            continue
        opp = "a" if fav == "h" else "h"
        ft, ot = str(m[fav]["id"]), str(m[opp]["id"])
        fn, on = d[fav].get("ko") or d[fav].get("name"), d[opp].get("ko") or d[opp].get("name")
        items = []

        def add(key, text, on_):
            r = T[key]
            items.append({"t": text, "on": bool(on_), "r": r[0], "v": r[1]})

        L10 = games(ft, 10)
        if len(L10) >= 6:
            w2 = sum(mg_(x, ft) >= 2 for x in L10)
            add("f_w2_hi" if w2 / len(L10) >= 0.5 else "f_w2_lo" if w2 / len(L10) < 0.3 else "f_w2_hi",
                f"{fn} 최근 {len(L10)}경기 중 2골 차 이상 승 {w2}번", w2 / len(L10) >= 0.5 or w2 / len(L10) < 0.3)
            g_ = sum(gf(x, ft) for x in L10) / len(L10)
            add("f_gf2" if g_ >= 2 else "f_gf2_no", f"{fn} 최근 경기당 득점 {g_:.1f}골", True)
            cs = sum(ga(x, ft) == 0 for x in L10)
            add("f_cs5", f"{fn} 최근 {len(L10)}경기 무실점 {cs}번", cs >= 5)
        Lv = games(ft, 8, fav)
        if len(Lv) >= 4:
            v2 = sum(mg_(x, ft) >= 2 for x in Lv)
            add("f_venue", f"{fn} 최근 {'홈' if fav == 'h' else '원정'} {len(Lv)}경기 중 2골 차 이상 승 {v2}번", v2 / len(Lv) >= 0.5)
        L5 = games(ft, 5)
        if len(L5) >= 4:
            add("f_l5_w2", f"{fn} 최근 5경기 마핸(2골 차+) 승 {sum(mg_(x, ft) >= 2 for x in L5)}번", sum(mg_(x, ft) >= 2 for x in L5) >= 3)
            add("f_l5_w1", f"{fn} 최근 5경기 1골 차 승 {sum(mg_(x, ft) == 1 for x in L5)}번", sum(mg_(x, ft) == 1 for x in L5) >= 3)
        O10 = games(ot, 10)
        if len(O10) >= 6:
            l2 = sum(mg_(x, ot) <= -2 for x in O10)
            add("o_l2_hi" if l2 / len(O10) >= 0.4 else "o_l2_lo", f"{on} 최근 {len(O10)}경기 중 2골 차 이상 패 {l2}번", l2 / len(O10) >= 0.4 or l2 / len(O10) < 0.2)
            a_ = sum(ga(x, ot) for x in O10) / len(O10)
            add("o_ga2", f"{on} 최근 경기당 실점 {a_:.1f}골", a_ >= 2)
            fts = sum(gf(x, ot) == 0 for x in O10)
            add("o_fts", f"{on} 최근 {len(O10)}경기 무득점 {fts}번", fts >= 4)
        Ov = games(ot, 8, opp)
        if len(Ov) >= 4:
            vl = sum(mg_(x, ot) <= -2 for x in Ov)
            add("o_venue", f"{on} 최근 {'홈' if opp == 'h' else '원정'} {len(Ov)}경기 중 2골 차 이상 패 {vl}번", vl / len(Ov) >= 0.5)
        H = [x for x in bt.get(ft, []) if ot in (str(x["h"]["id"]), str(x["a"]["id"]))][-6:]
        if len(H) >= 2:
            hm = [mg_(x, ft) for x in H]
            add("h_w2", f"맞대결 최근 {len(H)}번: {fn} 2골 차 이상 승 {sum(v >= 2 for v in hm)}번 (점수 차 " + ", ".join(f"{v:+d}" for v in hm) + ")", sum(v >= 2 for v in hm) / len(hm) >= 0.5)
            add("h_nowin", f"맞대결에서 {fn}가 못 이긴 경기 {sum(v <= 0 for v in hm)}번", any(v <= 0 for v in hm))
            add("h_avg", f"맞대결 평균 점수 차 {sum(hm) / len(hm):+.1f}", sum(hm) / len(hm) >= 1.5)
        mg = an.get("mg") or {}
        fi, oi = (0, 1) if fav == "h" else (1, 0)
        lu = mg.get("라인업")
        if lu:
            add("lu_fav", f"결장: {fn} 득점 기대 {(math.exp(lu[fi]) - 1) * 100:+.0f}% (라인업 반영)", lu[fi] <= math.log(0.95))
            add("lu_oatt", f"결장: {on} 득점 기대 {(math.exp(lu[oi]) - 1) * 100:+.0f}%", lu[oi] <= math.log(0.95))
        sy = mg.get("상성")
        if sy:
            add("sy", "상성: " + (f"{fn} 쪽" if sy[fi] - sy[oi] > 0.01 else "강팀 쪽 아님"), sy[fi] - sy[oi] > 0.01)
        sc = mg.get("일정")
        if sc:
            add("sc_bad", "일정: " + (f"{fn} 쪽 불리" if sc[fi] - sc[oi] < -0.01 else "강팀에 불리하지 않음"), sc[fi] - sc[oi] < -0.01)
        lam = an.get("lam") or {}
        p2 = imp2 = od2 = None
        if lam.get("h") is not None:
            D = dist(lam["h"], lam["a"], fav)
            p2 = sum(v for k, v in D.items() if k >= 2)
            pw = sum(v for k, v in D.items() if k >= 1)
            p1 = D.get(1, 0)
            gd = (lam["h"] - lam["a"]) if fav == "h" else (lam["a"] - lam["h"])
            add("m_gd", f"모델 기대 득점 차 {gd:+.2f}골", gd >= 1.5)
        if line is not None and abs(abs(line) - 1.5) < 1e-6 and (ah.get("imp") or [None])[0] is not None:
            imp2 = ah["imp"][0] if fav == "h" else ah["imp"][1]
            od2 = am_dec((ah.get("odds") or [None, None])[0 if fav == "h" else 1])
            if p2 is not None:
                diff = p2 - imp2
                if diff >= 0.05:
                    add("m_hi", f"모델 2골 차 승 {p2 * 100:.0f}% > 배당 {imp2 * 100:.0f}%", True)
                elif diff <= -0.05:
                    add("m_lo", f"모델 2골 차 승 {p2 * 100:.0f}% < 배당 {imp2 * 100:.0f}%", True)
        add("away", f"{fn} {'원정' if fav == 'a' else '홈'} 경기", fav == "a")
        add("big", f"{fn} 큰 구단" if (m[fav].get("name") or "").lower() in BIG_CLUBS else "큰 구단 아님", (m[fav].get("name") or "").lower() in BIG_CLUBS)
        on_ = [x for x in items if x["on"]]
        worst = min([x["v"] for x in on_], default=-13.7)
        bad = [x for x in on_ if x["v"] <= -15]
        soft = [x for x in on_ if x["v"] > -10]
        if bad:
            vd, lv = "마핸 피하기 · 승까지만", "bad"
        elif len(soft) >= 2 and not [x for x in on_ if x["v"] <= -12]:
            vd, lv = "마핸 가능성은 있지만 시험상 손해 · 승까지만 권장", "soft"
        else:
            vd, lv = "마핸은 보수적으로 · 승까지만", "mid"
        out[str(m["id"])] = {"fav": fav, "fn": fn, "line": line, "p2": round(p2, 3) if p2 is not None else None,
                             "p1": round(p1, 3) if lam.get("h") is not None else None, "pw": round(pw, 3) if lam.get("h") is not None else None,
                             "imp2": imp2, "od2": round(od2, 2) if od2 else None, "items": items, "vd": vd, "lv": lv, "base": BASE,
                             "at": now.strftime("%m-%d %H:%M")}
    json.dump(out, open(os.path.join(DATA, "mh.json"), "w"), ensure_ascii=False)
    print("마핸 검증 카드:", len(out), "경기")
