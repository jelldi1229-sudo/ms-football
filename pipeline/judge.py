"""12-19 분석 흐름 판단 (사용자 지시: 경기 분석이 메인, 그 다음 배당).
1단계 경기 분석: 모델(기본 전력 + 결장·흐름·일정·홈원정·맞대결을 반영한 기대 득점)으로 어느 쪽 근거가 많은지 → 홈 / 원정 / 팽팽
2단계 배당: 우세한 쪽이
  - 역배면 → 역배 승. 무승부 가능성이 크면(무 27%+ 또는 승 40% 미만) 플핸(+0.5, 승 또는 무)
  - 정배이고 배당 1.5 이상이면 → 승 그대로
  - 정배인데 1.5 미만이면 → 마핸(2골 차+) 가능성 확인: 분석 50%+ 이고 배당도 45%+ 면 마핸, 아니면 상대 +1.5
  - 팽팽하면 → 언오버: 홈 득점·실점, 원정 득점·실점, 최근 10경기 골, 맞대결 골, 결장, 모델 기대 골을 하나씩 오버/언더로 셈
3단계: 한 줄 결론
픽(첫 픽)·추천은 안 바꿈. 결과: site/data/judge.json, 처음 판단 기록 model/judge_hist.json"""
import os, json, math, datetime as dt
from common import DATA, parse_utc
import model as MD

HIST = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "model", "judge_hist.json"))

SIDE_T = 0.12      # 분석 승 확률 차이가 이보다 작으면 팽팽
STRONG_T = 0.25    # 이보다 크면 '근거 많음'
LOW_OD = 1.5       # 정배 배당이 이보다 낮으면 마핸 확인
STRONG_W = 0.65   # 강승부 승리 픽: 근거 많음 + 분석 승 확률 이 이상 + 배당 1.5 미만
DRAW_T = 0.27      # 역배인데 무승부가 이만큼이면 플핸


def dec(a):
    try:
        a = float(a)
    except Exception:
        return None
    if a == 0:
        return None
    return round(1 + (a / 100 if a > 0 else 100 / -a), 2)


def pois(l, k):
    return math.exp(-l) * l ** k / math.factorial(k)


def ou_total(line, po):
    """언오버 배당(오버 확률)에 맞는 기대 골 (사이트 ouMu와 같은 방식)"""
    def ov(m, L):
        if abs(L * 2 - round(L * 2)) > 1e-9:
            return (ov(m, L - 0.25) + ov(m, L + 0.25)) / 2
        d = [pois(m, k) for k in range(15)]
        if abs(L - round(L)) < 1e-9:
            n = round(L); o = sum(v for k, v in enumerate(d) if k > n); u = sum(v for k, v in enumerate(d) if k < n)
            return o / (o + u)
        return sum(v for k, v in enumerate(d) if k > L)
    lo, hi = 0.3, 7.0
    for _ in range(50):
        mid = (lo + hi) / 2
        if ov(mid, line) < po:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def margin_p(lh, la):
    """홈 기준 점수 차 확률 (모델 점수표)"""
    M = MD.score_matrix(lh, la)
    P = {}
    N = M.shape[0]
    for i in range(N):
        for j in range(N):
            P[i - j] = P.get(i - j, 0) + float(M[i, j])
    return P


def grade(bet, hs, as_):
    """bet: {t: x12/ah/ou, s: h/a/over/under, l: 그 팀 기준 핸디 / 언오버 기준} → 1 적중, 0 적특, -1 미적중"""
    if bet["t"] == "x12":
        m = hs - as_ if bet["s"] == "h" else as_ - hs
        return 1 if m > 0 else -1
    if bet["t"] == "ah":
        m = (hs - as_ if bet["s"] == "h" else as_ - hs) + bet["l"]
        return 1 if m > 0 else (0 if m == 0 else -1)
    tot = hs + as_
    d = tot - bet["l"] if bet["s"] == "over" else bet["l"] - tot
    return 1 if d > 0 else (0 if d == 0 else -1)


