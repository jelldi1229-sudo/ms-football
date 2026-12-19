"""날짜별 경기 목록 + 경기별 분석 파일을 만들고, 픽을 고정(락)·채점한다.

픽 고정 규칙 (한 번 준 픽은 바뀌지 않게)
  - 두 팀 라인업이 발표되면 그 시점의 픽으로 고정
  - 라인업이 없어도 킥오프 40분 전이 지나면 고정
  - 고정 전까지는 '예상 픽'으로 표시(라인업·결장 정보가 들어오면 바뀔 수 있음)
"""
import os, sys, json, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MODEL, DATA, MAIN, COMP_KO, ALL_COMP_KO, CUPS, NOSTAT, BIG_CLUBS, ANALYZE, ESPN, http_json, load, save, now_kst, parse_utc, KST, kst_date
import model as MD

PICKS = os.path.join(MODEL, "picks.json")
GDIR = os.path.join(DATA, "g")
os.makedirs(GDIR, exist_ok=True)


def team_js(t):
    return {"id": t["id"], "name": t["name"], "ko": MD.tko(t), "abbr": t.get("abbr"),
            "logo": f"https://a.espncdn.com/i/teamlogos/soccer/500/{t['id']}.png"}


def settle(pick, hs, as_):
    """결과: 1 적중, 0.5 반적중, 0 적특(무효), -0.5 반미적중, -1 미적중"""
    m, s = pick["mkt"], pick["sel"]
    if m == "승무패":
        r = "h" if hs > as_ else ("a" if hs < as_ else "d")
        return 1 if r == s else -1
    if m == "핸디":
        line = pick["line"] if s == "h" else -pick["line"]
        gd = (hs - as_) if s == "h" else (as_ - hs)
        def one(l):
            v = gd + l
            return 1 if v > 1e-9 else (0 if abs(v) <= 1e-9 else -1)
        if abs(line * 4) % 2 == 1:
            return (one(line - 0.25) + one(line + 0.25)) / 2
        return one(line)
    if m == "언오버":
        tot = hs + as_; line = pick["line"]
        def one(l):
            v = (tot - l) if s == "over" else (l - tot)
            return 1 if v > 1e-9 else (0 if abs(v) <= 1e-9 else -1)
        if abs(line * 4) % 2 == 1:
            return (one(line - 0.25) + one(line + 0.25)) / 2
        return one(line)
    return None


def pick_key(p):
    return (p.get("mkt"), p.get("sel"), p.get("line"))


def lineup_risk(m, book, R, absent_src, now, an):
    """라인업 위험도: 확정 / 무관 / 주의 / 민감(불투명 선수 출전 여부에 따라 픽이 바뀜)."""
    lu = an.get("lu") or {}
    hn, anm = MD.tko(m["h"]), MD.tko(m["a"])
    if all((lu.get(s) or {}).get("confirmed") for s in "ha"):
        return {"lv": "확정", "why": ["양 팀 라인업 발표"]}
    why, doubts = [], []
    for s, nm in (("h", hn), ("a", anm)):
        x = lu.get(s) or {}
        if x.get("doubt"):
            doubts += x["doubt"]
            why.append(f"{nm} 출전 불투명: {', '.join(x['doubt'][:3])}")
        sc = (an.get("sched") or {}).get(s) or {}
        ra = x.get("rot_avg")
        if sc.get("rot"):
            why.append(f"{nm} 다음 경기가 가까워 로테이션 가능성")
        elif ra is not None and ra >= 4.5 and (sc.get("rest", 9) < 3.6 or ((sc.get("next") or {}).get("gap", 9)) < 3.6):
            why.append(f"{nm} 평소 선발을 경기당 {ra}명씩 바꾸는 팀 + 빡빡한 일정")
        if x.get("pred_diff") is not None and x["pred_diff"] >= 6:
            why.append(f"{nm} 예상 라인업끼리 {x['pred_diff']}자리 차이")
    alt = None
    if doubts:
        try:
            an2 = MD.analyze(m, book, R, absent_src, now, play=set(doubts))
            p1, p2 = an["pick"], an2["pick"]
            alt = {"who": doubts[:4], "out": p1["label"], "out_mkt": p1["mkt"], "out_fin": p1.get("fin"),
                   "play": p2["label"], "play_mkt": p2["mkt"], "play_fin": p2.get("fin"), "flip": pick_key(p1) != pick_key(p2)}
        except Exception as e:
            print("민감도 계산 실패", m["id"], e)
    if alt and alt["flip"]:
        lv = "민감"
    elif why:
        lv = "주의"
    else:
        lv = "무관"
    return {"lv": lv, "why": why, "alt": alt}


def line_change(first, an):
    if not first:
        return None
    out = {}
    if first.get("ah_line") is not None and first["ah_line"] != an["markets"]["ah"]["line"]:
        out["ah"] = [first["ah_line"], an["markets"]["ah"]["line"]]
    if first.get("ou_line") is not None and first["ou_line"] != an["markets"]["ou"]["line"]:
        out["ou"] = [first["ou_line"], an["markets"]["ou"]["line"]]
    return out or None


# ───────────────────────── 억까(운이 나빴던 미적중) ─────────────────────────
GOALS = ("goal", "goal---header", "goal---volley", "goal---free-kick", "penalty---scored", "own-goal")
XG_NEED, SOT_NEED, SOT_GOAL = 0.5, 0.8, 0.35


def _margin(pk, x):
    """기대득점 x=[홈, 원정]으로 본 그 픽의 여유(+면 적중 쪽)."""
    m, s, xh, xa = pk["mkt"], pk["sel"], x[0], x[1]
    if m == "승무패":
        return (xh - xa) if s == "h" else (xa - xh) if s == "a" else None
    if m == "핸디":
        line = pk["line"] if s == "h" else -pk["line"]
        return ((xh - xa) if s == "h" else (xa - xh)) + line
    if m == "언오버":
        return (xh + xa - pk["line"]) if s == "over" else (pk["line"] - xh - xa)
    return None


def luck(pk, m, XG):
    """미적중이 운 탓이었는지: 85분 이후 골로 뒤집힘 / 기대득점(xG)이나 유효슈팅으로는 적중 쪽 / 우리 쪽 이른 퇴장.
    모델을 고칠 일이 아닌 미적중을 표시하려는 것 (표시 전용)."""
    res = pk.get("res")
    if res is None or res >= 0:
        return None
    s = MD.summ(m["id"]) or {}
    h, a = m["h"]["id"], m["a"]["id"]
    why, st = [], []
    stats = s.get("stats") or {}
    sot = None
    out = {"sc": [m["hs"], m["as"]]}
    if h in stats and a in stats:
        th, ta = stats[h].get("totalShots"), stats[a].get("totalShots")
        oh, oa = stats[h].get("shotsOnTarget"), stats[a].get("shotsOnTarget")
        if th is not None and ta is not None:
            out["sh"] = [th, ta]
            st.append(f"슈팅 {th:.0f}:{ta:.0f}" + (f" (유효 {oh:.0f}:{oa:.0f})" if oh is not None and oa is not None else ""))
        if oh is not None and oa is not None:
            sot = [oh * SOT_GOAL, oa * SOT_GOAL]
            out["so"] = [oh, oa]
    x = XG.get(m["id"])
    if x:
        st.append(f"기대득점 {x[0]:.2f}:{x[1]:.2f}")
        out["xg"] = x
    # 1) 85분 이후 골로 뒤집힘
    ev = sorted([e for e in s.get("ev") or [] if e[0] in GOALS and e[1] is not None], key=lambda e: e[1])
    hs = sum(1 for e in ev if e[2] == h); as_ = sum(1 for e in ev if e[2] == a)
    if (hs, as_) == (m["hs"], m["as"]):
        h85 = sum(1 for e in ev if e[2] == h and e[1] < 85); a85 = sum(1 for e in ev if e[2] == a and e[1] < 85)
        r85 = settle(pk, h85, a85)
        if r85 is not None and r85 > res:
            late = [f"{e[1]}분" for e in ev if e[1] >= 85]
            out["late"] = [[e[1], "h" if e[2] == h else "a"] for e in ev if e[1] >= 85]
            why.append(f"85분까지 {h85}:{a85}{'면 적중' if r85 > 0 else '면 적특' if r85 == 0 else '면 반미적중'}이었는데 {', '.join(late)} 골로 뒤집힘")
    # 2) 경기 내용(기대득점)으로는 적중 쪽
    if x:
        v = _margin(pk, x)
        if v is not None and v >= XG_NEED:
            why.append(f"기대득점 {x[0]:.1f}:{x[1]:.1f} — 경기 내용으로는 적중 쪽")
    elif sot:
        v = _margin(pk, sot)
        if v is not None and v >= SOT_NEED:
            why.append(f"유효슈팅으로 본 예상 골 {sot[0]:.1f}:{sot[1]:.1f} — 경기 내용으로는 적중 쪽")
    # 3) 우리가 고른 쪽의 이른 퇴장 (승무패·핸디)
    if pk["mkt"] in ("승무패", "핸디") and pk["sel"] in ("h", "a"):
        me = h if pk["sel"] == "h" else a
        for e in s.get("ev") or []:
            if e[0] in ("red-card", "var---red-card-given") and e[2] == me and e[1] is not None and e[1] < 75:
                why.append(f"{MD.tko(m[pk['sel']])} {e[1]}분 퇴장")
                break
    out.update({"y": bool(why), "why": why, "st": " · ".join(st)})
    return out