def ou_part(an, H, A, mT, lam):
    """언오버 근거: 하나씩 오버(+1)/언더(−1)/중립(0)"""
    items = []
    ha, fl, h2, lu = an.get("ha") or {}, an.get("flow") or {}, an.get("h2h") or {}, an.get("lineup") or {}
    half = mT / 2

    def per(x, k):
        return x[k] / x["n"] if x and x.get("n") else None

    def add(t, d):
        items.append({"t": t, "d": d})

    hh = (ha.get("h") or {}).get("this") or {}
    aa = (ha.get("a") or {}).get("this") or {}
    if hh.get("n", 0) >= 4:
        g, c = per(hh, "gf"), per(hh, "ga")
        add(f"{H} 이번 시즌 홈 {hh['n']}경기 득점 {g:.1f}골" + (" — 홈에서 다득점" if g >= half + 0.5 else " — 홈 득점 적음" if g <= half - 0.45 else ""),
            1 if g >= half + 0.5 else -1 if g <= half - 0.45 else 0)
        add(f"{H} 홈 실점 {c:.1f}골" + (" — 홈에서도 많이 내줌" if c >= half + 0.4 else " — 홈 수비 단단" if c <= half - 0.45 else ""),
            1 if c >= half + 0.4 else -1 if c <= half - 0.45 else 0)
    if aa.get("n", 0) >= 4:
        g, c = per(aa, "gf"), per(aa, "ga")
        add(f"{A} 이번 시즌 원정 {aa['n']}경기 득점 {g:.1f}골" + (" — 원정에서도 많이 넣음" if g >= half + 0.4 else " — 원정 득점 적음" if g <= half - 0.45 else ""),
            1 if g >= half + 0.4 else -1 if g <= half - 0.45 else 0)
        add(f"{A} 원정 실점 {c:.1f}골" + (" — 원정에서 다실점" if c >= half + 0.5 else " — 원정 수비 단단" if c <= half - 0.45 else ""),
            1 if c >= half + 0.5 else -1 if c <= half - 0.45 else 0)
    for s, nm in (("h", H), ("a", A)):
        x = ((fl.get(s) or {}).get("l10")) or {}
        if x.get("n", 0) >= 6:
            t = (x["gf"] + x["ga"]) / x["n"]
            o = x.get("o25", 0)
            d = 1 if t >= mT + 0.4 else -1 if t <= mT - 0.4 else 0
            add(f"{nm} 최근 {x['n']}경기 경기당 {t:.1f}골 (2.5골 넘김 {o}번)", d)
    r = h2.get("rec") or {}
    if r.get("n", 0) >= 3:
        t = (r["gf"] + r["ga"]) / r["n"]
        d = 1 if t >= mT + 0.4 else -1 if t <= mT - 0.4 else 0
        add(f"맞대결 {r['n']}경기 경기당 {t:.1f}골 (2.5골 넘김 {r.get('o25', 0)}번)", d)
    al = ((lu.get("h") or {}).get("att_loss") or 0) + ((lu.get("a") or {}).get("att_loss") or 0)
    dl = ((lu.get("h") or {}).get("def_loss") or 0) + ((lu.get("a") or {}).get("def_loss") or 0)
    if al >= 0.2:
        add(f"두 팀 공격 결장 (득점 기대 합계 {round(al * 100)}%↓)", -1)
    if dl >= 0.12:
        add(f"두 팀 수비 결장 (수비 합계 {round(dl * 100)}% 약화)", 1)
    # 12-20 스타일 근거 (참고 · 시험 전이라 합계엔 안 셈)
    st = an.get("sty") or {}
    Lg, sh_, sa_ = st.get("lg") or {}, st.get("h"), st.get("a")
    if sh_ and sa_ and Lg.get("pace"):
        pc = (sh_["pace"] + sa_["pace"]) / 2
        d = 1 if pc >= Lg["pace"] * 1.08 else -1 if pc <= Lg["pace"] * 0.92 else 0
        items.append({"t": f"경기 속도: 두 팀 경기 평균 양 팀 슈팅 {pc:.1f}개 (리그 평균 {Lg['pace']:.1f})" + (" — 열린 경기 팀끼리" if d > 0 else " — 닫힌 경기 팀끼리" if d < 0 else ""), "d": d, "ref": 1})
        if Lg.get("sp") and sh_.get("spf") is not None and sa_.get("spa") is not None and sh_["gf"] >= 0.8 and sa_["ga"] >= 0.8:
            if sh_["spf"] >= Lg["sp"] * 1.3 and sa_["spa"] >= Lg["sp"] * 1.3:
                items.append({"t": f"세트피스: {H} 헤딩·프리킥·PK 골 비중 {round(sh_['spf'] * 100)}%, {A} 같은 실점 비중 {round(sa_['spa'] * 100)}%", "d": 1, "ref": 1})
        if Lg.get("sp") and sa_.get("spf") is not None and sh_.get("spa") is not None and sa_["gf"] >= 0.8 and sh_["ga"] >= 0.8:
            if sa_["spf"] >= Lg["sp"] * 1.3 and sh_["spa"] >= Lg["sp"] * 1.3:
                items.append({"t": f"세트피스: {A} 헤딩·프리킥·PK 골 비중 {round(sa_['spf'] * 100)}%, {H} 같은 실점 비중 {round(sh_['spa'] * 100)}%", "d": 1, "ref": 1})
        if sh_.get("fst") is not None and sa_.get("fst") is not None and Lg.get("fst"):
            f2 = (sh_["fst"] + sa_["fst"]) / 2
            d = -1 if f2 >= Lg["fst"] + 3 else 1 if f2 <= Lg["fst"] - 3 else 0
            items.append({"t": f"첫 슈팅 평균: {H} {sh_['fst']:.0f}분 · {A} {sa_['fst']:.0f}분 (리그 {Lg['fst']:.0f}분)", "d": d, "ref": 1})
    mm = (lam["h"] + lam["a"]) * 1.1   # 모델은 골을 약 10% 적게 봄(12-16 시험) → 보정
    d = 1 if mm >= mT + 0.25 else -1 if mm <= mT - 0.25 else 0
    add(f"분석 기대 골(골 수 보정) {mm:.1f}골 vs 배당 예상 {mT:.1f}골", d)
    return items