def pick_dec(pk, mk):
    """그 픽의 소수 배당 (라인이 지금 시장 라인과 같을 때만)."""
    try:
        if pk["mkt"] == "승무패":
            o = mk["x12"].get("odds") or [None] * 3
            am = o[{"h": 0, "d": 1, "a": 2}[pk["sel"]]]
        elif pk["mkt"] == "핸디":
            if pk.get("line") != mk["ah"].get("line"):
                return None
            o = mk["ah"].get("odds") or [None] * 2
            am = o[0 if pk["sel"] == "h" else 1]
        else:
            if pk.get("line") != mk["ou"].get("line"):
                return None
            o = mk["ou"].get("odds") or [None] * 2
            am = o[0 if pk["sel"] == "over" else 1]
        return MD.am_to_dec(am) if am not in (None, 0) else None
    except Exception:
        return None


MANUAL, SEEN = {}, {}


def pick_sub(an, first):
    """서브 픽(고배당 참고): 메인(첫 픽)과 다른 픽 중 배당 1.9 이상이고 모델이 시장보다 높게 본 것 중 차이가 가장 큰 것.
    메인과 다른 종류만. 지난 시즌 시험 665경기: 적중 39%, 수익률 -1.8% (메인 63%, -2.4%). 처음 고른 걸 고정."""
    mk = an.get("markets") or {}
    best = None
    for a in (an.get("pick") or {}).get("alts") or []:
        if "sel" not in a or a.get("p") is None or a.get("imp") is None:
            continue
        if a["mkt"] == first.get("mkt"):   # 같은 종류(반대쪽 포함)는 메인과 부딪혀서 뺌
            continue
        od = pick_dec(a, mk)
        if not od or od < 1.9:
            continue
        d = a["p"] - a["imp"]
        if d > 0 and (best is None or d > best[0]):
            best = (d, a, od)
    if not best:
        return None
    d, a, od = best
    return {"mkt": a["mkt"], "sel": a["sel"], "label": a["label"], "line": a.get("line"), "p": a["p"], "imp": a["imp"],
            "fin": a.get("fin"), "od": round(od, 2), "at": now_kst().strftime("%m-%d %H:%M")}


_IX = None


def pick_sub2(an, first, m, ms):
    """서브 픽 (12-17 바꿈, 사용자 허락): 메인(첫 픽)과 다른 종류 중 최종 확률이 가장 높은 픽.
    최종 확률 3%p 안 후보끼리면 '눈여겨볼 기록'이 더 받쳐 주는 쪽(notes.support 합).
    시험 1,626경기: 53.4% 수익률 −7.1% (예전 고배당 방식 37.5% −8.8%, 앞·뒤 기간 모두 나음)."""
    global _IX
    import notes as NT
    mk = an.get("markets") or {}
    xs = []
    for a in (an.get("pick") or {}).get("alts") or []:
        if "sel" not in a or a.get("fin") is None or a["sel"] == "d" or a["mkt"] == first.get("mkt"):
            continue
        od = pick_dec(a, mk)
        if not od or (a["mkt"] == "승무패" and od < MD.MIN_X12_DEC):
            continue
        xs.append(dict(a, od=round(od, 2)))
    if not xs:
        return None
    top = max(x["fin"] for x in xs)
    near = [x for x in xs if x["fin"] >= top - 0.03]
    lam = an.get("lam")
    if len(near) > 1 and lam and lam.get("h") is not None:
        if _IX is None:
            _IX = NT.Index(ms)
        recs = NT.game_records(_IX, m)
        PM = NT._pm(lam)
        for x in near:
            x["net"] = sum(NT.support(it["kind"], it.get("scope"), hm, x, lam, PM) for it, hm in recs)
    a = max(near, key=lambda x: (x.get("net", 0), x["fin"]))
    return {"v": 2, "mkt": a["mkt"], "sel": a["sel"], "label": a["label"], "line": a.get("line"), "p": a["p"], "imp": a.get("imp"),
            "fin": a["fin"], "od": a["od"], "net": a.get("net"), "at": now_kst().strftime("%m-%d %H:%M")}


def is_pass(p):
    """패스: 라인업 발표 뒤 픽 종류가 바뀐 경기 (승무패·핸디 ↔ 언오버, 라인 이동 없음). 사이트의 isPass와 같은 기준."""
    f = p.get("first")
    if not (f and p.get("lineup") and pick_key(f) != pick_key(p)):
        return False
    if (f["mkt"] == "언오버") == (p["mkt"] == "언오버"):
        return False
    for k in ("ah_line", "ou_line"):
        if f.get(k) is not None and p.get(k) is not None and f[k] != p[k]:
            return False
    return True


def close_gap(f, ap):
    """첫 픽(f)과, 종류가 다른 대안 중 가장 높은 것의 최종 확률 차이 (지금 분석 기준)."""
    alts = ap.get("alts") or []
    if not alts or any("sel" not in a for a in alts):
        return None
    fv = lambda a: a.get("fin") if a.get("fin") is not None else a.get("p")
    ou = f["mkt"] == "언오버"
    me = [a for a in alts if a["mkt"] == f["mkt"] and a.get("sel") == f.get("sel") and (a.get("line") == f.get("line") or f["mkt"] == "승무패")]
    mine = fv(me[0]) if me else (f.get("fin") if f.get("fin") is not None else f.get("p"))
    oth = [fv(a) for a in alts if (a["mkt"] == "언오버") != ou and fv(a) is not None
           and not (a["mkt"] == "승무패" and (a.get("imp") or 0) > 1 / 1.2)]
    if mine is None or not oth:
        return None
    return round(mine - max(oth), 3)


def flow_now(f, o, lam=None, db=0.0):
    """첫 픽(f) 쪽의 지금 배당 확률 (덤 뺀 값). 핸디·언오버 라인이 바뀌었으면 모델 점수 분포로 고정 때 라인의 확률을 어림.
    배당 움직임 시험(유럽 13개 리그 6,561경기): 처음보다 5%p+ 밀린 쪽 실제 38.4%(처음 배당 45.4%), 5%p+ 몰린 쪽 51.5%(43.2%).
    돌려주는 값: (지금 확률, 라인 바뀜 여부) 또는 None"""
    if not f or f.get("imp") is None or not o:
        return None
    P = MD.am_to_p
    mk, sel = f.get("mkt"), f.get("sel")
    if mk == "승무패":
        imp = [P(o.get(k)) for k in ("h", "d", "a")]
        if not all(imp) or sel not in ("h", "d", "a"):
            return None
        return imp["hda".index(sel)] / sum(imp), False
    if mk == "핸디":
        a, b, L = P(o.get("hs")), P(o.get("as")), o.get("spread")
        if not (a and b) or L is None or f.get("line") is None:
            return None
        now = (a if sel == "h" else b) / (a + b)
        if abs(float(L) - float(f["line"])) < 1e-9:
            return now, False
        if not lam:
            return None
        M = MD.score_matrix(float(lam["h"]), float(lam["a"]), draw_boost=db or 0.0)
        def side(l):
            w, p = MD.ah_result_prob(M, l)
            w = w / (1 - p) if p < 1 else 0.5
            return w if sel == "h" else 1 - w
        return min(max(now + side(float(f["line"])) - side(float(L)), 0.01), 0.99), True
    if mk == "언오버":
        a, b, L = P(o.get("over")), P(o.get("under")), o.get("ou")
        if not (a and b) or L is None or f.get("line") is None:
            return None
        now = (a if sel == "over" else b) / (a + b)
        if abs(float(L) - float(f["line"])) < 1e-9:
            return now, False
        if not lam:
            return None
        M = MD.score_matrix(float(lam["h"]), float(lam["a"]), draw_boost=db or 0.0)
        def side(l):
            w, p = MD.p_over(M, l)
            w = w / (1 - p) if p < 1 else 0.5
            return w if sel == "over" else 1 - w
        return min(max(now + side(float(f["line"])) - side(float(L)), 0.01), 0.99), True
    return None


def goals4(lam):
    """점수 시나리오(기대 득점 포아송)로 본 4골 이상 확률. 언더 주의 신호용."""
    try:
        import math
        lh, la = float(lam["h"]), float(lam["a"])
        P = lambda l, k: math.exp(-l) * l ** k / math.factorial(k)
        return round(1 - sum(P(lh, i) * P(la, j) for i in range(4) for j in range(4) if i + j <= 3), 3)
    except Exception:
        return None


def under_warn(p):
    """언더 픽인데 4골 이상이 33% 넘는 경기 (시즌 85경기 49.4%, 실제 7경기 14%) → 추천에서 거름"""
    f = p.get("first") or p
    return f.get("mkt") == "언오버" and f.get("sel") == "under" and (p.get("g4") or 0) >= 0.33


# 리그별 추가 조건: 스페인 2부는 확률 65% 이상 픽이 오히려 덜 맞음 (시험 63경기 57.1%, 수익률 -15%) → 추천 제외
REC_MAXFIN = {"esp.2": 0.65}


# 컵대회: 연장·승부차기 경기는 90분 점수로 채점 (골 시간 표시가 90분 이하인 골만 셈)
REG90 = os.path.join(CACHE, "reg90.json")
_REG = None