def judge(d, mh=None):
    an = d.get("an") or {}
    lam = an.get("lam") or {}
    mk = an.get("markets") or {}
    if lam.get("h") is None:
        return None
    H, A = d["h"].get("ko") or d["h"]["name"], d["a"].get("ko") or d["a"]["name"]
    lh, la = float(lam["h"]), float(lam["a"])
    P = margin_p(lh, la)
    ph = sum(v for k, v in P.items() if k > 0); pa = sum(v for k, v in P.items() if k < 0); pd = P.get(0, 0)
    x = mk.get("x12") or {}
    imp = x.get("imp"); od = [dec(v) for v in (x.get("odds") or [None] * 3)]
    has = bool(imp) and all(od)
    # 1단계: 근거
    hv, av = [], []
    for f in an.get("factors") or []:
        s = f.get("s") or 0
        if s >= 0.008:
            hv.append((s, f["g"], f["t"]))
        elif s <= -0.008:
            av.append((-s, f["g"], f["t"]))
    hv.sort(reverse=True); av.sort(reverse=True)
    base = an.get("base") or {}
    diff = ph - pa
    side = "h" if diff >= SIDE_T else "a" if diff <= -SIDE_T else "e"
    s1 = {"side": side, "p": [round(ph, 3), round(pd, 3), round(pa, 3)], "base": [base.get("h"), base.get("a")], "lam": [round(lh, 2), round(la, 2)],
          "hv": [[g, t] for _, g, t in hv[:5]], "av": [[g, t] for _, g, t in av[:5]], "nh": len(hv), "na": len(av)}
    if side == "e":
        s1["msg"] = f"팽팽 — 분석 승 확률 {H} {round(ph * 100)}% · {A} {round(pa * 100)}% (차이 {abs(round(diff * 100))}%p)"
    else:
        nm = H if side == "h" else A
        s1["msg"] = (f"{nm} 쪽 근거가 많음" if abs(diff) >= STRONG_T else f"{nm} 쪽이 조금 우세") + \
            f" — 분석 승 확률 {H} {round(ph * 100)}% · 무 {round(pd * 100)}% · {A} {round(pa * 100)}%"
    out = {"s1": s1, "od": od if has else None, "imp": imp if has else None, "sty": an.get("sty")}
    # 언오버 재료
    ou = mk.get("ou") or {}
    ml = ou.get("line")
    mT = None
    if ou.get("imp") and ml is not None:
        mT = ou_total(float(ml), ou["imp"][0] / (ou["imp"][0] + ou["imp"][1]))
    T = (0.2 * (lh + la) + 0.8 * mT) if mT else (lh + la) * 1.1   # 사이트 점수 시나리오와 같은 보정
    k = T / (lh + la)
    Mt = MD.score_matrix(lh * k, la * k)
    def p_ov(L):
        s = 0.0
        for i in range(Mt.shape[0]):
            for j in range(Mt.shape[1]):
                if i + j > L:
                    s += float(Mt[i, j])
        return s
    lines = [[L, round(1 - p_ov(L), 3), round(p_ov(L), 3)] for L in (1.5, 2.5, 3.5)]
    items = ou_part(an, H, A, mT or T, lam={"h": lh, "a": la})
    sc = sum(i["d"] for i in items if not i.get("ref"))
    out["ou"] = {"items": items, "score": sc, "no": sum(1 for i in items if i["d"] > 0 and not i.get("ref")), "nu": sum(1 for i in items if i["d"] < 0 and not i.get("ref")),
                 "dir": "over" if sc >= 2 else "under" if sc <= -2 else "e", "lines": lines, "ml": ml, "mT": round(mT, 2) if mT else None, "T": round(T, 2),
                 "mimp": ou.get("imp"), "mod": [dec(v) for v in ou.get("odds")] if ou.get("odds") else None}
    steps = []
    ch = None

    def bet(t, s, l, label, pm, pk=None, o=None, kind=""):
        return {"t": t, "s": s, "l": l, "label": label, "pm": round(pm, 3), "pk": round(pk, 3) if pk is not None else None,
                "od": o, "be": round(1 / pm, 2) if pm > 0.01 else None, "kind": kind}

    ah = mk.get("ah") or {}

    def ah_odds(s, l):
        """그 팀 기준 핸디 l의 실제 배당 (ESPN 주 라인이 같을 때만)"""
        if ah.get("line") is None or not ah.get("odds"):
            return None, None
        hl = l if s == "h" else -l
        if abs(float(ah["line"]) - hl) > 1e-9:
            return None, None
        i = 0 if s == "h" else 1
        return dec(ah["odds"][i]), (ah.get("imp") or [None, None])[i]

    alts = []
    if not has:
        out["kind"] = "배당 없음"
        steps.append("배당이 아직 없어요. 분석만 보여 드려요.")
    elif side in ("h", "a"):
        s, o = side, ("a" if side == "h" else "h")
        nm, on = (H, A) if s == "h" else (A, H)
        i, j = (0, 2) if s == "h" else (2, 0)
        pw = ph if s == "h" else pa
        steps.append(f"배당: {nm} 승 {od[i]:.2f} · 무 {od[1]:.2f} · {on} 승 {od[j]:.2f} (배당이 본 {nm} 승 {round(imp[i] * 100)}%)")
        # 12-20 사용자 지시: 핸디는 시장(ESPN 주 라인)에 나온 기준선으로만 (예: 시장이 -2.5면 -1.5 마핸을 만들지 않음)
        aL = float(ah["line"]) if (ah.get("line") is not None and ah.get("odds")) else None
        def sl(x):          # 그 팀 기준 시장 핸디
            return None if aL is None else (aL if x == "h" else -aL)
        def cover(x, l):    # 분석: 그 팀 점수 차 + l > 0
            return sum(v for m, v in P.items() if ((m if x == "h" else -m) + l) > 0)
        def ahlab(nmx, l):
            if l > 0:
                k = int(round(l - 0.5))
                return f"{nmx} {l:+g} (" + ("승 또는 무" if k == 0 else f"{k}골 차 패까지") + ")"
            k = int(round(-l + 0.5))
            return f"{nmx} {l:+g} (" + ("승" if k == 1 else f"{k}골 차 이상 승") + ")"
        def ahbet(x, nmx, kind):
            l = sl(x)
            if l is None:
                return None
            po, pk = ah_odds(x, l)
            return bet("ah", x, l, ahlab(nmx, l), cover(x, l), pk, po, kind)
        if aL is not None:
            steps.append(f"시장 핸디 기준선: {nm} {sl(s):+g} / {on} {sl(o):+g}")
        if od[i] > od[j]:
            out["kind"] = "역배"
            steps.append(f"분석은 {nm} 쪽인데 배당은 {nm}를 약팀으로 봄 → 역배")
            win = bet("x12", s, None, f"{nm} 승 (역배)", pw, imp[i], od[i], "역배 승")
            plus = ahbet(s, nm, "플핸") if (sl(s) is not None and sl(s) > 0) else None
            if plus and (pd >= DRAW_T or pw < 0.40):
                steps.append(f"무승부 가능성이 큼 (무 {round(pd * 100)}%, {nm} 승 {round(pw * 100)}%) → 시장 핸디 {sl(s):+g}로 꺾기")
                ch, alts = plus, [win]
            else:
                if not plus and (pd >= DRAW_T or pw < 0.40):
                    steps.append(f"무승부 가능성이 크지만 시장에 {nm} 플러스 핸디가 없음 → 역배 승")
                else:
                    steps.append(f"{nm} 승 {round(pw * 100)}%로 충분하고 무승부 {round(pd * 100)}% → 역배 승 그대로")
                ch, alts = win, ([plus] if plus else [])
        else:
            out["kind"] = "정배"
            if od[i] >= LOW_OD:
                steps.append(f"정배인데 배당 {od[i]:.2f}로 낮지 않음 → 승 그대로")
                ch = bet("x12", s, None, f"{nm} 승", pw, imp[i], od[i], "승")
                a1 = ahbet(s, nm, "플핸" if (sl(s) or 0) > 0 else ("핸디" if (sl(s) or 0) > -1 else "마핸"))
                alts = [a1] if a1 else []
            else:
                if abs(diff) >= STRONG_T and pw >= STRONG_W:
                    # 12-20 사용자 요청: 일반 승이 너무 좋은데 배당이 낮으면 '강승부 승리 픽'으로 따로 표시 (걸 형태 판단은 그대로)
                    out["strong"] = bet("x12", s, None, f"{nm} 승", pw, imp[i], od[i], "강승부 승")
                    steps.append(f"{nm} 승 근거가 아주 좋음(분석 {round(pw * 100)}%) → 배당은 낮지만 '강승부 승리 픽'으로 따로 표시")
                L = sl(s)
                if L is None or L > -1:
                    steps.append(f"정배 배당 {od[i]:.2f}로 낮지만 시장에 마핸 기준선이 없음(핸디 {L:+g}) → 승 그대로" if L is not None else f"정배 배당 {od[i]:.2f}로 낮지만 시장 핸디 배당이 없음 → 승 그대로")
                    ch = bet("x12", s, None, f"{nm} 승", pw, imp[i], od[i], "승")
                else:
                    k = int(round(-L + 0.5))
                    pc = cover(s, L)
                    po2, pk2 = ah_odds(s, L)
                    steps.append(f"정배 배당 {od[i]:.2f}로 낮음 → 시장 마핸 {L:+g}({k}골 차 이상 승) 확인")
                    mtxt = f"분석 {k}골 차+ 승 {round(pc * 100)}%" + (f" · 배당이 본 {round(pk2 * 100)}%" if pk2 is not None else "")
                    ok = pc >= 0.50 and (pk2 is None or pk2 >= 0.45)
                    if k == 2 and mh and mh.get("vd"):
                        mtxt += f" · 마핸 검증 카드: {mh['vd'].split(' · ')[0]}"
                        if mh.get("lv") == "bad":
                            ok = False
                    mbet = bet("ah", s, L, ahlab(nm, L), pc, pk2, po2, "마핸")
                    if ok:
                        steps.append(f"{mtxt} → 마핸 가능")
                        ch = mbet
                        alts = [bet("x12", s, None, f"{nm} 승", pw, imp[i], od[i], "승")]
                    else:
                        ob = ahbet(o, on, "상대 플핸")
                        steps.append(f"{mtxt} → 마핸은 어려움 → 상대 {sl(o):+g}")
                        ch = ob
                        alts = [bet("x12", s, None, f"{nm} 승", pw, imp[i], od[i], "승"), mbet]
    # ── 언오버 후보: 모든 경기에서 같이 봄 (12-19 사용자: 승부 쪽과 언오버를 동시에 보고, 제대로 된 분석으로 나온 픽끼리 비교)
    oc, osteps = None, []
    if has:
        O = out["ou"]
        dirn = O["dir"]
        if ml is None:
            osteps.append("시장에 언오버 배당이 없음 → 언오버 후보 없음")
        elif dirn == "e":
            osteps.append(f"언오버 근거 오버 {O['no']}개 · 언더 {O['nu']}개로 갈리지 않음 → 언오버 후보 없음")
        else:
            L0 = float(ml) if ml is not None else 2.5
            def pr(L):
                po = p_ov(L)
                return po if dirn == "over" else 1 - po
            line = L0   # 12-20 사용자 지시: 언오버도 시장 기준선으로만 (한 칸 옮기지 않음)
            mo = O["mod"]; mi = O["mimp"]
            o_ = (mo[0] if dirn == "over" else mo[1]) if (mo and abs(line - L0) < 1e-9) else None
            pk = (mi[0] / (mi[0] + mi[1]) if dirn == "over" else mi[1] / (mi[0] + mi[1])) if (mi and abs(line - L0) < 1e-9) else None
            lab = f"{'오버' if dirn == 'over' else '언더'} {line}"
            if pr(line) < 0.5:
                osteps.append(f"근거는 {'오버' if dirn == 'over' else '언더'} 쪽({O['no']} 대 {O['nu']})인데 확률({round(pr(line) * 100)}%)은 반대 쪽 → 분석이 서로 엇갈려서 언오버 후보 없음")
            else:
                osteps.append(f"언오버 근거 오버 {O['no']}개 · 언더 {O['nu']}개 → {lab} (분석 {round(pr(line) * 100)}%)")
                oc = bet("ou", dirn, line, lab, pr(line), pk, o_, "오버" if dirn == "over" else "언더")
                oc["str"] = "강" if abs(O["score"]) >= 4 else "보통"
    sc = ch
    if sc:
        sc["str"] = "강" if abs(diff) >= STRONG_T else "보통"
    if has:
        if side == "e":
            steps.append(f"배당: {H} 승 {od[0]:.2f} · 무 {od[1]:.2f} · {A} 승 {od[2]:.2f}")
            steps.append("승부는 팽팽 → 승부 쪽 후보 없음")
            out["kind"] = "팽팽"
        out["osteps"] = osteps
        out["sc"], out["oc"] = sc, oc
        nm_ = lambda c: f"{c['label']}" + (f" {c['od']:.2f}" if c.get("od") else "")
        if sc and oc:
            if sc["str"] != oc["str"]:
                ch = sc if sc["str"] == "강" else oc
                why = f"그림이 더 좋은 쪽: {'승부 쪽 근거가 많음' if ch is sc else '언오버 근거가 크게 몰림'} → 배당은 안 보고 {ch['label']}"
            else:
                so, oo = sc.get("od"), oc.get("od")
                if so and oo and abs(so - oo) >= 0.01:
                    ch = sc if so > oo else oc
                    why = f"두 후보 그림이 비슷함({sc['str']} · {oc['str']}) → 배당 메리트: {nm_(sc)} vs {nm_(oc)} → 더 높은 {ch['label']}"
                elif so and not oo:
                    ch = sc; why = f"두 후보 그림이 비슷한데 {oc['label']}은 실제 배당이 없음 → {sc['label']}"
                elif oo and not so:
                    ch = oc; why = f"두 후보 그림이 비슷한데 {sc['label']}은 실제 배당이 없음 → {oc['label']}"
                else:
                    ch = sc if sc["pm"] >= oc["pm"] else oc
                    why = f"두 후보 그림·배당이 비슷함 → 분석 확률이 높은 {ch['label']}"
            alts = [x for x in [sc, oc] + alts if x is not ch and x]
            out["pickwhy"] = why
        elif sc:
            ch = sc; out["pickwhy"] = "언오버 후보가 없어서 승부 쪽으로"
        elif oc:
            ch = oc; out["pickwhy"] = "승부 쪽 후보가 없어서 언오버로"
            alts = []
        else:
            ch = None; out["pickwhy"] = "두 쪽 다 제대로 된 후보가 없음 → 쉬어 가기"
            if side == "e":
                out["kind"] = "팽팽·쉬기"
    out["steps"] = steps
    out["ch"] = ch
    out["alts"] = alts
    if ch:
        k0 = s1["msg"].split(" — ")[0]
        if ch["t"] == "ou":
            out["concl"] = f"{k0} → 언오버 → {ch['label']}"
        else:
            i = 0 if side == "h" else 2
            out["concl"] = f"{k0} → {out['kind']} {od[i]:.2f} → {ch['label']}"
        if sc and oc:
            out["concl"] += " (승부·언오버 비교)"
    elif has:
        out["concl"] = f"{s1['msg'].split(' — ')[0]} → 쉬어 가기"
    else:
        out["concl"] = s1["msg"].split(" — ")[0] + " (배당 없음)"
    return out


def c8_info(pk, d, J):
    """12-20 사용자 허락: 라인업 확정 뒤에만 보여 주는 첫 픽 표시 (실제 경기 기록 기준, c8cond 조건)
    o1 골 근거 있음(언오버 근거 합 +1 이상) / o2 분석 기대 골이 배당보다 0.25골+ (오버 첫 픽) · w6 근거가 크게 몰린 승(합 0.15+)"""
    import c8cond as C
    f = pk.get("first") or {}
    if not f.get("mkt"):
        return None
    an = d.get("an") or {}
    O = J.get("ou") or {}
    F = [{"s": x.get("s", 0), "g": x.get("g", ""), "o": x.get("o", 0), "t": x.get("t", "")} for x in an.get("factors") or []]
    p = {"mkt": f["mkt"], "sel": f["sel"], "line": f.get("line"), "od": f.get("od"), "aligned": f.get("aligned"), "edge": f.get("edge")}
    k, c = C.conds(p, F, O.get("items") or [], an.get("lam"), O.get("mT"))
    r = {"lu": bool(pk.get("lineup")), "k": k}
    if k == "오버":
        r["o1"] = bool(c.get("1 골 근거 있음(+1 이상)"))
        if "2 분석 기대 골이 배당보다 0.25+" in c:
            r["o2"] = bool(c["2 분석 기대 골이 배당보다 0.25+"])
    if k == "승":
        r["w6"] = bool(c.get("6 근거가 크게 몰린 승(합 0.15+)"))
    if k == "플핸":   # 12-20 세 조건(실제 라인업 전·후, 지난 경기 시험) 모두 같은 방향 → 라인업과 상관없이 표시
        r["p4a"] = bool(c.get("4a 상대가 연승·무패 중"))
        r["p4c"] = bool(c.get("4c 상대 흐름 주축 빠짐"))
    return r