def fscore(m):
    """채점에 쓸 점수 (홈, 원정). 연장·승부차기 경기는 90분 점수."""
    global _REG
    if m.get("stname") not in ("STATUS_FINAL_AET", "STATUS_FINAL_PEN"):
        return m["hs"], m["as"]
    if _REG is None:
        _REG = load(REG90, {}) or {}
    if m["id"] not in _REG:
        try:
            import re
            s = http_json(f"{ESPN}/{m['comp']}/summary?event={m['id']}")
            h = a = 0
            for k in s.get("keyEvents", []) or []:
                typ = ((k.get("type") or {}).get("type") or "").lower()
                if "goal" not in typ or "shootout" in typ or k.get("shootout"):
                    continue
                mm = re.match(r"(\d+)", (k.get("clock") or {}).get("displayValue") or "")
                if not mm or int(mm.group(1)) > 90:
                    continue
                if str((k.get("team") or {}).get("id") or "") == m["h"]["id"]:
                    h += 1
                else:
                    a += 1
            _REG[m["id"]] = [h, a]
            save(REG90, _REG)
        except Exception as e:
            print("90분 점수 실패", m["id"], e)
            return m["hs"], m["as"]
    return tuple(_REG[m["id"]])


REC_SKIP = {"eng.2"}   # 12-17 사용자 허락: 챔피언십은 추천에서 뺌 (시험 추천 68경기 48.5% −22%, 앞뒤 기간 모두 나쁨). 픽은 그대로


def close_imp(f, eid):
    """첫 픽과 같은 선택·같은 라인의 마감 배당 확률 (경기 뒤 ESPN 요약의 배당 = 마감 배당). 없으면 None."""
    s = MD.summ(eid)
    o = (s or {}).get("odds") or {}
    if not o:
        return None
    P = MD.am_to_p
    try:
        if f["mkt"] == "승무패":
            q = [P(o.get("h")), P(o.get("d")), P(o.get("a"))]
            if not all(q): return None
            return round(q["hda".index(f["sel"])] / sum(q), 3)
        if f["mkt"] == "언오버":
            if o.get("ou") is None or abs(float(o["ou"]) - float(f["line"])) > 1e-9: return None
            a, b = P(o.get("over")), P(o.get("under"))
            if not (a and b): return None
            return round((a if f["sel"] == "over" else b) / (a + b), 3)
        if f["mkt"] == "핸디":
            if o.get("spread") is None or abs(float(o["spread"]) - float(f["line"])) > 1e-9: return None
            a, b = P(o.get("hs")), P(o.get("as"))
            if not (a and b): return None
            return round((a if f["sel"] == "h" else b) / (a + b), 3)
    except Exception:
        return None
    return None


def rec_ok(p, comp=None):
    """추천 탭 기준 (사이트 renderRec과 같게). 경기 시작 전까지 매번 다시 보고, 시작 뒤에는 그대로 둔다.
    12-17: 컵대회도 같은 기준으로 추천(사용자 요청) — 성적·조합은 리그와 따로 셈 (record cup.rec, combos cup)."""
    f = p.get("first") or p
    pro = f.get("pro")
    if not isinstance(pro, list) or "상성" not in pro or ("흐름" not in pro and "일정" not in pro):
        return False
    fin = f.get("fin") if f.get("fin") is not None else f.get("p")
    if fin is None or is_pass(p) or comp in NOSTAT or comp in REC_SKIP:
        return False
    if 0.55 <= fin < 0.6 and f["mkt"] == "언오버":
        return False
    # 12-18 사용자 허락: 첫 픽 배당 1.55~1.70은 뺌 (vt4: 191경기 61.8% −0.3%, 본전) — 배당 1.7+ 칸(vrec)과 합쳐 보여 줌
    od = f.get("od")
    if od and 1.55 <= od < 1.70:
        return False
    if fin >= 0.6 and p.get("cl") is not None and p["cl"] < 0.03:
        return False
    if under_warn(p):
        return False
    if comp in REC_MAXFIN and fin >= REC_MAXFIN[comp]:
        return False
    if f["mkt"] == "언오버" and "일정" not in pro:
        return False
    if "상성" not in pro and "일정" not in pro and (fin < 0.6 or f["mkt"] == "언오버"):
        return False
    return bool(p.get("lineup") or p.get("risk") == "무관")


# 12-17 컵대회 추천 기준 (사용자 허락, cuptest2 852경기): 유럽 10개 1부 리그 팀이 한 팀이라도 있는 경기만 (2부·작은 팀끼리 392경기 50.0% −17.0%)
# 그중 승무패 픽이거나 최종 확률 65% 이상 → 201경기 67.2% +4.0% (지난 시즌 +8.5 / 이번 −0.8). 리그용 rec_ok(상성 기준)는 컵에서 121경기 62.0% −5.2%라 안 씀
TOP1 = {"eng.1", "esp.1", "ita.1", "ger.1", "fra.1", "por.1", "ned.1", "bel.1", "tur.1", "sco.1"}
CUP_EXTRA = []   # 나머지(핸디·언오버 65% 미만) 중 겹치면 넣는 상황 — cuptest3 결과로 채움: (이름, 함수(p, f, m, T1))


def top1_ids(ms, now):
    s0 = dt.datetime(now.year if now.month >= 7 else now.year - 1, 7, 1, tzinfo=dt.timezone.utc)
    return {t["id"] for m in ms if m["comp"] in TOP1 and parse_utc(m["date"]) >= s0 for t in (m["h"], m["a"])}


def cup_rec_ok(p, m, T1):
    """컵대회 추천 여부와 이유 ('' = 아님)"""
    f = p.get("first") or p
    fin = f.get("fin") if f.get("fin") is not None else f.get("p")
    if fin is None or not f.get("mkt") or is_pass(p):
        return ""
    if m["h"]["id"] not in T1 and m["a"]["id"] not in T1:
        return ""
    if not (p.get("lineup") or p.get("risk") == "무관"):
        return ""
    # 12-17 사용자 허락: 같은 쪽 그림 0~1개는 뺌 (cuptest4: 202경기 +3.5% → 173경기 68.2% +6.2%, 두 시즌 모두 나아짐)
    al = f.get("aligned") if f.get("aligned") is not None else p.get("aligned")
    if al is None or al < 2:
        return ""
    if f["mkt"] == "승무패":
        return "1부 팀 경기 · 승무패 픽"
    if fin >= 0.65:
        return "1부 팀 경기 · 확률 65% 이상"
    for name, fn in CUP_EXTRA:
        try:
            if fn(p, f, m, T1):
                return "1부 팀 경기 · " + name
        except Exception:
            pass
    return ""


def val_ok(p, comp):
    """12-18 배당 1.7+ 추천 (사용자 허락, valtest 1,626경기): 첫 픽이 핸디 −0.5·−1이고 배당 1.7 이상
    → 111개 68.5% +26.5% (앞 +28.6 / 뒤 +24.7), 챔피언십·A리그 빼면 102개 +28.6%. 기존 추천과 따로 셈."""
    f = p.get("first") or {}
    if comp in CUPS or comp in NOSTAT or comp in REC_SKIP or is_pass(p):
        return False
    if f.get("mkt") != "핸디" or f.get("line") is None or float(f["line"]) not in (-0.5, -1.0):
        return False
    if not f.get("od") or f["od"] < 1.7:
        return False
    return bool(p.get("lineup") or p.get("risk") == "무관")


# 12-19 2차: 이름 맞추기 추가 규칙 + 예상 라인업 교차 확인을 넣은 뒤, 그 전에 고정된 예정 경기 전부를 한 번 더 다시 봄 (사용자 지시)
REPICK2_CUT = "12-19 04:30"     # 이 시각 전에 고정된 첫 픽만
REPICK2_WHY = "12-19 예상 라인업 교차 확인·선수 이름 맞추기 고친 뒤 다시 분석"
REPICK3_CUT = "12-20 01:50"     # 12-20 사용자 지시: 결장 계산(핵심 선수만, 대신 뛰는 선수와 비교)을 바꾼 뒤 예정 경기 첫 픽 한 번 다시 고름
REPICK3_WHY = "12-20 결장 계산을 바꾼 뒤 다시 분석 (핵심 선수만 반영, 대신 뛰는 선수와 비교)"
try:
    _XS2 = json.load(open(os.path.join(CACHE, "xsrc.json")))
except Exception:
    _XS2 = {}
try:   # 12-19: 첫 픽 다시 고를 경기 {경기번호: 이유}
    REPICK = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "model", "repick.json")))
except Exception:
    REPICK = {}


def big_bet(pk, m, an):
    """12-18 큰 구단 승 추천 (사용자 허락, bigrec: 큰 구단 승 최종 50~70% 142경기 75.4% +15.7%, 배당 1.4 미만 새 경기는 손해라 뺌).
    한쪽만 큰 구단, 그 팀 승(승무패) 최종 확률 50~70%, 배당 1.4 이상, 라인업 나왔거나 무관, 컵·A리그·챔피언십 빼고."""
    if m["comp"] in CUPS or m["comp"] in NOSTAT or m["comp"] in REC_SKIP:
        return None
    hb, ab = (m["h"].get("name") or "").lower() in BIG_CLUBS, (m["a"].get("name") or "").lower() in BIG_CLUBS
    if hb == ab or not (pk.get("lineup") or pk.get("risk") == "무관"):
        return None
    bs = "h" if hb else "a"
    a = next((x for x in ((an.get("pick") or {}).get("alts") or []) if x.get("mkt") == "승무패" and x.get("sel") == bs), None)
    if not a:
        return None
    fin = a.get("fin") if a.get("fin") is not None else a.get("p")
    od = pick_dec({"mkt": "승무패", "sel": bs}, an.get("markets") or {})
    if fin is None or not (0.5 <= fin < 0.7) or not od or od < 1.4:
        return None
    return {"mkt": "승무패", "sel": bs, "line": None, "label": a.get("label") or (MD.tko(m[bs]) + " 승"),
            "p": a.get("p"), "imp": a.get("imp"), "fin": round(fin, 3), "od": round(od, 2),
            "at": now_kst().strftime("%m-%d %H:%M")}


VREC_ON = False   # 12-19 사용자 요청: 배당 1.7+ 추천 없앰 (원래 추천만). 시작한 경기의 예전 기록은 그대로


def rec_any(pk, m, T1):
    pk["vrec"] = val_ok(pk, m["comp"]) if VREC_ON else False
    if m["comp"] in CUPS:
        why = cup_rec_ok(pk, m, T1)
        pk["crw"] = why or None
        return bool(why)
    return rec_ok(pk, m["comp"])


def run(ms, R, absent_src, book, days=(-1, 0, 1, 2)):
    global MANUAL, SEEN
    MANUAL = load(os.path.join(MODEL, "manual_rec.json"), {}) or {}
    SEEN = load(os.path.join(MODEL, "rec_seen.json"), {}) or {}
    now = dt.datetime.now(dt.timezone.utc)
    picks = load(PICKS, {}) or {}
    XG = load(os.path.join(CACHE, "xg.json"), {}) or {}
    EHD = (load(os.path.join(CACHE, "eh.json"), {}) or {}).get("g", {})
    dates = [kst_date(d) for d in days]
    T1 = top1_ids(ms, now)
    by_date = {d: [] for d in dates}
    for m in ms:
        if m["comp"] not in ANALYZE:
            continue
        kd = parse_utc(m["date"]).astimezone(KST).strftime("%Y-%m-%d")
        if kd in by_date:
            by_date[kd].append(m)
    n_an = 0
    for d in dates:
        old = load(os.path.join(DATA, d + ".json"), {}) or {}
        old_g = {g["eid"]: g for g in old.get("games", [])}
        games = []
        for m in sorted(by_date[d], key=lambda m: (ANALYZE.index(m["comp"]), m["date"])):
            eid = m["id"]
            kick = parse_utc(m["date"])
            started = m["state"] in ("in", "post") or now >= kick
            pk = picks.get(eid)
            gfile = os.path.join(GDIR, eid + ".json")
            _ml = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "model", "manual_lineup.json")
            try:
                _man = eid in json.load(open(_ml))
            except Exception:
                _man = False
            # 직접 입력한 라인업이 있는데 아직 라인업 전에 고정된 경기는 한 번 다시 분석해서 확정 (첫 픽은 그대로)
            redo = bool(_man and pk and pk.get("locked") and not pk.get("lineup"))
            # 12-19 사용자 지시: 선수 이름 맞추기 오류로 결장·제외를 잘못 본 경기는 시작 전이면 한 번 다시 분석해서 첫 픽이 바뀌면 바꿈 (원래 픽은 first_old)
            rep = bool(pk and eid in REPICK and not pk.get("repicked"))
            # 2차: 다른 출처 자료가 들어왔거나 킥오프 3시간 안이면 한 번
            rep2 = bool(pk and pk.get("first") and not pk.get("repicked2") and (pk["first"].get("at") or "") < REPICK2_CUT
                        and (eid in _XS2 or (kick - now).total_seconds() <= 30 * 3600))
            rep3 = bool(pk and pk.get("first") and not pk.get("repicked4") and (pk["first"].get("at") or "") < REPICK3_CUT)   # 12-20 01시 핵심 선수 기준 다듬은 뒤 한 번 더
            if not started and (redo or rep or rep2 or rep3 or not (pk and pk.get("locked"))):
                try:
                    an = MD.analyze(m, book, R, absent_src, now)
                    n_an += 1
                except Exception as e:
                    import traceback; traceback.print_exc()
                    print("분석 실패", eid, m["h"]["name"], m["a"]["name"], e)
                    an = None
                if an:
                    lu = an["lineup"]["h"]["confirmed"] and an["lineup"]["a"]["confirmed"]
                    lock = lu or (kick - now).total_seconds() <= 40 * 60
                    p = an["pick"]
                    new_al = an["story"]["aligned"]
                    old = pk or {}
                    if old.get("aligned") is not None and old["aligned"] != new_al:
                        al_prev, al_chg = old["aligned"], now_kst().strftime("%m-%d %H:%M")
                    else:
                        al_prev, al_chg = old.get("al_prev"), old.get("al_chg")
                    risk = lineup_risk(m, book, R, absent_src, now, an)
                    an["risk"] = risk
                    pro = sorted(an["story"].get("groups") or [])
                    cur = {"mkt": p["mkt"], "sel": p["sel"], "label": p["label"], "line": p.get("line"),
                           "p": p["p"], "imp": p.get("imp"), "fin": p.get("fin"), "edge": p["edge"], "gap": p.get("gap"),
                           "aligned": new_al, "at": now_kst().strftime("%m-%d %H:%M"),
                           "ah_line": an["markets"]["ah"]["line"], "ou_line": an["markets"]["ou"]["line"], "risk": risk["lv"],
                           "pro": pro}
                    cur["od"] = pick_dec(cur, an["markets"])
                    p["od"] = cur["od"]
                    # 첫 픽: 배당이 있고 킥오프 48시간 안에 처음 나온 픽을 그 라인 그대로 고정 (이후 절대 안 바뀜)
                    first = old.get("first")
                    first_old = old.get("first_old")
                    if rep and first and p.get("has_odds") and pick_key(first) != pick_key(cur):
                        first_old = dict(first)
                        first = dict(cur, re=REPICK[eid])
                        old = dict(old, sub=None)
                        print("   첫 픽 다시 고름", m["h"]["name"], "-", m["a"]["name"], first_old.get("label"), "→", first.get("label"))
                    if rep2 and first and p.get("has_odds") and pick_key(first) != pick_key(cur):
                        if first_old and pick_key(first_old) == pick_key(cur):   # 원래 픽으로 돌아감
                            first, first_old = dict(first_old), None
                            print("   첫 픽 원래대로", m["h"]["name"], "-", m["a"]["name"], first.get("label"))
                        else:
                            first_old = first_old or dict(first)
                            print("   첫 픽 다시 고름(2차)", m["h"]["name"], "-", m["a"]["name"], first.get("label"), "→", cur.get("label"))
                            first = dict(cur, re=REPICK2_WHY)
                        old = dict(old, sub=None)
                    if rep3 and first and p.get("has_odds") and pick_key(first) != pick_key(cur):
                        if first_old and pick_key(first_old) == pick_key(cur):
                            first, first_old = dict(first_old), None
                            print("   첫 픽 원래대로(3차)", m["h"]["name"], "-", m["a"]["name"], first.get("label"))
                        else:
                            first_old = first_old or dict(first)
                            print("   첫 픽 다시 고름(3차)", m["h"]["name"], "-", m["a"]["name"], first.get("label"), "→", cur.get("label"))
                            first = dict(cur, re=REPICK3_WHY)
                        old = dict(old, sub=None)
                    if not first and p.get("has_odds") and (kick - now).total_seconds() <= 48 * 3600:
                        first = dict(cur)
                    # 첫 픽이 지금 픽과 같으면 그 픽을 받쳐준 갈래를 최신으로 맞춰 둠 (추천 탭용, 표시 전용)
                    if first and pick_key(first) == pick_key(cur):
                        first["pro"] = pro
                    # 서브 픽: 첫 픽이 생긴 뒤 처음 고른 것을 고정
                    # 12-17: 새 방식(v 2)으로 바꿈 — 아직 시작 안 한 경기는 예전 방식으로 고정된 것도 한 번 다시 고름 (사용자 허락)
                    sub = old.get("sub")
                    if first and (not sub or sub.get("v") != 2):
                        try:
                            sub = pick_sub2(an, first, m, ms) or sub
                        except Exception as e:
                            print("서브 픽 실패", eid, e)
                    picks[eid] = dict(cur, comp=m["comp"], cup=m["comp"] in CUPS, date=m["date"], h=m["h"]["name"], a=m["a"]["name"],
                                      locked=bool(lock), lineup=bool(lu), has_odds=p.get("has_odds"),
                                      al_prev=al_prev, al_chg=al_chg, first=first, sub=sub)
                    if first_old:
                        picks[eid]["first_old"] = first_old
                    if rep or (pk and pk.get("repicked")):
                        picks[eid]["repicked"] = True
                    if rep2 or (pk and pk.get("repicked2")):
                        picks[eid]["repicked2"] = True
                    if pk and pk.get("repicked3"):
                        picks[eid]["repicked3"] = True
                    if rep3 or (pk and pk.get("repicked4")):
                        picks[eid]["repicked4"] = True
                    an["pick_state"] = {"locked": bool(lock), "lineup": bool(lu), "at": cur["at"], "al_prev": al_prev, "al_chg": al_chg}
                    an["first"] = first
                    if first_old:
                        an["first_old"] = first_old
                    an["sub"] = sub
                    an["line_chg"] = line_change(first, an)
                    save(gfile, {"eid": eid, "comp": m["comp"], "compKo": ALL_COMP_KO[m["comp"]], "cup": m["comp"] in CUPS, "rnd": m.get("rnd"), "kick": m["date"],
                                 "h": team_js(m["h"]), "a": team_js(m["a"]), "venue": m.get("venue"), "an": an,
                                 "updated": now_kst().strftime("%Y-%m-%d %H:%M")}, compact=True)
            if started and pk and not pk.get("first"):
                pk["first"] = {k: pk.get(k) for k in ("mkt", "sel", "label", "line", "p", "imp", "fin", "edge", "gap", "aligned", "at", "risk")}
            if started and pk and not pk.get("locked"):
                pk["locked"] = True; pk["late"] = True
                g = load(gfile)
                if g and g.get("an"):
                    g["an"]["pick_state"] = {"locked": True, "lineup": pk.get("lineup"), "at": pk.get("at")}
                    save(gfile, g, compact=True)
            pk = picks.get(eid)
            if pk and pk.get("first") and os.path.exists(gfile):
                g = load(gfile)
                if g and g.get("an") and g["an"].get("first") != pk["first"]:
                    g["an"]["first"] = pk["first"]; g["an"]["line_chg"] = line_change(pk["first"], g["an"])
                    save(gfile, g, compact=True)
            pk = picks.get(eid)
            if pk and m["done"] and m.get("hs") is not None and pk.get("locked") and "res" not in pk:
                pk["res"] = settle(pk, *fscore(m)); pk["score"] = "%d-%d" % fscore(m)
            if pk and pk.get("first") and m["done"] and m.get("hs") is not None and "res" not in pk["first"]:
                pk["first"]["res"] = settle(pk["first"], *fscore(m))
            if pk and pk.get("sub") and m["done"] and m.get("hs") is not None and "res" not in pk["sub"]:
                pk["sub"]["res"] = settle(pk["sub"], *fscore(m))
            if pk and pk.get("brec") and m["done"] and m.get("hs") is not None and "res" not in pk["brec"]:
                pk["brec"]["res"] = settle(pk["brec"], *fscore(m))
            # 첫 픽 배당이 없으면 저장된 분석의 시장에서 채움 (조합 계산용)
            if pk and pk.get("first") and pk["first"].get("od") is None and os.path.exists(gfile):
                g0 = load(gfile, {}) or {}
                mk0 = (g0.get("an") or {}).get("markets")
                if mk0:
                    pk["first"]["od"] = pick_dec(pk["first"], mk0)
            # 억까 표시: 끝난 지 4일 안 된 경기는 매번 다시 봄 (기대득점이 늦게 들어올 수 있음)
            if pk and m["done"] and m.get("hs") is not None and (now - kick).days <= 4:
                for obj in (pk.get("first"), pk):
                    if obj and obj.get("res") is not None:
                        try:
                            L = luck(obj, m, XG)
                        except Exception as e:
                            print("억까 판단 실패", eid, e); L = None
                        if L:
                            obj["luck"] = L
                        else:
                            obj.pop("luck", None)
                # 경기 상세 파일에도 바로 반영
                if pk.get("first") and os.path.exists(gfile):
                    g = load(gfile)
                    if g and g.get("an") and g["an"].get("first") != pk["first"]:
                        g["an"]["first"] = pk["first"]; save(gfile, g, compact=True)
            # 이미 고정된 경기는 다시 분석하지 않으니, 저장된 분석에서 첫 픽을 받쳐준 갈래를 가져옴 (같은 픽일 때만)
            if pk and (pk.get("first") or pk) and not (pk.get("first") or pk).get("pro") and not started and os.path.exists(gfile):
                g0 = load(gfile)
                an0 = (g0 or {}).get("an") or {}
                p0 = an0.get("pick"); f0 = pk.get("first") or pk
                if p0 and pick_key(f0) == pick_key(p0) and (an0.get("story") or {}).get("groups") is not None:
                    f0["pro"] = sorted(an0["story"]["groups"])
            # 근소: 첫 픽과 종류가 다른(승무패·핸디 ↔ 언오버) 가장 좋은 대안의 확률 차이. 3%p 미만이면 확정 전후로 픽이 뒤집히기 쉬움
            #   시험 기록: 확률 60% 이상에서 근소 62경기 51.6% / 나머지 66.6% (앞·뒤 절반 모두 낮음)
            if pk and pk.get("first") and not started and os.path.exists(gfile):
                try:
                    pk["cl"] = close_gap(pk["first"], ((load(gfile, {}) or {}).get("an") or {}).get("pick") or {})
                    pk["g4"] = goals4((((load(gfile, {}) or {}).get("an") or {}).get("lam")))
                except Exception as e:
                    print("근소 계산 실패", eid, e)
            # 배당 흐름: 첫 픽 고정 뒤 그 쪽 배당이 몰렸는지 밀렸는지 (킥오프 전까지 갱신마다 기록, 시작하면 멈춤 → 마지막 값이 마감 근처)
            if pk and pk.get("first") and not started:
                try:
                    g0 = load(gfile, {}) or {}
                    an0 = g0.get("an") or {}
                    fl = flow_now(pk["first"], (MD.summ(eid) or {}).get("odds"), an0.get("lam"), an0.get("db") or 0.0)
                    if fl:
                        nowp, lc = fl
                        F0 = pk.get("flow") or {}
                        hist = F0.get("h") or [[pk["first"].get("at"), pk["first"]["imp"]]]
                        at = now_kst().strftime("%m-%d %H:%M")
                        if abs(hist[-1][1] - nowp) >= 0.003:
                            hist = (hist + [[at, round(nowp, 3)]])[-30:]
                        pk["flow"] = {"now": round(nowp, 3), "mv": round(nowp - pk["first"]["imp"], 3), "lc": lc, "at": at, "h": hist}
                except Exception as e:
                    print("배당 흐름 실패", eid, e)
            # 추천 여부: 경기 시작 전까지만 갱신 → 시작한 뒤에는 그날 추천했던 그대로 남음
            if pk and not started:
                pk["rec"] = rec_any(pk, m, T1)
                try:   # 12-18 큰 구단 승 추천: 시작 전까지 갱신, 시작 뒤 그대로
                    bb = big_bet(pk, m, (load(gfile, {}) or {}).get("an") or {}) if os.path.exists(gfile) else None
                except Exception as e:
                    print("큰 구단 추천 실패", eid, e); bb = None
                if bb:
                    pk["brec"] = bb
                else:
                    pk.pop("brec", None)
                # 직접 넣은 추천 (model/manual_rec.json): 모델 추천과 성적을 따로 셈
                if eid in MANUAL and pk.get("first"):
                    pk["rec"] = True; pk["manual"] = True
                elif pk.get("manual"):
                    pk.pop("manual", None)
                # 시작 전에 한 번이라도 추천에 떴던 경기 (떴다가 빠진 추천을 따로 셈)
                if pk["rec"] and eid not in SEEN:
                    SEEN[eid] = now_kst().strftime("%m-%d %H:%M")
            if pk:
                pk["drop"] = bool(eid in SEEN and not pk.get("rec"))
            elif pk and "rec" not in pk:
                pk["rec"] = rec_any(pk, m, T1)   # 이 기능 이전에 시작한 경기: 고정된 상태로 한 번만 채움
            # 로또픽용 후보: 시작 전 경기의 승·무·패, 핸디 양쪽, 언오버 양쪽 (확률·배당)
            cands = None
            if not started and os.path.exists(gfile) and m["comp"] not in CUPS and m["comp"] not in NOSTAT:
                an_c = (load(gfile, {}) or {}).get("an") or {}
                mk_c = an_c.get("markets"); alts = (an_c.get("pick") or {}).get("alts") or []
                if mk_c and alts:
                    cands = []
                    # 예전에 저장된 분석은 sel·line이 없어서 순서로 채움 (승·무·패, 핸디 홈·원정, 오버·언더)
                    SEQ = [("승무패", "h", None), ("승무패", "d", None), ("승무패", "a", None), ("핸디", "h", "ah"), ("핸디", "a", "ah"), ("언오버", "over", "ou"), ("언오버", "under", "ou")]
                    if len(alts) == 7 and any("sel" not in a for a in alts):
                        alts = [dict(a, sel=q[1], line=(mk_c[q[2]].get("line") if q[2] else None)) for a, q in zip(alts, SEQ)]
                    for a in alts:
                        od = pick_dec(a, mk_c)
                        fin = a.get("fin") if a.get("fin") is not None else a.get("p")
                        if od and fin:
                            cands.append([a["mkt"], a["sel"], a.get("line"), a["label"], round(fin, 3), round(od, 2)])
                    # 3way 핸디(유럽식, 핸디 무승부 포함) — API-Football Bet365 배당 + 모델 점수 확률 반반
                    eh = EHD.get(eid)
                    lam = an_c.get("lam") or {}
                    if eh and lam.get("h") is not None:
                        M = MD.score_matrix(lam["h"], lam["a"])
                        N = M.shape[0]
                        H, A = MD.tko(m["h"]), MD.tko(m["a"])
                        for Ls, ods in eh.items():
                            L = float(Ls)
                            if abs(L) > 3 or L == 0 or not all(ods):
                                continue
                            ph = sum(M[i, j] for i in range(N) for j in range(N) if i + L > j)
                            pd = sum(M[i, j] for i in range(N) for j in range(N) if i + L == j)
                            pa = max(0.0, 1 - ph - pd)
                            inv = [1 / x for x in ods]; tot = sum(inv)
                            imp = [x / tot for x in inv]
                            Lh, La = f"{L:+g}", f"{-L:+g}"
                            for sel, pm, pi, od, lab in (("h", ph, imp[0], ods[0], f"{H} {Lh} 승"), ("d", pd, imp[1], ods[1], f"핸디 무 ({H} {Lh})"), ("a", pa, imp[2], ods[2], f"{A} {La} 승")):
                                cands.append(["3way핸디", sel, L, lab, round(0.5 * pm + 0.5 * pi, 3), round(od, 2)])
            games.append({
                "eid": eid, "comp": m["comp"], "compKo": ALL_COMP_KO[m["comp"]], "kick": m["date"],
                "cup": m["comp"] in CUPS, "rnd": m.get("rnd"), "ns": m["comp"] in NOSTAT,
                "state": m["state"], "detail": m.get("detail"), "done": m["done"],
                "score": {"h": m.get("hs"), "a": m.get("as")} if m.get("hs") is not None and m["state"] != "pre" else None,
                "h": team_js(m["h"]), "a": team_js(m["a"]),
                "pick": {k: pk.get(k) for k in ("mkt", "sel", "label", "line", "p", "imp", "fin", "edge", "gap", "locked", "lineup", "res", "at", "aligned", "al_prev", "al_chg", "first", "risk", "ah_line", "ou_line", "luck", "od", "rec", "cl", "sub", "manual", "drop", "g4", "flow", "crw", "vrec", "brec")} if pk else None,
                "c": cands,
                "pro": ((pk.get("first") or pk).get("pro") if pk else None),
                "has": os.path.exists(gfile),
            })
        save(os.path.join(DATA, d + ".json"), {"date": d, "games": games, "updated": now_kst().strftime("%Y-%m-%d %H:%M")}, compact=True)
        print(d, "경기", len(games))
    # 지난 날짜 중 범위 밖 미채점 경기도 채점
    byid = {m["id"]: m for m in ms}
    for eid, pk in picks.items():
        m = byid.get(eid)
        if m and pk.get("locked") and "res" not in pk and m["done"] and m.get("hs") is not None:
            pk["res"] = settle(pk, *fscore(m)); pk["score"] = "%d-%d" % fscore(m)
        if m and pk.get("first") and "res" not in pk["first"] and m["done"] and m.get("hs") is not None:
            pk["first"]["res"] = settle(pk["first"], *fscore(m))
        if m and pk.get("sub") and "res" not in pk["sub"] and m["done"] and m.get("hs") is not None:
            pk["sub"]["res"] = settle(pk["sub"], *fscore(m))
        if m and pk.get("brec") and "res" not in pk["brec"] and m["done"] and m.get("hs") is not None:
            pk["brec"]["res"] = settle(pk["brec"], *fscore(m))
        if m and not pk.get("locked") and m["state"] in ("in", "post"):
            pk["locked"] = True; pk["late"] = True
    save(PICKS, picks)
    # 알림 서버가 1분마다 라인업을 보려고 읽는 작은 목록 (30시간 안 경기, 아직 라인업 고정 전)
    try:
        lw = []
        try:
            import injuries as _IJ
            _fu = dict(load(os.path.join(CACHE, "fm_url.json"), {}) or {}, **_IJ.FM_URL)
            save(os.path.join(CACHE, "fm_url.json"), {k: v for k, v in _fu.items() if k in picks})
        except Exception:
            _fu = {}
        for eid, pk in picks.items():
            k = pk.get("date")
            if not k or not pk.get("comp"):
                continue
            mins = (parse_utc(k) - now).total_seconds() / 60
            if 0 < mins <= 30 * 60:
                lw.append({"e": eid, "c": pk["comp"], "k": k, "lu": bool(pk.get("lineup")), "lk": bool(pk.get("locked")), "u": _fu.get(eid)})
        save(os.path.join(DATA, "luwatch.json"), {"at": now_kst().strftime("%Y-%m-%d %H:%M"), "g": lw}, compact=True)
    except Exception as e:
        print("라인업 목록 실패(계속):", e)
    save(os.path.join(MODEL, "rec_seen.json"), SEEN)
    try:
        combos(picks, byid, now)
    except Exception as e:
        print("조합 만들기 실패(계속):", e)
    print("분석", n_an, "경기")
    return picks