def run(ms, now):
    try:
        hist = json.load(open(HIST))
    except Exception:
        hist = {}
    try:
        mhd = json.load(open(os.path.join(DATA, "mh.json")))
    except Exception:
        mhd = {}
    out = {}
    try:
        PK = json.load(open(os.path.join(os.path.dirname(HIST), "picks.json")))
    except Exception:
        PK = {}
    up = [m for m in ms if not m.get("done") and now - dt.timedelta(hours=3) < parse_utc(m["date"]) < now + dt.timedelta(days=3)]
    for m in up:
        try:
            d = json.load(open(os.path.join(DATA, "g", f"{m['id']}.json")))
        except Exception:
            continue
        try:
            J = judge(d, mhd.get(str(m["id"])))
        except Exception as e:
            print("판단 실패", m["id"], repr(e)[:120]); continue
        if not J:
            continue
        e = str(m["id"])
        try:
            J["c8"] = c8_info(PK.get(e) or {}, d, J)
        except Exception as ex:
            print("c8 실패", e, repr(ex)[:80])
        pre = parse_utc(m["date"]) > now
        Hh = hist.setdefault(e, {})
        if pre and J.get("ch"):
            c = dict(J["ch"]); c["at"] = (now + dt.timedelta(hours=9)).strftime("%m-%d %H:%M"); c["kind2"] = J["kind"]
            if "first" not in Hh:
                Hh["first"] = c
            Hh["last"] = c
            if J.get("strong"):
                c2 = dict(J["strong"]); c2["at"] = c["at"]
                Hh.setdefault("sfirst", c2); Hh["slast"] = c2
            Hh["comp"] = m.get("comp"); Hh["cup"] = bool(d.get("cup")); Hh["kick"] = m["date"]
        if Hh.get("first"):
            J["first"] = Hh["first"]
        if Hh.get("sfirst"):
            J["sfirst"] = Hh["sfirst"]
        out[e] = J
    # 채점
    try:
        from build import fscore
    except Exception:
        fscore = lambda m: (m["hs"], m["as"])
    byid = {str(m["id"]): m for m in ms}
    for e, Hh in hist.items():
        m = byid.get(e)
        if not m or not m.get("done") or m.get("hs") is None:
            continue
        try:
            hs, as_ = fscore(m)
        except Exception:
            hs, as_ = m["hs"], m["as"]
        for k in ("first", "last", "sfirst", "slast"):
            if Hh.get(k) and Hh[k].get("res") is None:
                Hh[k]["res"] = grade(Hh[k], hs, as_)
        Hh["score"] = f"{hs}-{as_}"
    # 성적 (처음 판단 기준, 배당 있는 것만 수익)
    def summ(xs):
        n = len(xs); w = sum(1 for x in xs if x["res"] > 0); p = sum(1 for x in xs if x["res"] == 0)
        bo = [x for x in xs if x.get("od")]
        prof = sum((x["od"] - 1) if x["res"] > 0 else 0 if x["res"] == 0 else -1 for x in bo)
        return {"n": n, "w": w, "push": p, "nb": len(bo), "roi": round(prof / len(bo) * 100, 1) if bo else None}
    done = [h["first"] for h in hist.values() if h.get("first") and h["first"].get("res") is not None]
    rec = {"all": summ(done), "lg": summ([h["first"] for h in hist.values() if h.get("first") and h["first"].get("res") is not None and not h.get("cup")]),
           "cup": summ([h["first"] for h in hist.values() if h.get("first") and h["first"].get("res") is not None and h.get("cup")]), "by": {}}
    sd = [h["sfirst"] for h in hist.values() if h.get("sfirst") and h["sfirst"].get("res") is not None]
    if sd:
        rec["strong"] = summ(sd)
    for kd in ("역배 승", "플핸", "승", "마핸", "상대 플핸", "오버", "언더"):
        xs = [x for x in done if x.get("kind") == kd]
        if xs:
            rec["by"][kd] = summ(xs)
    # 오래된 기록 정리 (60일)
    cut = (now - dt.timedelta(days=60)).isoformat()
    hist = {k: v for k, v in hist.items() if (v.get("kick") or "9") >= cut[:10]}
    json.dump(hist, open(HIST, "w"), ensure_ascii=False, separators=(",", ":"))
    json.dump({"g": out, "rec": rec, "at": (now + dt.timedelta(hours=9)).strftime("%m-%d %H:%M")}, open(os.path.join(DATA, "judge.json"), "w"), ensure_ascii=False, separators=(",", ":"))
    print(f"분석 흐름 판단 {len(out)}경기, 기록 {len(hist)}경기, 채점 {rec['all']}")