# ───────────────────────── 추천 조합 ─────────────────────────
COMBOS = os.path.join(MODEL, "combos.json")
MIN2, MIN3 = 2.7, 3.0


def combos(picks, byid, now):
    """추천 픽으로 두 경기(2.7 이상, 모자라면 서브 픽)·세 경기(3.0 이상)·리그별 조합을 만든다.
    지난번에 보여준 조합 중 첫 경기가 시작된 것은 고정해서 결과까지 남긴다 (그 뒤로 안 바뀜)."""
    old = load(COMBOS, {}) or {}
    def only_b(pk, m):
        return bool(pk.get("brec")) and not pk.get("rec") and not (pk.get("vrec") and m["comp"] not in CUPS)
    def leg(eid):
        pk, m = picks[eid], byid[eid]
        f = pk.get("first") or pk
        bk = only_b(pk, m)
        if bk:
            f = pk["brec"]
        return {"bk": bk, "eid": eid, "comp": m["comp"], "compKo": ALL_COMP_KO.get(m["comp"], m["comp"]), "kick": m["date"],
                "h": MD.tko(m["h"]), "a": MD.tko(m["a"]), "mkt": f["mkt"], "sel": f["sel"], "label": f["label"],
                "line": f.get("line"), "od": f.get("od"), "fin": f.get("fin") if f.get("fin") is not None else f.get("p"),
                "lineup": bool(pk.get("lineup"))}
    def grade(c):
        for L in c["legs"] + ([c["sub"]] if c.get("sub") else []):
            pk, m = picks.get(L["eid"]) or {}, byid.get(L["eid"])
            f = pk.get("first") or pk
            if L.get("bk") and pk.get("brec"):
                f = pk["brec"]
            if f.get("res") is not None:
                L["res"] = f["res"]
            if m and m.get("hs") is not None and m["state"] != "pre":
                L["score"] = f"{m['hs']}-{m['as']}"
        return c
    # 1) 지난번 조합 중 첫 경기가 시작된 것 → 고정
    locked = [grade(c) for c in old.get("locked", [])
              if now - parse_utc(max(L["kick"] for L in c["legs"] + ([c["sub"]] if c.get("sub") else []))) < dt.timedelta(hours=26)]   # 마지막 경기 끝나고 하루 지나면 지움
    lk_ids = {c["id"] for c in locked}
    for c in (old.get("cup") or {}).get("upcoming", []):
        c["cup"] = True
    for c in old.get("upcoming", []) + (old.get("cup") or {}).get("upcoming", []):
        if c["id"] in lk_ids:
            continue
        kicks = [parse_utc(L["kick"]) for L in c["legs"] + ([c["sub"]] if c.get("sub") else [])]
        if min(kicks) <= now:
            c["locked_at"] = now_kst().strftime("%Y-%m-%d %H:%M"); locked.append(grade(c)); lk_ids.add(c["id"])
    # 끝난 고정 조합은 결과를 영구 기록 (model/combo_hist.json, 성적 탭 리그·컵 따로)
    HIST = os.path.join(MODEL, "combo_hist.json")
    hist = load(HIST, {}) or {}
    FAC = {1: lambda o: o, 0.5: lambda o: (o + 1) / 2, 0: lambda o: 1.0, -0.5: lambda o: 0.5, -1: lambda o: 0.0}
    for c in locked:
        gs = c["legs"] + ([c["sub"]] if c.get("sub") else [])
        if c["id"] in hist or any(L.get("res") is None for L in gs):
            continue
        ret = 1.0
        for L in gs:
            ret *= FAC[L["res"]](L["od"] or 1)
        hist[c["id"]] = {"cup": bool(c.get("cup")), "kind": c["kind"], "league": c.get("league"), "sub": bool(c.get("sub")),
                         "day": c.get("day"), "od": c["od"], "pr": c["pr"], "ret": round(ret, 3), "n": len(gs),
                         "m": " / ".join(f"{L['h']}-{L['a']} {L['label']}" for L in gs)}
    save(HIST, hist)
    # 2) 아직 시작 안 한 추천 픽으로 새로 만들기 (리그·컵대회 따로)
    pool, cpool = [], []
    for eid, pk in picks.items():
        m = byid.get(eid)
        if not m or not (pk.get("rec") or (pk.get("vrec") and m["comp"] not in CUPS) or (pk.get("brec") and m["comp"] not in CUPS)) or m["state"] != "pre" or parse_utc(m["date"]) <= now:
            continue   # 12-18: 리그 조합은 원래 추천 + 배당 1.7+ 추천을 합친 목록에서
        L = leg(eid)
        if L["od"] and L["fin"]:
            (cpool if m["comp"] in CUPS else pool).append(L)
    pool.sort(key=lambda L: L["kick"]); cpool.sort(key=lambda L: L["kick"])
    def ckey(c):
        return ",".join(sorted(L["eid"] for L in c["legs"] + ([c["sub"]] if c.get("sub") else [])))
    def top(cands, lim, seen):
        cands.sort(key=lambda c: -c["pr"])
        used, res = {}, []
        for c in cands:
            k = ckey(c); gs = c["legs"] + ([c["sub"]] if c.get("sub") else [])
            if k in seen or any(used.get(L["eid"], 0) >= 2 for L in gs):
                continue
            seen.add(k)
            for L in gs:
                used[L["eid"]] = used.get(L["eid"], 0) + 1
            res.append(c)
            if len(res) == lim:
                break
        return res
    def two(P, lim, seen, lg):
        out = []
        for i in range(len(P)):
            for j in range(i + 1, len(P)):
                od, pr = P[i]["od"] * P[j]["od"], P[i]["fin"] * P[j]["fin"]
                c = {"kind": "two", "league": lg, "legs": [P[i], P[j]]}
                if od >= MIN2:
                    c.update(od=round(od, 3), pr=round(pr, 4)); out.append(c); continue
                subs = sorted([x for x in P if x is not P[i] and x is not P[j] and od * x["od"] >= MIN2], key=lambda x: -x["fin"])
                if subs:
                    sb = subs[0]
                    c.update(sub=sb, od0=round(od, 3), pr0=round(pr, 4), od=round(od * sb["od"], 3), pr=round(pr * sb["fin"], 4)); out.append(c)
        return top(out, lim, seen)
    def three(P, lim, seen, lg):
        out = []
        for i in range(len(P)):
            for j in range(i + 1, len(P)):
                for k in range(j + 1, len(P)):
                    od = P[i]["od"] * P[j]["od"] * P[k]["od"]
                    if od >= MIN3:
                        out.append({"kind": "three", "league": lg, "legs": [P[i], P[j], P[k]], "od": round(od, 3),
                                    "pr": round(P[i]["fin"] * P[j]["fin"] * P[k]["fin"], 4)})
        return top(out, lim, seen)
    # 회차: 한국 시간 오전 10시 기준, 새벽이 끝나는 날짜로 부름 (17일 낮·저녁 ~ 18일 새벽 = 18일 회차, 12-17 사용자 규칙). 같은 회차 경기끼리만 묶음
    def bday(L):
        return (parse_utc(L["kick"]).astimezone(KST) - dt.timedelta(hours=10) + dt.timedelta(days=1)).strftime("%Y-%m-%d")
    def gen(pool, cup):
        for L in pool:
            L["day"] = bday(L)
        up = []
        for day in sorted({L["day"] for L in pool}):
            D = [L for L in pool if L["day"] == day]
            got = two(D, 5, set(), None) + three(D, 5, set(), None)
            for comp in sorted({L["comp"] for L in D}):
                P = [L for L in D if L["comp"] == comp]
                got += two(P, 2, set(), comp) + three(P, 2, set(), comp)
            for c in got:
                c["day"] = day
                if cup:
                    c["cup"] = True
            up += got
        for c in up:
            c["id"] = ("cup:" if cup else "") + c.get("day", "") + ":" + (c["league"] or "all") + ":" + c["kind"] + ":" + ckey(c) + (":s" + c["sub"]["eid"] if c.get("sub") else "")
        KO = ALL_COMP_KO if cup else COMP_KO
        days = [[d, sum(1 for L in pool if L["day"] == d),
                 [[c, KO.get(c, c), sum(1 for L in pool if L["day"] == d and L["comp"] == c)] for c in sorted({L["comp"] for L in pool if L["day"] == d})]]
                for d in sorted({L["day"] for L in pool})]
        return up, days
    up, days = gen(pool, False)
    cup_up, cup_days = gen(cpool, True)
    leagues = sorted({L["comp"] for L in pool})
    out = {"at": now_kst().strftime("%Y-%m-%d %H:%M"), "upcoming": up, "locked": locked,
           "leagues": [[c, COMP_KO.get(c, c), sum(1 for L in pool if L["comp"] == c)] for c in leagues],
           "days": days, "cup": {"upcoming": cup_up, "days": cup_days}}
    save(COMBOS, out)
    save(os.path.join(DATA, "combos.json"), out, compact=True)
    print("조합: 새로", len(up), "· 컵", len(cup_up), "· 고정", len(locked), "· 결과 기록", len(hist))


def record(picks):
    """모델 성적: 첫 픽(고정) 기준이 메인, 라인업 반영 판단은 따로. 컵대회는 섞지 않고 out["cup"]에 따로."""
    allp = picks
    picks = {k: p for k, p in allp.items() if p.get("comp") not in CUPS and p.get("comp") not in NOSTAT}
    rows = [p for p in picks.values() if p.get("locked") and p.get("res") is not None]
    frows = [dict(p["first"], comp=p.get("comp"), date=p.get("date"), h=p.get("h"), a=p.get("a"), score=p.get("score"))
             for p in picks.values() if p.get("first") and p["first"].get("res") is not None]
    def agg(lst):
        n = len(lst)
        hit = sum(1 for p in lst if p["res"] > 0)
        half = sum(1 for p in lst if p["res"] in (0.5, -0.5))
        push = sum(1 for p in lst if p["res"] == 0)
        miss = sum(1 for p in lst if p["res"] < 0)
        dec = n - push
        return {"n": n, "hit": hit, "miss": miss, "push": push, "half": half,
                "rate": round(hit / dec, 3) if dec else None}
    out = {"all": agg(rows), "mkt": {}, "edge": {}, "comp": {}, "gap": {}, "lineup": {}}
    for k in ("승무패", "핸디", "언오버"):
        out["mkt"][k] = agg([p for p in rows if p["mkt"] == k])
    for lo, hi, lab in ((-1, 0.0, "0 이하"), (0.0, 0.03, "0~3%"), (0.03, 0.06, "3~6%"), (0.06, 0.10, "6~10%"), (0.10, 9, "10% 이상")):
        out["edge"][lab] = agg([p for p in rows if p.get("edge") is not None and lo < p["edge"] <= hi])
    out["fin"] = {}
    for lo, hi, lab in ((0, 0.5, "50% 미만"), (0.5, 0.55, "50~55%"), (0.55, 0.6, "55~60%"), (0.6, 0.65, "60~65%"), (0.65, 0.7, "65~70%"), (0.7, 0.75, "70~75%"), (0.75, 1.01, "75% 이상")):
        out["fin"][lab] = agg([p for p in rows if lo <= (p.get("fin") or p["p"]) < hi])
    for lo, hi, lab in ((-9, 0.25, "0.25골 미만"), (0.25, 0.5, "0.25~0.5골"), (0.5, 1.0, "0.5~1골"), (1.0, 99, "1골 이상")):
        out["gap"][lab] = agg([p for p in rows if p.get("gap") is not None and lo <= p["gap"] < hi])
    for c in MAIN:
        if c in NOSTAT:
            continue
        out["comp"][COMP_KO[c]] = agg([p for p in rows if p["comp"] == c])
    out["aligned"] = {f"{k}/5": agg([p for p in rows if min(p.get("aligned") or 0, 5) == k]) for k in (5, 4, 3, 2, 1, 0)}
    out["lineup"]["라인업 발표 후 고정"] = agg([p for p in rows if p.get("lineup")])
    out["lineup"]["라인업 전 고정"] = agg([p for p in rows if not p.get("lineup")])
    # 날짜별로 묶어 보여 주므로 최근 30일 경기를 다 넣음 (한 날짜가 잘리지 않게)
    _cut = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)).strftime("%Y-%m-%d")
    recent = [p for p in sorted(rows, key=lambda p: p["date"] or "", reverse=True) if (p["date"] or "") >= _cut][:1500]
    out["recent"] = [{"d": p["date"], "c": COMP_KO.get(p["comp"]), "m": f"{p['h']} - {p['a']}", "pick": p["label"],
                      "mkt": p["mkt"], "s": p.get("score"), "res": p["res"], "edge": p.get("edge"), "gap": p.get("gap"), "al": p.get("aligned")} for p in recent]
    out["first"] = {"all": agg(frows), "mkt": {k: agg([p for p in frows if p["mkt"] == k]) for k in ("승무패", "핸디", "언오버")},
                    "aligned": {f"{k}/5": agg([p for p in frows if min(p.get("aligned") or 0, 5) == k]) for k in (5, 4, 3, 2, 1, 0)},
                    "fin": {lab: agg([p for p in frows if lo <= (p.get("fin") if p.get("fin") is not None else p["p"]) < hi]) for lo, hi, lab in ((0, 0.5, "50% 미만"), (0.5, 0.55, "50~55%"), (0.55, 0.6, "55~60%"), (0.6, 0.65, "60~65%"), (0.65, 0.7, "65~70%"), (0.7, 0.75, "70~75%"), (0.75, 1.01, "75% 이상"))},
                    "risk": {k: agg([p for p in frows if p.get("risk") == k]) for k in ("무관", "주의", "민감", "확정")},
                    "comp": {COMP_KO[c]: agg([p for p in frows if p["comp"] == c]) for c in MAIN if c not in NOSTAT},
                    }
    both = [(p["first"], p) for p in picks.values() if p.get("first") and p["first"].get("res") is not None and p.get("res") is not None]
    out["first"]["vs"] = {"같은 픽": agg([f for f, c in both if pick_key(f) == pick_key(c)]),
                          "첫 픽 (달라진 경기)": agg([f for f, c in both if pick_key(f) != pick_key(c)]),
                          "지금 판단 (달라진 경기)": agg([c for f, c in both if pick_key(f) != pick_key(c)])}
    # 패스 신호: 라인업 발표 뒤 픽 종류가 바뀐 경기(승무패·핸디 ↔ 언오버, 라인 이동 없음) — 사이트의 isPass와 같은 기준
    graded = [p for p in picks.values() if p.get("first") and p["first"].get("res") is not None]
    pas = [p for p in graded if is_pass(p)]
    out["first"]["rec"] = agg([p["first"] for p in graded if p.get("rec") and not p.get("manual")])
    _seen = load(os.path.join(MODEL, "rec_seen.json"), {}) or {}
    _g = [(e, p) for e, p in picks.items() if p.get("first") and p["first"].get("res") is not None]
    out["first"]["recx"] = {"모델 추천 (최종)": agg([p["first"] for e, p in _g if p.get("rec") and not p.get("manual")]),
                            "직접 넣은 추천": agg([p["first"] for e, p in _g if p.get("manual")]),
                            "떴다가 빠진 추천": agg([p["first"] for e, p in _g if e in _seen and not p.get("rec")]),
                            "추천에 한 번이라도 뜬 전체": agg([p["first"] for e, p in _g if p.get("rec") or e in _seen])}
    subs = [p["sub"] for p in picks.values() if p.get("sub") and p["sub"].get("res") is not None and p["sub"].get("v") == 2]
    olds = [p["sub"] for p in picks.values() if p.get("sub") and p["sub"].get("res") is not None and p["sub"].get("v") != 2]
    _po = [((x.get("od") or 0) - 1) * x["res"] if x["res"] > 0 else x["res"] for x in olds if x["res"] != 0]
    out["sub_old"] = dict(agg(olds), roi=round(sum(_po) / len(_po), 3) if _po else None)
    _pf = [((x.get("od") or 0) - 1) * x["res"] if x["res"] > 0 else x["res"] for x in subs if x["res"] != 0]
    out["sub"] = dict(agg(subs), roi=round(sum(_pf) / len(_pf), 3) if _pf else None, mkt={k: agg([x for x in subs if x["mkt"] == k]) for k in ("승무패", "핸디", "언오버")})
    out["first"]["pass"] = {"패스 붙은 첫 픽": agg([p["first"] for p in pas]),
                            "패스 붙은 바뀐 새 픽": agg([p for p in pas if p.get("res") is not None]),
                            "패스 아닌 첫 픽 (라인업 확정 경기)": agg([p["first"] for p in graded if p.get("lineup") and not is_pass(p)])}
    fmiss = [p["first"] for p in picks.values() if p.get("first") and (p["first"].get("res") or 0) < 0]
    out["first"]["luck"] = {"miss": len(fmiss), "luck": sum(1 for f in fmiss if (f.get("luck") or {}).get("y"))}
    out["first"]["recent"] = [{"d": p["date"], "c": COMP_KO.get(p["comp"]), "m": f"{p['h']} - {p['a']}", "pick": p["label"],
                               "mkt": p["mkt"], "s": p.get("score"), "res": p["res"], "al": p.get("aligned"), "risk": p.get("risk"), "lk": bool((p.get("luck") or {}).get("y"))}
                              for p in sorted(frows, key=lambda p: p["date"] or "", reverse=True) if (p["date"] or "") >= _cut][:1500]
    # 마감 배당 비교: 첫 픽을 잡을 때 배당 확률(imp) vs 마감 배당 확률(cimp). 플러스면 마감보다 좋은 배당을 잡은 것
    for k, p in allp.items():
        f = p.get("first")
        if f and f.get("res") is not None and "cimp" not in f and f.get("imp") is not None:
            f["cimp"] = close_imp(f, k)
    cl = [p["first"] for p in picks.values() if p.get("first") and p["first"].get("cimp") is not None and p["first"].get("imp") is not None]
    def clagg(L):
        if not L:
            return {"n": 0}
        d = [f["cimp"] - f["imp"] for f in L]
        up = [f for f in L if f["cimp"] - f["imp"] > 0.005]; dn = [f for f in L if f["cimp"] - f["imp"] < -0.005]
        return {"n": len(L), "avg": round(sum(d) / len(d), 4), "up": len(up), "dn": len(dn), "same": len(L) - len(up) - len(dn),
                "up_rate": agg(up).get("rate"), "dn_rate": agg(dn).get("rate")}
    out["clv"] = {"all": clagg(cl), "mkt": {k: clagg([f for f in cl if f["mkt"] == k]) for k in ("승무패", "핸디", "언오버")},
                  "rec": clagg([picks[k]["first"] for k in picks if picks[k].get("rec") and picks[k].get("first") and picks[k]["first"].get("cimp") is not None])}
    # 컵대회 따로 (첫 픽 기준)
    cf = [dict(p["first"], comp=p.get("comp"), date=p.get("date"), h=p.get("h"), a=p.get("a"), score=p.get("score"))
          for p in allp.values() if p.get("comp") in CUPS and p.get("first") and p["first"].get("res") is not None]
    out["cup"] = {"all": agg(cf), "mkt": {k: agg([p for p in cf if p["mkt"] == k]) for k in ("승무패", "핸디", "언오버")},
                  "comp": {CUPS[c]: agg([p for p in cf if p["comp"] == c]) for c in CUPS},
                  "test": {"all": [174, 0.483], "comp": {"카라바오컵": [84, 0.488], "코파델레이": [59, 0.508], "코파이탈리아": [31, 0.419]}},
                  "recent": [{"d": p["date"], "c": CUPS.get(p["comp"]), "m": f"{p['h']} - {p['a']}", "pick": p["label"], "mkt": p["mkt"],
                              "s": p.get("score"), "res": p["res"]} for p in sorted(cf, key=lambda p: p["date"] or "", reverse=True)[:30]]}
    # 12-18: 배당 1.7+ 추천 성적 (기존 추천과 따로)
    _vf = [p["first"] for p in picks.values() if p.get("vrec") and p.get("first") and p["first"].get("res") is not None]
    _vp = [((x.get("od") or 0) - 1) * x["res"] if x["res"] > 0 else x["res"] for x in _vf if x["res"] != 0]
    out["vrec"] = dict(agg(_vf), roi=round(sum(_vp) / len(_vf), 3) if _vf else None)
    # 12-18: 큰 구단 승 추천 성적 (큰 구단 승에 건 결과)
    _bf = [p["brec"] for p in picks.values() if p.get("brec") and p["brec"].get("res") is not None]
    _bp = [((x.get("od") or 0) - 1) * x["res"] if x["res"] > 0 else x["res"] for x in _bf if x["res"] != 0]
    out["brec"] = dict(agg(_bf), roi=round(sum(_bp) / len(_bf), 3) if _bf else None)
    # 합친 추천 (원래 추천 + 배당 1.7+ + 큰 구단 승, 12-18부터 추천 탭 한 목록; 원래·1.7+에 있으면 첫 픽, 큰 구단만이면 큰 구단 승)
    _uf = [p["first"] for e, p in allp.items() if p.get("comp") not in CUPS and p.get("comp") not in NOSTAT and (p.get("rec") or p.get("vrec"))
           and not p.get("manual") and p.get("first") and p["first"].get("res") is not None]
    _uf += [p["brec"] for e, p in allp.items() if p.get("comp") not in CUPS and p.get("comp") not in NOSTAT and p.get("brec") and not (p.get("rec") or p.get("vrec"))
            and not p.get("manual") and p["brec"].get("res") is not None]
    _up = [((x.get("od") or 0) - 1) * x["res"] if x["res"] > 0 else x["res"] for x in _uf if x["res"] != 0]
    out["recu"] = dict(agg(_uf), roi=round(sum(_up) / len(_uf), 3) if _uf else None)
    # 12-17: 컵대회 추천 성적 (리그 추천과 따로)
    _cg = [(e, p) for e, p in allp.items() if p.get("comp") in CUPS and p.get("first") and p["first"].get("res") is not None]
    out["cup"]["rec"] = {"모델 추천": agg([p["first"] for e, p in _cg if p.get("rec") and not p.get("manual")]),
                         "떴다가 빠진 추천": agg([p["first"] for e, p in _cg if e in _seen and not p.get("rec")])}
    # 조합 결과 (고정된 조합이 다 끝난 것, model/combo_hist.json) — 리그·컵 따로
    _h = list((load(os.path.join(MODEL, "combo_hist.json"), {}) or {}).values())
    def cagg(xs):
        n = len(xs); hit = sum(1 for x in xs if x["ret"] > 1); miss = sum(1 for x in xs if x["ret"] < 1)
        return {"n": n, "hit": hit, "miss": miss, "push": n - hit - miss, "rate": round(hit / max(hit + miss, 1), 3) if hit + miss else None,
                "roi": round(sum(x["ret"] for x in xs) / n - 1, 3) if n else None}
    for key, cup in (("combo", False), ("cup_combo", True)):
        xs = [x for x in _h if bool(x.get("cup")) == cup]
        out[key] = {"전체": cagg(xs), "두 경기": cagg([x for x in xs if x["kind"] == "two" and not x.get("league")]),
                    "세 경기": cagg([x for x in xs if x["kind"] == "three" and not x.get("league")]),
                    "리그별 조합": cagg([x for x in xs if x.get("league")])}
    out["backtest"] = load(os.path.join(MODEL, "backtest.json"))
    out["updated"] = now_kst().strftime("%Y-%m-%d %H:%M")
    save(os.path.join(DATA, "record.json"), out, compact=True)
    return out
