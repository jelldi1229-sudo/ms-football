"""경기 전 분석 모델.

기본 전력: 최근 3시즌(시간 가중) 득실 포아송 레이팅 → 두 팀 기대 득점.
그 위에 다섯 갈래를 '엮어서' 보정한다. 하나만 보고 결론 내지 않고, 각 갈래가 어느 쪽을 미는지와
서로 상쇄·증폭되는 관계(예: 연패 중 결장했던 주전 복귀, 피로 + 원정)를 함께 본다.
  1 상성   : 최근 10년 맞대결(홈·원정·득점·무승부), 장기 역사 기록(2010~), 스타일 상성
  2 흐름   : 최근 경기 결과·득점 흐름, 연승·연패와 그 기간의 결장자
  3 일정   : 휴식일, 직전·다음 경기(컵 포함), 원정 연속, 로테이션 가능성
  4 홈·원정: 홈/원정 성적과 레이팅 대비 차이
  5 라인업 : 확정 라인업 또는 예상 라인업, 결장자(FotMob·FPL·명단 추정), 득점 비중
"""
import os, sys, math, json, glob, datetime as dt
from collections import defaultdict
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MODEL, MAIN, COMP_KO, ALL_COMP_KO, load, parse_utc, now_kst, KST

SUM = os.path.join(CACHE, "sum")
UTC = dt.timezone.utc
EUROPE = {"uefa.champions", "uefa.europa", "uefa.europa.conf"}
RATE_COMPS = set(MAIN) | {"uefa.europa.conf"}
KO = load(os.path.join(MODEL, "names_ko.json"), {}) or {}


def tko(t):
    return KO.get(str(t["id"])) or KO.get("name:" + (t.get("name") or "")) or t.get("short") or t.get("name")


def summ(mid):
    return load(os.path.join(SUM, str(mid) + ".json"))


def season_start(d):
    y = d.year if d.month >= 7 else d.year - 1
    return dt.datetime(y, 7, 1, tzinfo=UTC)


# ───────────────────────── 레이팅 ─────────────────────────
XG_W = float(os.environ.get("XG_W") or 0)   # 슈팅 기대 득점 섞는 비율 (시험용, 기본 0)
XGF_W = float(os.environ.get("XGF_W") or 0)   # 12-18 FotMob 진짜 기대 득점(model/xg_hist.json) 섞는 비율 (시험용, 기본 0)
_XGF = None


def fm_xg(m):
    global _XGF
    if _XGF is None:
        try:
            _XGF = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "model", "xg_hist.json")))
        except Exception:
            _XGF = {}
    x = _XGF.get(str(m["id"]))
    return (float(x[0]), float(x[1])) if x and x[0] is not None and x[1] is not None else None
_XG = {}


def shot_xg(m):
    """유효 슈팅 0.30골, 빗나간 슈팅 0.03골로 만든 기대 득점 (홈, 원정) 또는 None"""
    if m["id"] in _XG:
        return _XG[m["id"]]
    s = summ(m["id"]) or {}
    st = s.get("stats") or {}
    r = None
    try:
        a, b = st.get(str(m["h"]["id"])), st.get(str(m["a"]["id"]))
        if a and b and a.get("totalShots") is not None and b.get("totalShots") is not None:
            f = lambda d: 0.30 * d.get("shotsOnTarget", 0) + 0.03 * max(d["totalShots"] - d.get("shotsOnTarget", 0), 0)
            r = (f(a), f(b))
    except Exception:
        r = None
    _XG[m["id"]] = r
    return r


HALF_LIFE = float(os.environ.get("HALF_LIFE", "240"))   # 12-20 시험: 기본 전력에서 지난 경기 무게가 절반이 되는 날 수
FL_ADJ = os.environ.get("FL_ADJ", "0") == "1"   # 12-20 시험: 흐름 × 이번 라인업 (흐름을 만든 선수가 빠지면 흐름 반영을 줄임)


def fit_ratings(ms, now, years=3.0, half_life=None):
    half_life = HALF_LIFE if half_life is None else half_life
    lo = now - dt.timedelta(days=365 * years)
    rows = [m for m in ms if m["done"] and m["comp"] in RATE_COMPS and m.get("hs") is not None
            and lo <= parse_utc(m["date"]) <= now]
    teams = sorted({m[s]["id"] for m in rows for s in "ha"})
    ix = {t: i for i, t in enumerate(teams)}
    comps = sorted({m["comp"] for m in rows})
    cx = {c: i for i, c in enumerate(comps)}
    n = len(rows)
    H = np.array([ix[m["h"]["id"]] for m in rows]); A = np.array([ix[m["a"]["id"]] for m in rows])
    C = np.array([cx[m["comp"]] for m in rows])
    gh = np.array([m["hs"] for m in rows], float); ga = np.array([m["as"] for m in rows], float)
    if XG_W > 0 or XGF_W > 0:   # 시험용: 실제 골 대신 기대 득점을 일부 섞는다 (기본 0 = 안 씀)
        xh = np.full(n, np.nan); xa = np.full(n, np.nan)
        for i, m in enumerate(rows):
            x = fm_xg(m) if XGF_W > 0 else shot_xg(m)
            if x:
                xh[i], xa[i] = x
        ok = ~np.isnan(xh)
        if ok.sum() > 50:
            sc = (gh[ok].sum() + ga[ok].sum()) / max(xh[ok].sum() + xa[ok].sum(), 1e-9)   # 전체 골 수에 맞춤
            W_ = XGF_W if XGF_W > 0 else XG_W
            gh[ok] = (1 - W_) * gh[ok] + W_ * sc * xh[ok]
            ga[ok] = (1 - W_) * ga[ok] + W_ * sc * xa[ok]
    age =np.array([(now - parse_utc(m["date"])).days for m in rows], float)
    w = 0.5 ** (age / half_life)
    neu = np.array([0.0 if m.get("neutral") else 1.0 for m in rows])
    # 팀의 주 리그(가장 최근 경기 기준) — 레이팅 사전값을 리그 평균으로
    league_of = {}
    for m in sorted(rows, key=lambda m: m["date"]):
        if m["comp"] not in EUROPE:
            league_of[m["h"]["id"]] = m["comp"]; league_of[m["a"]["id"]] = m["comp"]
    cnt = np.bincount(H, minlength=len(teams)) + np.bincount(A, minlength=len(teams))
    recent = now - dt.timedelta(days=200)
    rcnt = defaultdict(int)
    for m in rows:
        if parse_utc(m["date"]) >= recent:
            rcnt[m["h"]["id"]] += 1; rcnt[m["a"]["id"]] += 1
    att = np.zeros(len(teams)); de = np.zeros(len(teams)); hadv = np.full(len(comps), 0.25); mu = 0.25
    lam = 3.0   # 사전분포(리그 평균) 세기 ≈ 2~3경기 분량
    lg = np.array([league_of.get(t, "x") for t in teams])
    newbie = np.array([1.0 if cnt[i] < 12 else 0.0 for i in range(len(teams))])
    lr = 0.6
    for it in range(400):
        lh = np.exp(mu + hadv[C] * neu + att[H] - de[A]); la = np.exp(mu + att[A] - de[H])
        rh = w * (gh - lh); ra = w * (ga - la)
        # 리그 평균으로 당기는 사전값 (승격팀처럼 표본이 적으면 리그 평균보다 약하게)
        pa = np.zeros(len(teams)); pd = np.zeros(len(teams))
        for L in set(lg):
            sel = lg == L
            pa[sel] = att[sel].mean(); pd[sel] = de[sel].mean()
        pa -= 0.12 * newbie; pd -= 0.12 * newbie
        g_att = np.bincount(H, rh, len(teams)) + np.bincount(A, ra, len(teams)) - lam * (att - pa)
        g_de = -np.bincount(A, rh, len(teams)) - np.bincount(H, ra, len(teams)) - lam * (de - pd)
        hes_a = np.bincount(H, w * lh, len(teams)) + np.bincount(A, w * la, len(teams)) + lam
        hes_d = np.bincount(A, w * lh, len(teams)) + np.bincount(H, w * la, len(teams)) + lam
        att += lr * g_att / hes_a; de += lr * g_de / hes_d
        att -= att.mean(); de -= de.mean()
        g_mu = (rh.sum() + ra.sum()) / (w * (lh + la)).sum()
        mu += lr * g_mu
        g_h = np.bincount(C, rh * neu, len(comps)) / np.maximum(np.bincount(C, w * lh * neu, len(comps)), 1e-9)
        hadv += lr * 0.5 * g_h
    R = {"mu": float(mu), "hadv": {c: float(hadv[cx[c]]) for c in comps},
         "att": {t: float(att[ix[t]]) for t in teams}, "def": {t: float(de[ix[t]]) for t in teams},
         "n": {t: int(cnt[ix[t]]) for t in teams}, "league": league_of, "rc": dict(rcnt)}
    return R


def rate_info(R, h, a, comp, neutral=False):
    """12-20 화면용: 기본 전력 풀이 (공격·수비 점수, 같은 리그 순위, 홈 이점)"""
    if "_rank" not in R:
        byl = defaultdict(list)
        for t, L in R["league"].items():
            if t in R["att"] and R.get("rc", {}).get(t, 1) > 0:   # 최근 200일 안에 뛴 팀만 (강등 팀 빼고)
                byl[L].append(t)
        rk = {}
        for L, ts in byl.items():
            sa = sorted(ts, key=lambda t: -R["att"][t]); sd = sorted(ts, key=lambda t: -R["def"][t])
            for i, t in enumerate(sa):
                rk.setdefault(t, {})["ar"] = i + 1
            for i, t in enumerate(sd):
                rk[t]["dr"] = i + 1
            for t in ts:
                rk[t]["nl"] = len(ts)
        R["_rank"] = rk
    out = {}
    for s_, t in (("h", h), ("a", a)):
        x = R["_rank"].get(t, {})
        out[s_] = {"att": round(R["att"].get(t, -0.15), 3), "def": round(R["def"].get(t, -0.15), 3), "ar": x.get("ar"), "dr": x.get("dr"),
                   "nl": x.get("nl"), "lg": R["league"].get(t), "n": R["n"].get(t, 0)}
    hv = 0.0 if neutral else R["hadv"].get(comp, 0.22)
    nh = math.exp(R["mu"] + R["att"].get(h, -0.15) - R["def"].get(a, -0.15)); na = math.exp(R["mu"] + R["att"].get(a, -0.15) - R["def"].get(h, -0.15))
    out["neu"] = [round(nh, 2), round(na, 2)]
    out["hadv"] = round(math.exp(hv), 3)
    out["hl"] = HALF_LIFE
    return out


def exp_goals(R, h, a, comp, neutral=False):
    ah, dh = R["att"].get(h, -0.15), R["def"].get(h, -0.15)
    aa, da = R["att"].get(a, -0.15), R["def"].get(a, -0.15)
    hv = 0.0 if neutral else R["hadv"].get(comp, 0.22)
    return math.exp(R["mu"] + hv + ah - da), math.exp(R["mu"] + aa - dh)


# ───────────────────────── 확률 ─────────────────────────
def pois(l, k):
    return math.exp(-l) * l ** k / math.factorial(k)


def score_matrix(lh, la, rho=-0.06, draw_boost=0.0, N=11):
    M = np.array([[pois(lh, i) * pois(la, j) for j in range(N)] for i in range(N)])
    # Dixon-Coles 저득점 보정
    M[0, 0] *= 1 - lh * la * rho; M[0, 1] *= 1 + lh * rho; M[1, 0] *= 1 + la * rho; M[1, 1] *= 1 - rho
    if draw_boost:
        for i in range(N):
            M[i, i] *= 1 + draw_boost
    return M / M.sum()


def probs(M):
    N = M.shape[0]
    ph = float(np.tril(M, -1).sum()); pa = float(np.triu(M, 1).sum()); pd = float(np.trace(M))
    return ph, pd, pa


def p_over(M, line):
    N = M.shape[0]; tot = np.add.outer(np.arange(N), np.arange(N))
    win = float(M[tot > line].sum()); push = float(M[tot == line].sum()) if float(line).is_integer() else 0.0
    return win, push


def ah_result_prob(M, line):
    """홈 기준 핸디(line=홈에 더하는 값, 예 -0.5). 쿼터 라인은 반반으로 쪼갬. (승, 반승, 적특, 반패, 패) 기대값을
    '이길 확률' 하나로 환산: 승=1, 적특=0.5."""
    def single(l):
        N = M.shape[0]; d = np.subtract.outer(np.arange(N), np.arange(N)) + l
        return float(M[d > 1e-9].sum()), float(M[np.abs(d) <= 1e-9].sum())
    frac = abs(line * 4) % 2
    if frac == 1:  # 쿼터 라인
        a, b = line - 0.25, line + 0.25
        w1, p1 = single(a); w2, p2 = single(b)
        return (w1 + w2) / 2, (p1 + p2) / 2
    return single(line)


def am_to_p(x):
    if x in (None, 0):
        return None
    x = float(x)
    return 100 / (x + 100) if x > 0 else -x / (-x + 100)


# ───────────────────────── 팀 일정·흐름 ─────────────────────────
class Book:
    def __init__(self, ms):
        self.ms = ms
        self.by_team = defaultdict(list)
        self.by_pair = defaultdict(list)
        for m in ms:
            for s in "ha":
                self.by_team[m[s]["id"]].append(m)
            self.by_pair[frozenset((m["h"]["id"], m["a"]["id"]))].append(m)

    def before(self, tid, t, done=True):
        return [m for m in self.by_team[tid] if parse_utc(m["date"]) < t and (m["done"] or not done)
                and m.get("hs") is not None]

    def after(self, tid, t):
        return [m for m in self.by_team[tid] if parse_utc(m["date"]) > t + dt.timedelta(hours=2)]


def res_of(m, tid):
    me, op = ("h", "a") if m["h"]["id"] == tid else ("a", "h")
    gf, ga = m[me + "s"], m[op + "s"]
    if gf is None or ga is None:
        return None
    r = "W" if gf > ga else ("L" if gf < ga else "D")
    return {"r": r, "gf": gf, "ga": ga, "home": me == "h", "opp": m[op], "comp": m["comp"],
            "date": m["date"], "id": m["id"]}


def streaks(rs):
    """rs: 최근→과거 순. 현재 이어지는 연승/연패/무패/무승/득점/무실점."""
    out = {}
    def run(pred):
        n = 0
        for r in rs:
            if pred(r):
                n += 1
            else:
                break
        return n
    out["W"] = run(lambda r: r["r"] == "W"); out["L"] = run(lambda r: r["r"] == "L")
    out["D"] = run(lambda r: r["r"] == "D")
    out["unbeaten"] = run(lambda r: r["r"] != "L"); out["winless"] = run(lambda r: r["r"] != "W")
    out["scored"] = run(lambda r: r["gf"] > 0); out["blank"] = run(lambda r: r["gf"] == 0)
    out["cs"] = run(lambda r: r["ga"] == 0)
    return out


def wdl(rs):
    w = sum(r["r"] == "W" for r in rs); d = sum(r["r"] == "D" for r in rs); l = sum(r["r"] == "L" for r in rs)
    gf = sum(r["gf"] for r in rs); ga = sum(r["ga"] for r in rs)
    n = len(rs)
    return {"n": n, "w": w, "d": d, "l": l, "gf": gf, "ga": ga,
            "o25": sum(r["gf"] + r["ga"] > 2.5 for r in rs), "btts": sum(r["gf"] > 0 and r["ga"] > 0 for r in rs)}


# ───────────────────────── 선수·라인업 ─────────────────────────
def pos_group(p):
    p = (p or "").upper()
    if p in ("SUB", ""):   # 교체로 바뀐 선수는 ESPN이 'SUB'로 줌 → 포지션 정보 없음
        return None
    if p in ("G", "GK"):
        return "GK"
    if p in ("D", "CB", "LB", "RB", "LWB", "RWB", "SW") or p.startswith("CD") or p.endswith("B"):
        return "DEF"
    if p in ("F", "ST", "CF", "LW", "RW", "LF", "RF", "SS") or p.startswith("CF") or p.startswith("F"):
        return "FWD"
    return "MID"


def team_players(book, tid, t, n_recent=8):
    """이번 시즌 라인업 기록으로 선수별 선발 비중·출전시간·득점 기여, 최근 경기 명단."""
    ss = season_start(t)
    games = [m for m in book.before(tid, t) if m["comp"] in MAIN and parse_utc(m["date"]) >= ss]
    games = sorted(games, key=lambda m: m["date"], reverse=True)
    P = {}
    lineups = []   # 최근→과거: (경기, 선발 id 집합, 명단 id 집합)
    team_goals = 0
    for gi, m in enumerate(games):
        s = summ(m["id"])
        if not s or tid not in s.get("rost", {}):
            continue
        ro = s["rost"][tid]["p"]
        starters = {p[0] for p in ro if p[3]}
        squad = {p[0] for p in ro}
        lineups.append((m, starters, squad, s["rost"][tid].get("f")))
        rec = len(lineups) <= n_recent
        first_game = len(lineups) == 1
        for row in ro:
            pid, name, pos, st, mins = row[:5]
            jer = row[5] if len(row) > 5 else None
            fpl = row[6] if len(row) > 6 else None
            q = P.setdefault(pid, {"id": pid, "name": name, "pos": pos_group(pos) or "MID", "st": 0, "st_r": 0, "mins": 0,
                                    "apps": 0, "g": 0, "a": 0, "last": None, "j": None, "lfp": None})
            pg = pos_group(pos)
            if pg and pg != "MID" and q.get("_pset") is None:
                q["pos"] = pg; q["_pset"] = 1   # 가장 최근 경기의 포지션 우선
            elif pg == "MID" and q.get("_pset") is None:
                q["pos"] = "MID"; q["_pset"] = 1
            if q.get("j") is None and jer:
                q["j"] = jer
            if first_game and st and fpl:
                q["lfp"] = fpl   # 직전 경기 포메이션 안 자리 번호 (예상 라인업 배치용)
            q["st"] += st; q["mins"] += mins; q["apps"] += 1 if mins else 0
            if rec:
                q["st_r"] += st
            if q["last"] is None:
                q["last"] = m["date"]
        for e in s.get("ev", []):
            typ, minute, etid = e[0], e[1], e[2]
            if "goal" in typ and "own" not in typ and etid == tid:
                team_goals += 1
                if len(e) > 3 and e[3] in P:
                    P[e[3]]["g"] += 1
                if len(e) > 4 and e[4] in P:
                    P[e[4]]["a"] += 1
            elif "own" in typ and etid != tid:
                team_goals += 1
    nl = len(lineups); nr = min(nl, n_recent)
    for q in P.values():
        q["share"] = q["st"] / nl if nl else 0
        q["share_r"] = q["st_r"] / nr if nr else 0
        q["gshare"] = (q["g"] + 0.6 * q["a"]) / max(team_goals, 1)
    return P, lineups, team_goals


POSW_ATT = {"FWD": 1.0, "MID": 0.7, "DEF": 0.25, "GK": 0.0}
POSW_DEF = {"GK": 1.4, "DEF": 1.0, "MID": 0.5, "FWD": 0.1}


def imp_att(q):
    return 0.25 * q["gshare"] + 0.05 * q["share_r"] * POSW_ATT[q["pos"]]


def imp_def(q):
    return 0.05 * q["share_r"] * POSW_DEF[q["pos"]]


FM_STAT = []   # FotMob 자리 맞춘 결과 기록 (로그용)


_NM_FIX = str.maketrans({"ø": "o", "Ø": "O", "æ": "ae", "Æ": "Ae", "ß": "ss", "đ": "d", "Đ": "D", "ł": "l", "Ł": "L", "ı": "i", "þ": "th", "ð": "d"})


def name_match(a, b):
    import difflib, unicodedata, re
    def n(s):
        s = (s or "").translate(_NM_FIX)   # 12-19: ø·æ·ß 같은 글자는 NFKD로 안 풀려서 '헤게뵈(Heggebø)'를 못 찾던 것 고침
        s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
        return re.sub(r"[^a-z ]+", "", s).strip()
    a, b = n(a), n(b)
    if not a or not b:
        return False
    if a == b:
        return True
    la, lb = a.split()[-1], b.split()[-1]
    if la == lb and (a[0] == b[0] or len(a.split()) == 1 or len(b.split()) == 1):
        return True
    ta, tb = a.split(), b.split()   # 12-19: 'Ben Brereton' ↔ 'Ben Brereton Diaz' 처럼 짧은 쪽 이름(2단어+)이 긴 쪽에 다 들어 있으면 같은 선수
    sh, lo = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    if len(sh) >= 2 and sh[0] == lo[0] and all(w in lo for w in sh):
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() > 0.86


def _toks(s):
    import unicodedata, re
    s = (s or "").translate(_NM_FIX).replace("-", " ")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return [w for w in re.sub(r"[^a-z ]+", "", s).split() if w]


def find_player(P, name):
    """12-19: 이름 맞추기 강화 — ① 기존 비교 ② 단어 순서만 다름(Lee Kang-In ↔ Kang-In Lee) ③ 한쪽 이름이 다른 쪽에 다 들어 있음(Gabriel ↔ Gabriel Magalhães,
    Jayden Seke ↔ Jayden Onia-Seke) ④ 성(5자+)이 같고 첫 글자가 같음(Reeco Hackett ↔ Recco Hackett-Fairchild). ②~④는 그 팀에서 한 명만 맞을 때만."""
    for q in P.values():
        if name_match(q["name"], name):
            return q
    tn = _toks(name)
    if not tn:
        return None
    sn = set(tn)
    hits = []
    for q in P.values():
        tq = _toks(q["name"])
        if not tq:
            continue
        sq = set(tq)
        if sn == sq:
            return q
        sh, lo = (sn, sq) if len(sn) <= len(sq) else (sq, sn)
        if sh <= lo and (len(sh) >= 2 or len(next(iter(sh))) >= 4):
            hits.append((2, q)); continue
        com = [w for w in sn & sq if len(w) >= 4 and not (w == tn[0] and w == tq[0])]   # 이름(첫 단어)만 같은 건 안 침
        if com and len(max(com, key=len)) >= 5 and tn[0][0] == tq[0][0]:
            hits.append((1, q))
        elif len(tn) == 1 and len(tn[0]) >= 4 and any(w.startswith(tn[0]) for w in tq):   # ⑥ 줄인 이름(Chupe ↔ Chupete, Mada ↔ Madariaga)
            hits.append((0, q))
        elif com:   # ⑤ 성은 같은데 이름이 다르게 적힘(Kike ↔ Enrique Salas, Tasos ↔ Anastasios Douvikas) — 그 팀에 한 명뿐일 때만
            hits.append((0, q))
    if not hits:
        return None
    top = max(h[0] for h in hits)
    best = [q for k, q in hits if k == top]
    if len(best) == 1:
        return best[0]
    if top == 2 and len(tn) == 1:   # 'Gabriel'처럼 한 단어: 그 단어로 시작하는 선수 중 선발 비중이 뚜렷이 높은 한 명
        best = sorted((q for q in best if _toks(q["name"])[0] == tn[0]), key=lambda q: -(q.get("share_r") or 0))
        if best and (len(best) == 1 or (best[0].get("share_r") or 0) - (best[1].get("share_r") or 0) >= 0.3):
            return best[0]
    return None


WHY_KO = {"injury": "부상", "suspension": "징계", "suspended": "징계", "doubtful": "출전 불투명", "unavailable": "결장",
          "international": "대표팀 차출", "illness": "질병", "unknown": "결장", "red": "퇴장 징계"}


RED_OLD = os.environ.get("RED_OLD") == "1"   # 시험용: 1이면 예전(잘못된) 퇴장 판정


def absences_for(tid, P, lineups, absent_src, kick, play=None):
    """결장자 목록: 외부 소스(FotMob·FPL) + 최근 명단 제외 추정 + 직전 경기 퇴장.
    play: 출전한다고 가정할 선수 이름들(라인업 민감도 계산용) — 목록에서 뺀다."""
    out = []
    plays = lambda nm: bool(play) and any(name_match(nm, x) for x in play)
    src = (absent_src or {}).get(tid) or {}
    for x in src.get("list", []):
        q = find_player(P, x["name"]) or (find_player(P, x["short"]) if x.get("short") else None)
        why = WHY_KO.get((x.get("why") or "").lower(), x.get("why") or "결장")
        ch = x.get("chance")
        if ch is not None and ch >= 75:
            continue   # 출전 가능성 높음
        if plays(q["name"] if q else x["name"]):
            continue
        out.append({"id": q["id"] if q else None, "name": q["name"] if q else x["name"], "why": why,
                    "chance": ch, "back": x.get("back"), "news": x.get("news"), "src": x.get("src"),
                    "q": q})
    have = {o["id"] for o in out if o["id"]}
    ext_ok = bool(src.get("src")) and any(s_ == "FotMob" for s_ in src.get("src", []))
    if lineups:
        m0, st0, sq0, _ = lineups[0]
        days = (kick - parse_utc(m0["date"])).days
        if days <= 12 and not ext_ok:
            for q in P.values():
                if q["id"] in have:
                    continue
                if q["share_r"] >= 0.5 and q["id"] not in sq0 and q["last"] and q["last"] < m0["date"] and not plays(q["name"]):
                    out.append({"id": q["id"], "name": q["name"], "why": "직전 경기 명단 제외(부상·결장 추정)",
                                "src": "ESPN 명단", "q": q, "guess": True})
                    have.add(q["id"])
        s0 = summ(m0["id"])
        if s0:
            for e in s0.get("ev", []):
                # "red"만 보면 페널티 골(penalty---scored)의 "scored"도 걸려서 골 넣은 선수가 퇴장으로 잡혔음 (12-16 고침)
                if (("red" in e[0]) if RED_OLD else ("red-card" in e[0])) and e[2] == tid and len(e) > 3:
                    q = P.get(e[3])
                    if q and q["id"] not in have:
                        out.append({"id": q["id"], "name": q["name"], "why": "직전 경기 퇴장(징계 가능성)",
                                    "src": "ESPN", "q": q, "guess": True})
                        have.add(q["id"])
    return out


def regular_xi(P):
    qs = sorted(P.values(), key=lambda q: (q["share_r"], q["share"], q["mins"]), reverse=True)
    xi, gk = [], 0
    for q in qs:
        if q["pos"] == "GK":
            if gk:
                continue
            gk = 1
        xi.append(q)
        if len(xi) == 11:
            break
    return xi


def predicted_xi(P, absent_ids, ext_pred):
    if ext_pred:
        xi = [find_player(P, n) for n in ext_pred]
        xi = [q for q in xi if q]
        if len(xi) >= 9:
            return xi, "FotMob 예상"
    qs = sorted((q for q in P.values() if q["id"] not in absent_ids),
                key=lambda q: (q["share_r"], q["share"], q["mins"]), reverse=True)
    xi, gk = [], 0
    for q in qs:
        if q["pos"] == "GK":
            if gk:
                continue
            gk = 1
        xi.append(q)
        if len(xi) == 11:
            break
    return xi, "모델 예상(최근 선발 기준)"


_XS = None


def xsrc_for(mid, side):
    """12-19 다른 출처 예상 라인업 (cache/xsrc.json, xsrc.py가 만듦)"""
    global _XS
    if _XS is None:
        _XS = load(os.path.join(CACHE, "xsrc.json"), {}) or {}
    return ((_XS.get(str(mid)) or {}).get(side)) or {}


def consensus_xi(P, absent_ids, ep, others):
    """12-19 예상 라인업 교차 확인: FotMob + 다른 출처들의 예상 선발을 선수별로 몇 곳이 꼽았는지 세서 많이 꼽힌 11명.
    돌려줌: (xi, how, info) — info: 출처 목록, 출처마다 다른 선수(몇 곳 중 몇 곳), 덜 확실한 선수 id"""
    srcs = {}
    if ep:
        srcs["FotMob"] = ep
    for k, v in (others or {}).items():
        if v and len(v) >= 9:
            srcs[{"sportsgambler": "Sportsgambler", "sportsmole": "Sports Mole", "rotowire": "RotoWire"}.get(k, k)] = v
    if len(srcs) < 2:
        xi, how = predicted_xi(P, absent_ids, ep)
        return xi, how, {"srcs": list(srcs), "n": len(srcs), "diff": [], "part": set()}
    votes, byid = {}, {}
    for k, names in srcs.items():
        ids = set()
        for nm in names:
            q = find_player(P, nm)
            if q and q["id"] not in ids:
                ids.add(q["id"]); byid[q["id"]] = q
        for i in ids:
            votes[i] = votes.get(i, 0) + 1
    n = len(srcs)
    order = sorted(votes, key=lambda i: (-votes[i], i in absent_ids, -(byid[i].get("share_r") or 0)))
    xi, gk = [], 0
    for i in order:
        q = byid[i]
        if q["pos"] == "GK":
            if gk:
                continue
            gk = 1
        xi.append(q)
        if len(xi) == 11:
            break
    if len(xi) < 11:   # 이름을 다 못 맞추면 모델 예상으로 채움
        have = {q["id"] for q in xi}
        for q in predicted_xi(P, absent_ids | have, None)[0]:
            if q["id"] in have or (q["pos"] == "GK" and gk):
                continue
            xi.append(q); have.add(q["id"])
            if len(xi) == 11:
                break
    xs = {q["id"] for q in xi}
    diff = sorted(([byid[i]["name"], votes[i], i in xs] for i in votes if votes[i] < n), key=lambda x: (-x[1], x[0]))
    part = {i for i in votes if i not in xs}   # 어느 한 곳이라도 선발로 꼽았는데 빠진 선수 → 결장 계산 때 절반만
    return xi, f"예상 라인업 {n}곳 교차 ({' · '.join(srcs)})", {"srcs": list(srcs), "n": n, "diff": diff, "part": part}


# ───────────────────────── 경기 분석 ─────────────────────────
def fmt_rec(x):
    return f"{x['w']}승 {x['d']}무 {x['l']}패"


def kdate(s):
    d = parse_utc(s).astimezone(KST)
    return f"{d.year % 100:02d}.{d.month}.{d.day}"


GROUPS = ("라인업", "흐름", "일정", "홈·원정", "상성")
try:   # 시험용: 그림별 반영 세기 (예: {"흐름": 0.5}). 기본은 모두 1 = 지금 그대로
    GW = json.loads(os.environ.get("GW") or "{}")
except Exception:
    GW = {}


def _bump(mult, MG, g, side, x):
    x = max(float(x), 1e-6)
    mult[side] *= x ** GW.get(g, 1.0)
    MG[g][0 if side == "h" else 1] += math.log(x)


class Factor:
    """한 갈래의 신호. side: +면 홈 쪽 유리, -면 원정 쪽 유리 / tot: +면 득점 많아지는 쪽."""
    def __init__(self, grp, text, side=0.0, tot=0.0, draw=0.0, w=1.0):
        self.grp, self.text, self.side, self.tot, self.draw, self.w = grp, text, side, tot, draw, w

    def js(self):
        return {"g": self.grp, "t": self.text, "s": round(self.side, 3), "o": round(self.tot, 3), "d": round(self.draw, 3)}


LU_MODE = os.environ.get("LU_V2", "4")   # 12-20 사용자 허락: 핵심 선수만, 대신 뛰는 선수와 비교 (4 = 공격포인트 2개+ 공격 핵심 + 붙박이 수비수)
LU_V2 = LU_MODE in ("1", "2", "3", "4")   # 2: 핵심 선수만 공격 손실에 넣음 / 3: 지금 방식 그대로, 단 핵심(득점 비중 큰 선수·주전 골키퍼)만   # 12-20 시험: 결장 영향을 '90분당 공격 기여(표본 적으면 포지션 평균 쪽으로) − 대체 선수 기여'로 (0=지금)
C90_PRIOR = {"FWD": 0.30, "MID": 0.12, "DEF": 0.04, "GK": 0.0}


def c90(q, K=6.0):
    """90분당 (골 + 0.6×도움). 뛴 시간이 적으면 포지션 평균 쪽으로 당김."""
    n90 = (q.get("mins") or 0) / 90.0
    return (q.get("g", 0) + 0.6 * q.get("a", 0) + K * C90_PRIOR.get(q.get("pos"), 0.12)) / (n90 + K)


def lu_v2(missing, xi, reg, wq, gpg):
    """빠진 주전마다 같은 포지션으로 들어온 선수와 짝지어 기여 차이로 공격 손실, 수비는 대체 선수가 자주 뛰던 선수면 절반."""
    reg_ids = {q["id"] for q in reg}
    inc = sorted([q for q in xi if q["id"] not in reg_ids], key=c90, reverse=True)
    att = dfl = 0.0; rows = []
    for q in sorted(missing, key=c90, reverse=True):
        r = next((x for x in inc if x.get("pos") == q.get("pos")), None) or (inc[0] if inc else None)
        if r is not None:
            inc.remove(r)
        rc = c90(r) if r is not None else C90_PRIOR.get(q.get("pos"), 0.12) * 0.8
        d = (c90(q) - rc) * 0.9 / max(gpg, 0.6) * wq(q)
        att += d
        de = 0.05 * q.get("share_r", 0) * POSW_DEF[q["pos"]] * wq(q)
        if r is not None and (r.get("share", 0) >= 0.4 or r.get("share_r", 0) >= 0.4):
            de *= 0.5
        dfl += de
        rows.append((q, r, d, de))
    if LU_MODE == "4":   # 2 + 실제 공격포인트 2개+ 있어야 공격 핵심, 붙박이 수비수(최근 80%+ 선발)를 자주 안 뛰던 선수가 메우면 수비 핵심
        core = []
        for x in rows:
            q, r = x[0], x[1]
            if q.get("pos") == "GK" and x[3] >= 0.04:
                core.append(x)
            elif x[2] >= 0.06 and (q.get("g", 0) + q.get("a", 0)) >= 2:
                core.append(x)
            elif q.get("pos") == "DEF" and q.get("share_r", 0) >= 0.8 and (r is None or max(r.get("share", 0), r.get("share_r", 0)) < 0.4):
                core.append((q, r, 0.0, 0.05 * q.get("share_r", 0) * wq(q)))
        rows = [next((c for c in core if c[0] is x[0]), (x[0], x[1], 0.0, 0.0)) for x in rows]
        att = sum(x[2] for x in core); dfl = sum(x[3] for x in core)
    if LU_MODE == "2":   # 핵심 선수만 (기여 차이 6%+ 또는 주전 골키퍼)
        core = [x for x in rows if x[2] >= 0.06 or (x[0].get("pos") == "GK" and x[3] >= 0.04)]
        att = sum(x[2] for x in core); dfl = sum(x[3] for x in core)
    if LU_MODE == "3":   # 지금 계산식 그대로, 단 핵심만: 득점 비중 15%+ 이거나 주전 골키퍼
        core = [x for x in rows if x[0].get("gshare", 0) >= 0.15 or (x[0].get("pos") == "GK" and x[0].get("share_r", 0) >= 0.6)]
        att = sum(imp_att(x[0]) * wq(x[0]) for x in core); dfl = sum(imp_def(x[0]) * wq(x[0]) for x in core)
        rows = [(x[0], x[1], imp_att(x[0]) * wq(x[0]) if x in core else 0.0, x[3]) for x in rows]
    return max(att, 0.0), dfl, rows


REPL_K = float(os.environ.get("REPL_K", "0"))   # 12-19 시험: 빠진 주전 자리에 들어온 선수(같은 포지션)의 몫을 이만큼 빼 줌 (0=지금처럼 안 뺌)
GOAL_K = float(os.environ.get("GOAL_K", "1.03"))   # 12-16 사용자 허락: 기대 골 3% 올림 (시험 추천 기준 +0.6→+2.5%, 앞뒤 기간 다 나음)
GOAL_MKT = float(os.environ.get("GOAL_MKT", "0"))
SIDE_K = float(os.environ.get("SIDE_K", "1"))   # 12-19 시험: 그림 조정 중 승패 쪽만 줄이는 비율 (1 = 지금 그대로)
# 12-17 시험용 스위치 (기본 1 = 지금 그대로)
NEWC_K = float(os.environ.get("NEWC_K", "0.85"))  # 12-17 사용자 허락: 새 감독 부임 2~4번째 경기 팀 기대 득점 15% 깎음 (시험 추천 +2.5→+3.9%, 앞뒤 기간 다 나음). 1이면 안 씀
NO_O35 = os.environ.get("NO_O35", "0") == "1"
EUH_FAT = float(os.environ.get("EUH_FAT", "1"))   # 유럽대항전 홈 경기 직후 리그 홈 경기의 피로 깎기 배수 (0 = 안 깎음)
_COACH = None


def coach_streak(book, tid, kick):
    """이 팀 감독이 몇 경기째인지(이번 경기 포함)와 바로 전 감독이 달랐는지. 지난 경기 기록만 씀."""
    global _COACH
    if _COACH is None:
        try:
            _COACH = json.load(open(os.path.join(MODEL, "coach.json")))
        except Exception:
            _COACH = {}
    prev = sorted(book.before(tid, kick, done=True), key=lambda x: x["date"], reverse=True)[:12]
    keys = []
    for x in prev:
        c = _COACH.get(str(x["id"]))
        if not c:
            break
        k = (c[1] or c[0]) if x["h"]["id"] == tid else (c[3] or c[2])
        keys.append((k, parse_utc(x["date"])))
    if not keys:
        return None, False
    n = 1
    while n < len(keys) and keys[n][0] == keys[0][0]:
        n += 1
    changed = n < len(keys) and (kick - keys[n][1]).days < 75
    return n + 1, changed


def ou_fit_mu(line, po):
    """언오버 라인·오버 확률(덤 뺀 값)에 맞는 총 골 포아송 평균"""
    def over(mu, L):
        if abs(L * 2 - round(L * 2)) > 1e-9:
            return (over(mu, L - 0.25) + over(mu, L + 0.25)) / 2
        d = [math.exp(-mu) * mu ** k / math.factorial(k) for k in range(15)]
        if abs(L - round(L)) < 1e-9:
            n = int(round(L)); o = sum(d[n + 1:]); u = sum(d[:n]); return o / (o + u)
        return sum(d[int(L) + 1:])
    lo, hi = 0.3, 7.0
    for _ in range(50):
        mid = (lo + hi) / 2
        if over(mid, line) < po: lo = mid
        else: hi = mid
    return (lo + hi) / 2


def analyze(m, book, R, absent_src, now, play=None):
    kick = parse_utc(m["date"])
    H, A = m["h"], m["a"]
    hid, aid = H["id"], A["id"]
    comp = m["comp"]
    neutral = bool(m.get("neutral"))
    base_h, base_a = exp_goals(R, hid, aid, comp, neutral)
    try:
        _rate = rate_info(R, hid, aid, comp, neutral)
    except Exception:
        _rate = None
    lh, la = base_h, base_a
    F = []           # 요인 목록
    mult = {"h": 1.0, "a": 1.0}
    MG = {g: [0.0, 0.0] for g in GROUPS}   # 그림별로 기대 득점을 얼마나 바꿨는지 (로그, 시험용 기록)
    draw_boost = 0.0
    info = {}

    hn, an = tko(H), tko(A)

    # ── 레이팅 기본 정보
    info["base"] = {"h": round(base_h, 2), "a": round(base_a, 2)}
    lg = {t: R["league"].get(t) for t in (hid, aid)}

    # ── 5 라인업
    s_up = summ(m["id"]) or {}
    lineup = {}
    for side, tid, T in (("h", hid, H), ("a", aid, A)):
        P, lineups, tg = team_players(book, tid, kick)
        ext = (absent_src or {}).get(tid) or {}
        abs_list = absences_for(tid, P, lineups, absent_src, kick, play)
        absent_ids = {x["id"] for x in abs_list if x.get("id")}
        ro = (s_up.get("rost") or {}).get(tid)
        confirmed = bool(ro and sum(p[3] for p in ro["p"]) >= 11)
        reg = regular_xi(P)
        xinfo = {"srcs": [], "n": 0, "diff": [], "part": set()}
        # FotMob이 '확정 라인업'이라고 알려주면(ESPN보다 먼저 나올 수 있음) 그 11명으로 확정 처리.
        # 공식 라인업은 킥오프 75분 전보다 일찍 나오지 않으므로, 100분보다 멀면 믿지 않고, 이름이 10명 이상 맞을 때만 씀.
        fm_xi = None
        if not confirmed and str(ext.get("ptype") or "").lower() in ("standard", "lineup", "confirmed", "official") \
                and len(ext.get("pred") or []) >= 11 and (kick - now).total_seconds() <= 100 * 60:
            tmp = [q for q in (find_player(P, n) for n in ext["pred"]) if q]
            if len(tmp) >= 10:
                fm_xi, confirmed = tmp, True
        # 직접 입력한 확정 라인업 (model/manual_lineup.json: {"경기번호": {"h": [이름..], "a": [이름..]}}) — 구단 발표를 사람이 옮겨 적은 것
        man_xi = None
        if not confirmed and fm_xi is None:
            try:
                mn = (json.load(open(os.path.join(MODEL, "manual_lineup.json"))).get(str(m["id"])) or {}).get(side) or []
            except Exception:
                mn = []
            if len(mn) == 11:
                tmp = [q for q in (find_player(P, n) for n in mn) if q]
                if len(tmp) >= 10:
                    man_xi, confirmed = tmp, True
        if fm_xi is not None:
            xi, how = fm_xi, "확정 라인업 (FotMob)"
        elif man_xi is not None:
            xi, how = man_xi, "확정 라인업 (직접 입력)"
        elif confirmed:
            xi_ids = [p[0] for p in ro["p"] if p[3]]
            rowof = {p[0]: p for p in ro["p"]}
            xi = []
            for pid in xi_ids:
                r0 = rowof[pid]
                q = dict(P.get(pid) or {"id": pid, "name": r0[1], "pos": pos_group(r0[2]) or "MID",
                                        "share_r": 0, "share": 0, "gshare": 0, "g": 0, "a": 0, "mins": 0})
                q["fp_now"] = r0[6] if len(r0) > 6 else None
                if len(r0) > 5 and r0[5]:
                    q["j"] = r0[5]
                xi.append(q)
            how = "확정 라인업"
        else:
            ep = ext.get("pred")
            # 출전 가정 선수가 외부 예상 라인업에 없으면 모델 예상 라인업으로 계산
            if play and ep and not all(any(name_match(n, x) for n in ep) for x in play if find_player(P, x)):
                ep = None
            xi, how, xinfo = consensus_xi(P, absent_ids, ep, xsrc_for(m["id"], side))
        # FotMob 라인업이면 FotMob이 준 선수 좌표로 포메이션 자리를 맞춘다 (직전 경기 자리보다 정확)
        fmfp, fmform = {}, None
        plu = ext.get("plu") or {}
        if "FotMob" in how and not (ro and sum(p[3] for p in ro["p"]) >= 11) and len(plu.get("pl") or []) == 11:
            try:
                import fmslots
                lf = lineups[0][3] if lineups else None
                T0 = fmslots.forms().get("".join(c for c in str(lf or "") if c.isdigit())) if lf else None
                slot0 = {r_[0]: r_[2] for r_ in T0} if T0 else {}
                hint = {}
                for r_ in plu["pl"]:
                    qq = find_player(P, r_["n"])
                    if qq and qq.get("lfp") in slot0:
                        hint[r_["n"]] = slot0[qq["lfp"]]
                res_ = fmslots.assign(plu["pl"], plu.get("form"), hint)
                if res_:
                    FM_STAT.append(res_["votes"] + (res_["flip"], res_["key"], res_["cost"]))
                    fmform = plu.get("form")
                    for r_, fp_ in zip(plu["pl"], res_["fp"]):
                        qq = find_player(P, r_["n"])
                        if qq:
                            fmfp[qq["id"]] = (fp_, r_.get("j"))
            except Exception as e_:
                print("   FotMob 자리 맞추기 실패:", repr(e_)[:120])
        xi_set = {q["id"] for q in xi}
        missing = [q for q in reg if q["id"] not in xi_set]
        guessed = {x["id"] for x in abs_list if x.get("guess")}
        wq = lambda q: 0.5 if (not confirmed and (q["id"] in guessed or q["id"] in xinfo["part"])) else 1.0
        att_loss = sum(imp_att(q) * wq(q) for q in missing)
        def_loss = sum(imp_def(q) * wq(q) for q in missing)
        if REPL_K > 0 and missing:
            # 대체 선수 상쇄: 포지션마다 (빠진 주전 몫 − 들어온 선수 몫 × REPL_K), 0 아래로는 안 감
            reg_ids = {q["id"] for q in reg}
            inc = [q for q in xi if q["id"] not in reg_ids and q.get("pos") in POSW_ATT]
            att_loss = def_loss = 0.0
            for ps in POSW_ATT:
                mm = [q for q in missing if q.get("pos") == ps]; ii = [q for q in inc if q.get("pos") == ps]
                att_loss += max(0.0, sum(imp_att(q) * wq(q) for q in mm) - REPL_K * sum(imp_att(q) for q in ii))
                def_loss += max(0.0, sum(imp_def(q) * wq(q) for q in mm) - REPL_K * sum(imp_def(q) for q in ii))
        lrows = None
        if LU_V2:
            att_loss, def_loss, lrows = lu_v2(missing, xi, reg, wq, tg / max(len(lineups), 1))
        # 결장자 중 주전이 아닌데 득점 비중이 큰 선수(교체 자원 득점원)
        for x in ([] if LU_V2 else abs_list):
            q = x.get("q")
            if q and q["id"] not in {r["id"] for r in reg} and q["gshare"] >= 0.12:
                att_loss += 0.25 * q["gshare"] * 0.5
        att_loss = min(att_loss, 0.30); def_loss = min(def_loss, 0.25)
        _bump(mult, MG, "라인업", side, 1 - att_loss)
        _bump(mult, MG, "라인업", "a" if side == "h" else "h", 1 + def_loss)
        nm = hn if side == "h" else an
        sgn = 1 if side == "h" else -1
        key_missing = sorted(missing, key=lambda q: imp_att(q) + imp_def(q), reverse=True)
        if LU_V2 and missing:
            core = [r_ for r_ in lrows if r_[2] > 0 or r_[3] > 0] if LU_MODE == "4" else [r_ for r_ in lrows if r_[2] >= 0.06 or (r_[0].get("pos") == "GK" and r_[3] >= 0.04)]
            rest = [r_ for r_ in lrows if r_ not in core]
            why = "확정 라인업에서 빠짐" if confirmed else "결장/제외 예상"
            def one(r_):
                q, r, d, de = r_
                if q.get("pos") == "GK":
                    t = f"{q['name']}(주전 골키퍼)"
                elif d < 0.02 and de > 0:
                    t = f"{q['name']}(붙박이 수비수, 최근 선발 {round(q.get('share_r', 0) * 100)}%)"
                else:
                    t = f"{q['name']}(시즌 {q.get('g', 0)}골 {q.get('a', 0)}도움, 90분당 {c90(q):.2f})"
                return t + (f" ↔ 대신 {r['name']}({c90(r):.2f})" if r is not None else "")
            if core:
                txt = f"{nm} 핵심 {len(core)}명 {why}: " + ", ".join(one(r_) for r_ in core[:3])
                if rest:
                    txt += f" · 나머지 {len(rest)}명({', '.join(r_[0]['name'] for r_ in rest[:3])})은 대신 뛰는 선수와 큰 차이 없음"
            else:
                txt = f"{nm} 주전 {len(missing)}명 {why}({', '.join(r_[0]['name'] for r_ in lrows[:4])}) — 대신 뛰는 선수와 기여 차이가 작음"
            txt += f" → 공격 {att_loss*100:.0f}%↓, 수비 {def_loss*100:.0f}% 약화"
            if (att_loss + def_loss) >= 0.03 or core:
                F.append(Factor("라인업", txt, side=-sgn * (att_loss + def_loss), tot=-att_loss * 0.6 + def_loss * 0.6, w=1.2))
            else:
                F.append(Factor("라인업", txt, side=-sgn * (att_loss + def_loss), w=0.4))
        elif key_missing and (att_loss + def_loss) >= 0.03:
            names = ", ".join(f"{q['name']}" + (f"({q['g']}골)" if q.get("g") else "") for q in key_missing[:4])
            why = "확정 라인업에서 빠짐" if confirmed else "결장/제외 예상"
            F.append(Factor("라인업", f"{nm} 주전 {len(missing)}명 {why}: {names} → 공격 {att_loss*100:.0f}%↓, 수비 {def_loss*100:.0f}% 약화",
                            side=-sgn * (att_loss + def_loss), tot=-att_loss * 0.6 + def_loss * 0.6, w=1.2))
        elif reg:
            F.append(Factor("라인업", f"{nm} 주전 전력 대부분 가동 ({how})", side=sgn * 0.01, w=0.4))
        lineup[side] = {
            "how": how, "confirmed": confirmed, "fm": bool(fmfp),
            "formation": (fmform if fmfp and fmform else (ro.get("f") if (ro and ro.get("f") and sum(p[3] for p in ro["p"]) >= 11) else (lineups[0][3] if lineups else None))),
            "xi": [{"n": q["name"], "p": q["pos"], "g": q.get("g", 0), "a": q.get("a", 0), "st": round(q.get("share", 0), 2),
                    "j": (fmfp.get(q["id"]) or (None, None))[1] or q.get("j"),
                    "fp": (fmfp.get(q["id"]) or (None,))[0] or (q.get("fp_now") if confirmed and q.get("fp_now") else q.get("lfp"))} for q in xi],
            "fexact": bool((confirmed and all(q.get("fp_now") for q in xi)) or (fmfp and len(xi) == 11 and all(q["id"] in fmfp for q in xi))),
            "abs": [{"n": x["name"], "w": x["why"], "c": x.get("chance"), "b": x.get("back"), "news": x.get("news"),
                     "src": x.get("src"), "reg": bool(x.get("q") and x["q"]["id"] in {r["id"] for r in reg}),
                     "g": (x.get("q") or {}).get("g", 0)} for x in abs_list],
            "miss": [q["name"] for q in missing], "att_loss": round(att_loss, 3), "def_loss": round(def_loss, 3),
            "xs": {"srcs": xinfo["srcs"], "n": xinfo["n"], "diff": xinfo["diff"][:10]} if xinfo["n"] >= 2 else None,
            "scorers": [{"n": q["name"], "g": q["g"], "a": q["a"]} for q in sorted(P.values(), key=lambda q: (q["g"], q["a"]), reverse=True)[:4] if q["g"] or q["a"]],
            "_P": P, "_lineups": lineups, "_reg": reg,
        }
        # 라인업 불확실성: 출전 불투명 핵심 선수, 평소 선발 교체 폭, 예상 라인업끼리 차이
        reg_ids = {r["id"] for r in reg}
        doubt = []
        for x in abs_list:
            q = x.get("q")
            unsure = (x.get("chance") is not None and 0 < x["chance"] < 75) or x["why"] == "출전 불투명"
            if unsure and q and (q["id"] in reg_ids or q["gshare"] >= 0.1):
                doubt.append(q["name"])
        chg = [11 - len(lineups[i][1] & lineups[i + 1][1]) for i in range(min(len(lineups), 8) - 1)
               if len(lineups[i][1]) >= 11 and len(lineups[i + 1][1]) >= 11]
        pred_diff = None
        if how.startswith("FotMob") and not confirmed:
            mx, _ = predicted_xi(P, absent_ids, None)
            pred_diff = 11 - len({q["id"] for q in xi} & {q["id"] for q in mx})
        lineup[side]["lu"] = {"doubt": doubt, "rot_avg": round(sum(chg) / len(chg), 1) if chg else None,
                              "pred_diff": pred_diff, "confirmed": confirmed}

    # ── 2 흐름 (+ 라인업과 엮기)
    flow = {}
    for side, tid in (("h", hid), ("a", aid)):
        prev = sorted(book.before(tid, kick), key=lambda x: x["date"], reverse=True)
        rs = [r for r in (res_of(x, tid) for x in prev[:12]) if r]
        st = streaks(rs)
        l5, l10 = wdl(rs[:5]), wdl(rs[:10])
        # 레이팅 대비 최근 6경기 득실 차이 (흐름 보정)
        exp_f = exp_a = act_f = act_a = 0.0; k = 0; fgames = []
        for x in prev[:8]:
            if x["comp"] not in RATE_COMPS or x.get("hs") is None:
                continue
            eh, ea = exp_goals(R, x["h"]["id"], x["a"]["id"], x["comp"], bool(x.get("neutral")))
            if x["h"]["id"] == tid:
                exp_f += eh; exp_a += ea; act_f += x["hs"]; act_a += x["as"]
            else:
                exp_f += ea; exp_a += eh; act_f += x["as"]; act_a += x["hs"]
            k += 1
            fgames.append(x)
            if k == 6:
                break
        res_att = (act_f - exp_f) / max(k, 1); res_def = (act_a - exp_a) / max(k, 1)
        fl_note = None
        try:
            L_ = lineup[side]; P_ = L_.get("_P") or {}; xin = {x["n"] for x in L_.get("xi") or []}
            gone_g = tot_g = 0
            gone_nm = defaultdict(int)
            for x in fgames:
                sx = summ(x["id"]) or {}
                for e in sx.get("ev") or []:
                    t_ = str(e[0])
                    if str(e[2]) != str(tid) or "own" in t_ or not (("goal" in t_) or ("penalty---scored" in t_)):
                        continue
                    tot_g += 1
                    pid = e[3] if len(e) > 3 else None
                    if pid in P_ and P_[pid]["name"] not in xin:
                        gone_g += 1; gone_nm[P_[pid]["name"]] += 1
            if tot_g and gone_g and res_att > 0:
                keep = max(0.0, 1 - gone_g / tot_g)
                top = sorted(gone_nm.items(), key=lambda z: -z[1])[:2]
                fl_note = (keep, gone_g, tot_g, top)
                if FL_ADJ:
                    res_att *= keep
        except Exception:
            pass
        fa = max(-0.08, min(0.08, 0.12 * res_att)); fd = max(-0.08, min(0.08, 0.12 * res_def))
        _bump(mult, MG, "흐름", side, 1 + fa)
        _bump(mult, MG, "흐름", "a" if side == "h" else "h", 1 + fd)
        flow[side] = {"l5": l5, "l10": l10, "st": st, "seq": "".join(r["r"] for r in rs[:6]),
                      "res_att": round(res_att, 2), "res_def": round(res_def, 2),
                      "games": [{"r": r["r"], "s": f"{r['gf']}-{r['ga']}", "o": tko(r["opp"]), "h": r["home"],
                                 "c": ALL_COMP_KO.get(r["comp"], r["comp"]), "d": kdate(r["date"])} for r in rs[:6]],
                      "_rs": rs}
        nm = hn if side == "h" else an
        sgn = 1 if side == "h" else -1
        if st["W"] >= 3:
            F.append(Factor("흐름", f"{nm} {st['W']}연승 중", side=sgn * 0.03 * min(st["W"], 6) / 3))
        elif st["unbeaten"] >= 5:
            F.append(Factor("흐름", f"{nm} {st['unbeaten']}경기 무패", side=sgn * 0.03))
        if st["L"] >= 3:
            F.append(Factor("흐름", f"{nm} {st['L']}연패 중", side=-sgn * 0.03 * min(st["L"], 6) / 3))
        elif st["winless"] >= 5:
            F.append(Factor("흐름", f"{nm} {st['winless']}경기 무승", side=-sgn * 0.03))
        gpg = l5["gf"] / max(l5["n"], 1); apg = l5["ga"] / max(l5["n"], 1)
        if l5["n"] >= 4:
            if l5["o25"] >= 4:
                F.append(Factor("흐름", f"{nm} 최근 {l5['n']}경기 중 {l5['o25']}경기 2.5골 이상 (경기당 득 {gpg:.1f} / 실 {apg:.1f})", tot=0.04))
            elif l5["o25"] <= 1:
                F.append(Factor("흐름", f"{nm} 최근 {l5['n']}경기 중 2.5골 이상 {l5['o25']}경기뿐 (경기당 득 {gpg:.1f} / 실 {apg:.1f})", tot=-0.04))
            if st["blank"] >= 2:
                F.append(Factor("흐름", f"{nm} {st['blank']}경기 연속 무득점", side=-sgn * 0.02, tot=-0.03))
        if abs(res_att) >= 0.4 or abs(res_def) >= 0.4:
            t1 = f"득점 {'+' if res_att>=0 else ''}{res_att:.1f}" ; t2 = f"실점 {'+' if res_def>=0 else ''}{res_def:.1f}"
            F.append(Factor("흐름", f"{nm} 최근 6경기 전력 대비 경기당 {t1}, {t2}" + (
                f" · 그 {fl_note[2]}골 중 {fl_note[1]}골을 넣은 {', '.join(n_ for n_, _ in fl_note[3])} 이번엔 없음" + (" → 흐름 반영 줄임" if FL_ADJ else "") if fl_note else ""),
                            side=sgn * (fa - fd) * 0.5, tot=(fa + fd) * 0.5, w=0.8))
        # 엮기: 연패/연승 기간의 결장자 vs 이번 경기
        L = lineup[side]
        P, lineups, reg = L["_P"], L["_lineups"], L["_reg"]
        reg_ids = {q["id"] for q in reg}
        xi_now = {x["n"] for x in L["xi"]}
        run_len = st["L"] if st["L"] >= 2 else (st["winless"] if st["winless"] >= 3 else 0)
        if run_len and lineups:
            gone = defaultdict(int)
            run_ids = {r["id"] for r in rs[:run_len]}
            for (mm, starters, squad, _) in lineups:
                if mm["id"] in run_ids:
                    for q in reg:
                        if q["id"] not in starters:
                            gone[q["id"]] += 1
            back = [P[i]["name"] for i, c in gone.items() if c >= max(1, run_len - 1) and P[i]["name"] in xi_now]
            if back:
                lbl = f"{st['L']}연패" if st["L"] >= 2 else f"{st['winless']}경기 무승"
                F.append(Factor("흐름×라인업", f"{nm} {lbl} 동안 빠졌던 {', '.join(back[:3])} 복귀 예정 → 흐름이 끊길 조건", side=sgn * 0.04, w=1.3))
        run_w = st["W"] if st["W"] >= 2 else (st["unbeaten"] if st["unbeaten"] >= 4 else 0)
        if run_w and L["miss"]:
            key = [n for n in L["miss"] if any(q["name"] == n and (q["g"] >= 2 or q["share_r"] >= 0.75) for q in reg)]
            if key:
                lbl = f"{st['W']}연승" if st["W"] >= 2 else f"{st['unbeaten']}경기 무패"
                F.append(Factor("흐름×라인업", f"{nm} {lbl} 중인데 그 흐름의 주축 {', '.join(key[:3])} 이번엔 빠짐 → 흐름이 끊길 위험", side=-sgn * 0.04, w=1.3))

    # ── 3 일정 / 피로도 / 로테이션
    sched = {}
    for side, tid in (("h", hid), ("a", aid)):
        nm = hn if side == "h" else an
        sgn = 1 if side == "h" else -1
        prev = sorted(book.before(tid, kick, done=False), key=lambda x: x["date"], reverse=True)
        nxt = sorted(book.after(tid, kick), key=lambda x: x["date"])
        last = prev[0] if prev else None
        rest = (kick - parse_utc(last["date"])).total_seconds() / 86400 if last else 9
        n14 = sum(1 for x in prev if (kick - parse_utc(x["date"])).days < 14)
        nx = nxt[0] if nxt else None
        gap_next = (parse_utc(nx["date"]) - kick).total_seconds() / 86400 if nx else 9
        last_away = bool(last and last["a"]["id"] == tid)
        fat = 0.0
        if rest < 2.6:
            fat = 0.05
        elif rest < 3.6:
            fat = 0.03
        if last_away and rest < 3.6:
            fat += 0.015
        if n14 >= 4:
            fat += 0.015
        if EUH_FAT != 1 and side == "h" and last and last["comp"] in EUROPE and last["h"]["id"] == tid and rest < 3.6:
            fat *= EUH_FAT
        rot = 0.0
        big_next = nx and (nx["comp"] in ("uefa.champions", "uefa.europa") or (nx["comp"] in MAIN and gap_next < 3.6))
        if not lineup[side]["confirmed"] and gap_next < 3.6 and nx and nx["comp"] in ({"uefa.champions", "uefa.europa", "uefa.europa.conf"} | set(MAIN)):
            rot = 0.02
        if not lineup[side]["confirmed"] and comp not in EUROPE and nx and nx["comp"] in ("uefa.champions",) and gap_next < 4:
            rot = 0.03
        _bump(mult, MG, "일정", side, 1 - fat - rot)
        _bump(mult, MG, "일정", "a" if side == "h" else "h", 1 + fat * 0.7 + rot * 0.5)
        lm = None
        if last:
            r = res_of(last, tid)
            lm = {"d": kdate(last["date"]), "c": ALL_COMP_KO.get(last["comp"], last["comp"]), "o": tko(last["a"] if last["h"]["id"] == tid else last["h"]),
                  "h": last["h"]["id"] == tid, "r": (f"{r['r']} {r['gf']}-{r['ga']}" if r else last.get("detail"))}
        nm2 = None
        if nx:
            nm2 = {"d": kdate(nx["date"]), "c": ALL_COMP_KO.get(nx["comp"], nx["comp"]), "o": tko(nx["a"] if nx["h"]["id"] == tid else nx["h"]),
                   "h": nx["h"]["id"] == tid, "gap": round(gap_next, 1)}
        sched[side] = {"rest": round(rest, 1), "n14": n14, "last": lm, "next": nm2, "fat": round(fat, 3), "rot": round(rot, 3)}
        if fat >= 0.03:
            extra = " + 직전 원정" if last_away and rest < 3.6 else ""
            F.append(Factor("일정", f"{nm} {rest:.0f}일 만의 경기{extra} (최근 14일 {n14}경기) → 피로 누적", side=-sgn * fat, tot=-fat * 0.3))
        elif rest >= 6 and last:
            F.append(Factor("일정", f"{nm} {rest:.0f}일 휴식 후 경기", side=sgn * 0.01, w=0.5))
        if rot:
            F.append(Factor("일정", f"{nm} {gap_next:.0f}일 뒤 {nm2['c']} {'홈' if nm2['h'] else '원정'} {nm2['o']}전 → 로테이션 가능성", side=-sgn * rot))
        if last and last["comp"] in CUPS_SET and rest < 4.5:
            F.append(Factor("일정", f"{nm} 직전 {lm['c']} {'홈' if lm['h'] else '원정'} 경기 소화({lm['r']})"
                             + (" — 홈이라 이동 부담은 적음" if lm["h"] else " — 원정 이동까지"), side=-sgn * (0.005 if lm["h"] else 0.015), w=0.7))
    # 엮기: 피로 vs 홈/상성은 아래 상성 뒤에서
    if NEWC_K != 1:
        for side, tid in (("h", hid), ("a", aid)):
            kk, ch = coach_streak(book, tid, kick)
            if ch and kk and 2 <= kk <= 4:
                mult[side] *= NEWC_K
                mult["a" if side == "h" else "h"] *= 1 + (1 - NEWC_K) * 0.5
                nm = hn if side == "h" else an
                F.append(Factor("흐름", f"{nm} 새 감독 {kk}번째 경기 → 배당은 새 감독 효과를 크게 보지만 실제로는 덜 이김 (시험: 부임 직후 승 30% vs 배당 35%)", side=(-1 if side == "h" else 1) * 0.03, w=0.8))

    # ── 4 홈·원정
    ha = {}
    for side, tid in (("h", hid), ("a", aid)):
        nm = hn if side == "h" else an
        sgn = 1 if side == "h" else -1
        venue_home = side == "h"
        ss = season_start(kick)
        prev = [x for x in book.before(tid, kick) if x["comp"] in RATE_COMPS]
        this = [res_of(x, tid) for x in prev if parse_utc(x["date"]) >= ss and ((x["h"]["id"] == tid) == venue_home)]
        lastS = [res_of(x, tid) for x in prev if ss - dt.timedelta(days=365) <= parse_utc(x["date"]) < ss and ((x["h"]["id"] == tid) == venue_home)]
        this = [r for r in this if r]; lastS = [r for r in lastS if r]
        # 레이팅 대비 홈/원정 차이 (최근 2시즌)
        ef = ea = af = aa_ = 0.0; k = 0
        for x in prev:
            if parse_utc(x["date"]) < ss - dt.timedelta(days=365) or ((x["h"]["id"] == tid) != venue_home):
                continue
            eh, eaa = exp_goals(R, x["h"]["id"], x["a"]["id"], x["comp"], bool(x.get("neutral")))
            if venue_home:
                ef += eh; ea += eaa; af += x["hs"]; aa_ += x["as"]
            else:
                ef += eaa; ea += eh; af += x["as"]; aa_ += x["hs"]
            k += 1
        rf = (af - ef) / max(k, 1); rd = (aa_ - ea) / max(k, 1)
        sh_ = k / (k + 10)
        fa = max(-0.08, min(0.08, 0.15 * rf * sh_)); fd = max(-0.08, min(0.08, 0.15 * rd * sh_))
        _bump(mult, MG, "홈·원정", side, 1 + fa)
        _bump(mult, MG, "홈·원정", "a" if side == "h" else "h", 1 + fd)
        tr = wdl(this); lr = wdl(lastS)
        rs_v = sorted(this, key=lambda r: r["date"], reverse=True)
        stv = streaks(rs_v)
        ha[side] = {"this": tr, "last": lr, "st": stv, "rf": round(rf, 2), "rd": round(rd, 2)}
        where = "홈" if venue_home else "원정"
        if tr["n"] >= 3:
            ppg = (3 * tr["w"] + tr["d"]) / tr["n"]
            txt = f"{nm} 이번 시즌 {where} {fmt_rec(tr)} (득 {tr['gf']/tr['n']:.1f} / 실 {tr['ga']/tr['n']:.1f})"
            s_ = 0.0
            if ppg >= 2.2:
                s_ = 0.03
            elif ppg <= 0.8:
                s_ = -0.03
            o_ = 0.03 if (tr["gf"] + tr["ga"]) / tr["n"] >= 3.3 else (-0.03 if (tr["gf"] + tr["ga"]) / tr["n"] <= 2.0 else 0)
            if s_ or o_ or abs(fa) + abs(fd) >= 0.03:
                F.append(Factor("홈·원정", txt, side=sgn * (s_ + (fa - fd) * 0.5), tot=o_ + (fa + fd) * 0.3))
        if stv["W"] >= 3:
            F.append(Factor("홈·원정", f"{nm} {where} {stv['W']}연승", side=sgn * 0.02))
        elif stv["L"] >= 3:
            F.append(Factor("홈·원정", f"{nm} {where} {stv['L']}연패", side=-sgn * 0.02))
        elif stv["winless"] >= 4:
            F.append(Factor("홈·원정", f"{nm} {where} {stv['winless']}경기 무승", side=-sgn * 0.02))

    # ── 1 상성: 최근 10년 맞대결 + 장기 역사 + 스타일
    pair = sorted([x for x in book.by_pair[frozenset((hid, aid))] if x["done"] and x.get("hs") is not None
                   and parse_utc(x["date"]) < kick], key=lambda x: x["date"], reverse=True)
    ten = [x for x in pair if (kick - parse_utc(x["date"])).days <= 3653]
    h2h = {"n": len(ten), "all_n": len(pair)}
    rh = [res_of(x, hid) for x in ten]
    rec = wdl(rh)
    h2h.update({"rec": rec, "list": [{"d": kdate(x["date"]), "c": ALL_COMP_KO.get(x["comp"], x["comp"]),
                                       "hh": x["h"]["id"] == hid, "s": f"{x['hs']}-{x['as']}",
                                       "hn": tko(x["h"]), "an": tko(x["a"])} for x in ten[:12]]})
    venue = [res_of(x, hid) for x in ten if x["h"]["id"] == hid]
    h2h["venue"] = wdl([r for r in venue if r])
    if rec["n"]:
        # 레이팅 대비 맞대결 득실 차이 (현재 레이팅 기준)
        resd = rest_ = 0.0; wsum = 0.0
        for x in ten:
            eh, ea = exp_goals(R, x["h"]["id"], x["a"]["id"], x["comp"], bool(x.get("neutral")))
            gd = (x["hs"] - x["as"]) - (eh - ea)
            if x["h"]["id"] != hid:
                gd = -gd
            wt = 0.5 ** ((kick - parse_utc(x["date"])).days / 1100)
            resd += wt * gd; rest_ += wt * ((x["hs"] + x["as"]) - (eh + ea)); wsum += wt
        resd /= wsum; rest_ /= wsum
        sh_ = rec["n"] / (rec["n"] + 5)
        fs = max(-0.10, min(0.10, 0.10 * resd * sh_)); ft = max(-0.10, min(0.10, 0.08 * rest_ * sh_))
        _bump(mult, MG, "상성", "h", math.exp(fs / 2 + ft / 2)); _bump(mult, MG, "상성", "a", math.exp(-fs / 2 + ft / 2))
        ph0, pd0, pa0 = probs(score_matrix(base_h, base_a))
        dr = rec["d"] / rec["n"]
        if rec["n"] >= 4 and dr - pd0 > 0.08:
            draw_boost = min(0.15, (dr - pd0) * 1.0 * sh_)
        h2h["res_gd"] = round(resd, 2); h2h["res_tot"] = round(rest_, 2)
        n = rec["n"]
        txt = f"최근 10년 맞대결 {n}경기: {hn} 기준 {fmt_rec(rec)}, 경기당 {(rec['gf']+rec['ga'])/n:.1f}골, 2.5골 이상 {rec['o25']}회, 무승부 {rec['d']}회"
        F.append(Factor("상성", txt, side=fs, tot=ft, draw=draw_boost, w=1.0 + 0.1 * min(n, 6)))
        if h2h["venue"]["n"] >= 2:
            v = h2h["venue"]
            F.append(Factor("상성", f"{hn} 홈에서 맞대결 {fmt_rec(v)} (득 {v['gf']} 실 {v['ga']})",
                            side=0.02 * ((v["w"] - v["l"]) / v["n"]), w=0.8))
    # 장기 역사 (2010~): 지금 이어지는 기록
    hist = []
    if pair:
        rr = [res_of(x, hid) for x in pair]
        s_all = streaks(rr)
        if s_all["unbeaten"] >= 4:
            hist.append((f"{hn}, {an} 상대로 {s_all['unbeaten']}경기 무패 중 (마지막 패배 {last_date(rr, 'L')})", 0.03))
        if s_all["winless"] >= 4:
            hist.append((f"{hn}, {an} 상대로 {s_all['winless']}경기 무승 중 (마지막 승리 {last_date(rr, 'W')})", -0.03))
        if s_all["W"] >= 3:
            hist.append((f"{hn}, {an} 상대로 {s_all['W']}연승 중", 0.03))
        if s_all["L"] >= 3:
            hist.append((f"{an}, {hn} 상대로 {s_all['L']}연승 중", -0.03))
        at_home = [res_of(x, hid) for x in pair if x["h"]["id"] == hid]
        sv = streaks(at_home)
        if sv["unbeaten"] >= 4:
            hist.append((f"{an}, {hn} 원정에서 {sv['unbeaten']}경기 무승 (마지막 원정 승리 {last_date(at_home, 'L')})", 0.03))
        if sv["winless"] >= 4:
            hist.append((f"{hn}, 홈에서 {an} 상대로 {sv['winless']}경기 무승 (마지막 홈 승리 {last_date(at_home, 'W')})", -0.03))
        o = sum(1 for r in rr[:8] if r["gf"] + r["ga"] > 2.5)
        if len(rr) >= 6 and o >= 6:
            hist.append((f"최근 맞대결 {min(len(rr),8)}경기 중 {o}경기가 2.5골 이상", 0.0, 0.04))
        if len(rr) >= 6 and o <= 1:
            hist.append((f"최근 맞대결 {min(len(rr),8)}경기 중 2.5골 이상은 {o}경기뿐", 0.0, -0.04))
        dd = sum(1 for r in rr[:8] if r["r"] == "D")
        if len(rr) >= 6 and dd >= 4:
            hist.append((f"최근 맞대결 {min(len(rr),8)}경기 중 무승부 {dd}번", 0.0, 0.0, 0.05))
        first = pair[-1]
        h2h["since"] = kdate(first["date"])
    for hx in hist:
        F.append(Factor("상성(역사)", hx[0], side=hx[1], tot=hx[2] if len(hx) > 2 else 0, draw=hx[3] if len(hx) > 3 else 0, w=0.9))
    h2h["hist"] = [hx[0] for hx in hist]
    # 스타일 상성
    style = style_matchup(book, hid, aid, kick, hn, an)
    for f in style.pop("_F", []):
        F.append(f)
    h2h["style"] = style

    # 엮기: 피로 vs 홈 + 상성
    sF = lambda g: sum(f.side for f in F if f.grp.startswith(g))
    if sched["h"]["fat"] >= 0.03 and (sF("상성") > 0.02 or ha["h"]["this"]["w"] >= ha["h"]["this"]["l"] + 2):
        F.append(Factor("일정×홈·상성", f"{hn} 피로는 있지만 홈이고 상성·홈 성적이 받쳐줘서 상당 부분 상쇄", side=0.02, w=1.2))
    if sched["a"]["fat"] >= 0.03 and not neutral:
        F.append(Factor("일정×원정", f"{an} 짧은 휴식에 원정까지 겹쳐 힘든 경기", side=0.015, w=1.1))
    if sched["h"]["fat"] >= 0.03 and sched["h"]["last"] and not sched["h"]["last"]["h"]:
        F.append(Factor("일정×원정", f"{hn} 원정 다녀온 지 {sched['h']['rest']:.0f}일 만에 홈 경기 — 홈이라 그나마 낫지만 회복 시간 부족", side=-0.01, w=0.9))
    # 징크스가 깨질 조건
    if any("무승" in t and an in t.split(",")[0] for t in h2h.get("hist", [])) and (lineup["h"]["att_loss"] + lineup["h"]["def_loss"] >= 0.10 or sched["h"]["rot"]):
        F.append(Factor("상성×라인업", f"{an} 원정 징크스가 있지만 이번엔 {hn} 전력 누수·로테이션 변수 → 징크스가 깨질 조건", side=-0.02, w=1.2))

    # ── 최종 확률
    # 12-19 복기 시험: 그림 조정을 '누가 더 강한지(승패 쪽)'와 '골이 많을지(골 쪽)'로 나눠, 승패 쪽만 이 비율로 줄임 (1 = 지금 그대로)
    if SIDE_K != 1.0 and mult["h"] > 0 and mult["a"] > 0:
        _sd = (math.log(mult["h"]) - math.log(mult["a"])) / 2; _td = (math.log(mult["h"]) + math.log(mult["a"])) / 2
        mult = {"h": math.exp(SIDE_K * _sd + _td), "a": math.exp(-SIDE_K * _sd + _td)}
    lh = base_h * mult["h"]; la = base_a * mult["a"]
    # 시험용(기본은 안 바뀜): 모델이 골을 적게 보는 문제(12-16 시험 평균 2.74 vs 실제 3.04)
    #  GOAL_K: 두 팀 기대 득점에 같은 배수,  GOAL_MKT: 언오버 배당에 맞춘 기대 골 쪽으로 이 비율만큼 옮김
    if GOAL_K != 1.0:
        lh *= GOAL_K; la *= GOAL_K
    if GOAL_MKT > 0:
        try:
            o_ = s_up.get("odds") or {}
            a_, b_ = am_to_p(o_.get("over")), am_to_p(o_.get("under"))
            if a_ and b_ and o_.get("ou") is not None:
                mk_ = ou_fit_mu(float(o_["ou"]), a_ / (a_ + b_)); k_ = ((1 - GOAL_MKT) * (lh + la) + GOAL_MKT * mk_) / (lh + la)
                lh *= k_; la *= k_
        except Exception as e:
            print("GOAL_MKT 실패", e)
    M = score_matrix(lh, la, draw_boost=draw_boost)
    ph, pd, pa = probs(M)
    tops = np.dstack(np.unravel_index(np.argsort(-M.ravel())[:4], M.shape))[0]
    out = {
        "lam": {"h": round(lh, 2), "a": round(la, 2)}, "p": {"h": round(ph, 3), "d": round(pd, 3), "a": round(pa, 3)},
        "scores": [[int(i), int(j), round(float(M[i, j]), 3)] for i, j in tops],
        "lineup": {s: {k: v for k, v in lineup[s].items() if not k.startswith("_") and k != "lu"} for s in "ha"},
        "flow": {s: {k: v for k, v in flow[s].items() if not k.startswith("_")} for s in "ha"},
        "sched": sched, "ha": ha, "h2h": h2h,
        "factors": [f.js() for f in F],
        "mult": {k: round(v, 3) for k, v in mult.items()}, "base": info["base"],
        "mg": {g: [round(v[0], 4), round(v[1], 4)] for g, v in MG.items()}, "bl": [round(base_h, 3), round(base_a, 3)], "db": round(draw_boost, 3),
        "lu": {s_: lineup[s_]["lu"] for s_ in "ha"},
    }
    out["sty"] = style_block(book, m, kick)
    out["rate"] = _rate
    out["markets"] = markets(M, lh, la, s_up.get("odds"))
    try:
        out["fair"] = fair_table(M, out["markets"])
    except Exception as e:
        print("적정 배당 실패", e)
    out["pick"] = choose_pick(out["markets"], F, hn, an)
    if out["pick"]["mkt"] == "언오버":
        try:
            nu = ou_new(book, hid, aid, kick, lh, la, out["markets"])
        except Exception as e:
            print("언오버 새 계산 실패", m["id"], e); nu = None
        if nu:
            out["markets"]["ou"].update({k: nu[k] for k in ("p_over", "p_under", "exp")})
            out["markets"]["ou"]["new"] = nu
            out["pick"] = choose_pick(out["markets"], F, hn, an, only_mkt="언오버")
    out["story"] = story(out["pick"], F, hn, an)
    if os.environ.get("BT_GDIR"):   # 시험용: 픽 후보마다 같은 방향 그림 (기록 시험 notetest)
        out["gdir"] = {f"{c['mkt']}:{c['sel']}": story(c, F, hn, an)["groups"] for c in out["pick"].get("alts") or []}
    return out


CUPS_SET = set(ALL_COMP_KO) - set(MAIN)


def last_date(rr, want):
    for r in rr:
        if r and r["r"] == want:
            return kdate(r["date"])
    return "2010년 이후 없음"


def style_of(book, tid, kick):
    ss = season_start(kick)
    pos = []; sh = []; sa = []
    for x in book.before(tid, kick):
        if x["comp"] not in MAIN or parse_utc(x["date"]) < ss:
            continue
        s = summ(x["id"])
        if not s or tid not in s.get("stats", {}):
            continue
        st = s["stats"][tid]
        op = [k for k in s["stats"] if k != tid]
        if "possessionPct" in st:
            pos.append(st["possessionPct"])
        if "totalShots" in st:
            sh.append(st["totalShots"])
        if op and "totalShots" in s["stats"][op[0]]:
            sa.append(s["stats"][op[0]]["totalShots"])
    if len(pos) < 3:
        return None
    p = sum(pos) / len(pos)
    kind = "점유형" if p >= 55 else ("역습형" if p <= 45 else "균형형")
    return {"pos": round(p, 1), "sh": round(sum(sh) / max(len(sh), 1), 1), "sa": round(sum(sa) / max(len(sa), 1), 1), "kind": kind, "n": len(pos)}


_style_cache = {}


def style_cached(book, tid, kick):
    k = (tid, kick.date())
    if k not in _style_cache:
        _style_cache[k] = style_of(book, tid, kick)
    return _style_cache[k]


def style_matchup(book, hid, aid, kick, hn, an):
    sh, sa = style_cached(book, hid, kick), style_cached(book, aid, kick)
    out = {"h": sh, "a": sa, "_F": []}
    if not sh or not sa:
        return out
    ss = season_start(kick)
    for me, nm, opp_kind, sgn in ((hid, hn, sa["kind"], 1), (aid, an, sh["kind"], -1)):
        rs = []
        for x in book.before(me, kick):
            if x["comp"] not in MAIN or parse_utc(x["date"]) < ss:
                continue
            oid = x["a"]["id"] if x["h"]["id"] == me else x["h"]["id"]
            so = style_cached(book, oid, kick)
            if so and so["kind"] == opp_kind:
                r = res_of(x, me)
                if r:
                    rs.append(r)
        if len(rs) >= 3:
            w = wdl(rs)
            ppg = (3 * w["w"] + w["d"]) / w["n"]
            key = "vs_h" if sgn == -1 else "vs_a"
            out[key] = {"kind": opp_kind, **w}
            if ppg >= 2.0 or ppg <= 0.9:
                out["_F"].append(Factor("상성(스타일)", f"{nm}, 이번 시즌 {opp_kind} 팀 상대로 {fmt_rec(w)} (득 {w['gf']/w['n']:.1f} / 실 {w['ga']/w['n']:.1f})",
                                        side=sgn * (0.025 if ppg >= 2.0 else -0.025), w=0.9))
    # 최근 맞대결 스탯(점유율·슈팅)으로 '왜' 그런지
    recent = []
    for x in sorted(book.by_pair[frozenset((hid, aid))], key=lambda x: x["date"], reverse=True):
        if not x["done"]:
            continue
        s = summ(x["id"])
        if s and hid in s.get("stats", {}) and aid in s.get("stats", {}):
            recent.append((x, s))
        if len(recent) == 4:
            break
    if len(recent) >= 2:
        ph_ = sum(s["stats"][hid].get("possessionPct", 50) for _, s in recent) / len(recent)
        shh = sum(s["stats"][hid].get("totalShots", 0) for _, s in recent) / len(recent)
        sha = sum(s["stats"][aid].get("totalShots", 0) for _, s in recent) / len(recent)
        out["recent"] = {"n": len(recent), "pos_h": round(ph_, 1), "sh_h": round(shh, 1), "sh_a": round(sha, 1)}
        dom = hn if shh > sha + 3 else (an if sha > shh + 3 else None)
        if dom:
            out["_F"].append(Factor("상성(스타일)", f"최근 맞대결 {len(recent)}경기 평균 점유율 {hn} {ph_:.0f}%, 슈팅 {shh:.0f} 대 {sha:.0f} — {dom} 쪽이 경기를 주도",
                                    side=0.02 if dom == hn else -0.02, w=0.8))
    return out


# ───────────── 12-20 경기 스타일 (사용자 요청: 지공/역습·롱볼, 슈팅량, 경기 속도, 세트피스, 첫 슈팅 시각) ─────────────
# 언오버 판단엔 아직 안 씀(시험 뒤 결정). 화면 '분석 흐름' 카드에 참고로 보여 줌.
_SHOT = None


def shot_hist():
    global _SHOT
    if _SHOT is None:
        try:
            _SHOT = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "model", "shot_hist.json")))
        except Exception:
            _SHOT = {}
    return _SHOT


def _team_rows(book, tid, kick, n=15):
    ss = season_start(kick)
    out = []
    for x in book.before(tid, kick):
        if x["comp"] not in MAIN or parse_utc(x["date"]) < ss:
            continue
        s = summ(x["id"])
        if not s or tid not in (s.get("stats") or {}):
            continue
        op = [k for k in s["stats"] if k != tid]
        if not op:
            continue
        me, ot = s["stats"][tid], s["stats"][op[0]]
        home = x["h"]["id"] == tid
        gf, ga = (x["hs"], x["as"]) if home else (x["as"], x["hs"])
        sp_f = sp_a = 0
        for e in s.get("ev") or []:
            typ = str(e[0])
            if "goal" in typ or "penalty---scored" in typ:
                if "own" in typ:
                    continue
                spish = ("header" in typ) or ("free-kick" in typ) or ("penalty" in typ)
                if spish:
                    if e[2] == tid:
                        sp_f += 1
                    else:
                        sp_a += 1
        sh = shot_hist().get(x["id"])
        out.append({"me": me, "ot": ot, "gf": gf, "ga": ga, "spf": sp_f, "spa": sp_a,
                    "shm": (sh or {}).get("h" if home else "a"), "sho": (sh or {}).get("a" if home else "h"), "d": x["date"]})
    out.sort(key=lambda r: r["d"], reverse=True)
    return out[:n]


def _prof(rows):
    if len(rows) < 4:
        return None
    av = lambda f: sum(f(r) for r in rows) / len(rows)
    g = lambda d, k: float(d.get(k) or 0)
    pas = av(lambda r: g(r["me"], "totalPasses"))
    lb = av(lambda r: g(r["me"], "totalLongBalls"))
    p = {"n": len(rows), "pos": round(av(lambda r: g(r["me"], "possessionPct")), 1), "pas": round(pas), "pp": round(av(lambda r: g(r["me"], "passPct")) * (100 if av(lambda r: g(r["me"], "passPct")) <= 1 else 1), 1),
         "lb": round(lb / pas, 3) if pas else None, "cr": round(av(lambda r: g(r["me"], "totalCrosses")), 1),
         "sh": round(av(lambda r: g(r["me"], "totalShots")), 1), "sot": round(av(lambda r: g(r["me"], "shotsOnTarget")), 1),
         "sa": round(av(lambda r: g(r["ot"], "totalShots")), 1), "cor": round(av(lambda r: g(r["me"], "wonCorners")), 1),
         "cora": round(av(lambda r: g(r["ot"], "wonCorners")), 1), "gf": round(av(lambda r: r["gf"]), 2), "ga": round(av(lambda r: r["ga"]), 2)}
    tf, ta = sum(r["gf"] for r in rows), sum(r["ga"] for r in rows)
    p["spf"] = round(sum(r["spf"] for r in rows) / tf, 2) if tf else None
    p["spa"] = round(sum(r["spa"] for r in rows) / ta, 2) if ta else None
    p["pace"] = round(p["sh"] + p["sa"], 1)
    sm = [r for r in rows if r["shm"] and r["sho"]]
    if len(sm) >= 4:
        fs = [r["shm"][0] for r in sm if r["shm"][0] >= 0]
        p["fst"] = round(sum(fs) / len(fs), 1) if fs else None             # 첫 슈팅 평균 분
        p["s25"] = round(sum(r["shm"][3] for r in sm) / len(sm), 1)         # 0~25분 슈팅
        p["no25"] = sum(1 for r in sm if r["shm"][3] == 0)                  # 첫 25분 슈팅 없던 경기 수
        tot = sum(r["shm"][1] for r in sm) or 1
        p["fb"] = round(sum(r["shm"][4] for r in sm) / tot, 3)              # 역습 슈팅 비중
        p["sps"] = round(sum(r["shm"][5] for r in sm) / tot, 3)             # 세트피스 슈팅 비중
        ga_ = sum(r["sho"][9] for r in sm) or 0
        p["spga"] = round(sum(r["sho"][7] for r in sm) / ga_, 2) if ga_ else None   # 실점 중 세트피스
        p["fbga"] = round(sum(r["sho"][6] for r in sm) / ga_, 2) if ga_ else None   # 실점 중 역습
        p["nsm"] = len(sm)
    return p


_LG_STY = {}


def league_style(book, comp, kick):
    k = (comp, season_start(kick).isoformat())
    if k in _LG_STY:
        return _LG_STY[k]
    ss = season_start(kick)
    S = {"pos": [], "lb": [], "cr": [], "sh": [], "pace": [], "sp": [], "fst": [], "s25": [], "fb": []}
    gl = sp = 0
    for x in book.ms:
        if x["comp"] != comp or not x.get("done") or parse_utc(x["date"]) < ss or parse_utc(x["date"]) >= kick:
            continue
        s = summ(x["id"])
        if not s or len(s.get("stats") or {}) < 2:
            continue
        sts = list(s["stats"].values())
        for st in sts:
            if st.get("totalPasses"):
                S["lb"].append(float(st.get("totalLongBalls") or 0) / float(st["totalPasses"]))
            S["cr"].append(float(st.get("totalCrosses") or 0)); S["sh"].append(float(st.get("totalShots") or 0))
        S["pace"].append(sum(float(st.get("totalShots") or 0) for st in sts))
        for e in s.get("ev") or []:
            typ = str(e[0])
            if ("goal" in typ or "penalty---scored" in typ) and "own" not in typ:
                gl += 1
                sp += 1 if (("header" in typ) or ("free-kick" in typ) or ("penalty" in typ)) else 0
        sh = shot_hist().get(x["id"])
        if sh:
            for t in ("h", "a"):
                v = sh[t]
                if v[0] >= 0:
                    S["fst"].append(v[0])
                S["s25"].append(v[3])
                if v[1]:
                    S["fb"].append(v[4] / v[1])
    av = lambda L: round(sum(L) / len(L), 3) if L else None
    r = {k: av(v) for k, v in S.items() if k != "sp"}
    r["sp"] = round(sp / gl, 3) if gl else None
    r["n"] = len(S["pace"])
    _LG_STY[k] = r
    return r


def style_labels(p, L):
    """리그 평균과 비교한 말 (화면용)"""
    if not p or not L:
        return []
    t = []
    if p["pos"] >= 56 and (p["lb"] or 1) <= (L.get("lb") or 0) * 0.9:
        t.append("점유하며 짧게 풀어 가는 지공")
    elif p["pos"] <= 45 and (p["lb"] or 0) >= (L.get("lb") or 9) * 1.15:
        t.append("점유는 내주고 롱볼·직선 공격")
    elif p["pos"] <= 45:
        t.append("점유는 내주고 빠른 역습")
    else:
        t.append("점유 균형형")
    if L.get("cr") and p["cr"] >= L["cr"] * 1.25:
        t.append("크로스 많음")
    if L.get("sh"):
        if p["sh"] >= L["sh"] * 1.2:
            t.append("슈팅 많이 시도")
        elif p["sh"] <= L["sh"] * 0.8:
            t.append("슈팅 적음")
    if L.get("pace"):
        if p["pace"] >= L["pace"] * 1.1:
            t.append("빠르고 열린 경기(양 팀 슈팅 많음)")
        elif p["pace"] <= L["pace"] * 0.9:
            t.append("느리고 닫힌 경기(양 팀 슈팅 적음)")
    if L.get("sp") and p.get("spf") is not None and p["gf"] >= 0.8 and p["spf"] >= L["sp"] * 1.4:
        t.append("헤딩·프리킥·PK 골 비중 큼")
    if L.get("sp") and p.get("spa") is not None and p["ga"] >= 0.8 and p["spa"] >= L["sp"] * 1.4:
        t.append("헤딩·프리킥·PK 실점 많음")
    if p.get("fst") is not None and L.get("fst"):
        if p["fst"] >= L["fst"] + 4:
            t.append(f"첫 슈팅 늦음(평균 {p['fst']:.0f}분)")
        elif p["fst"] <= L["fst"] - 3:
            t.append(f"초반부터 슈팅(첫 슈팅 평균 {p['fst']:.0f}분)")
    if p.get("fb") is not None and L.get("fb") and p["fb"] >= L["fb"] * 1.5:
        t.append("역습 슈팅 비중 큼")
    return t


def style_block(book, m, kick):
    try:
        L = league_style(book, m["comp"], kick) if m["comp"] in MAIN else None
        out = {"lg": L}
        for s in "ha":
            p = _prof(_team_rows(book, m[s]["id"], kick))
            if p and L:
                p["t"] = style_labels(p, L)
            out[s] = p
        return out if (out.get("h") or out.get("a")) else None
    except Exception as e:
        print("   스타일 실패", repr(e)[:120])
        return None


# ───────────── 적정 배당 (2026-12-18) ─────────────
def market_matrix(mk):
    """배당(승무패 홈·원정 확률 + 언오버 확률)에 가장 잘 맞는 점수 확률표. 배당이 없으면 None."""
    x, o = mk["x12"].get("imp"), mk["ou"].get("imp")
    if not x:
        return None
    best = None
    for T in np.arange(1.4, 4.6, 0.1):
        for sh in np.arange(0.2, 0.81, 0.02):
            M = score_matrix(T * sh, T * (1 - sh))
            ph, pd, pa = probs(M)
            err = (ph - x[0]) ** 2 + (pa - x[2]) ** 2
            if o:
                w, push = p_over(M, mk["ou"]["line"])
                err += (w / (1 - push) - o[0]) ** 2 if push < 1 else 0
            if best is None or err < best[0]:
                best = (err, M)
    return best[1]


def _parts(M, line, kind):
    """한 줄의 (이김, 반 이김, 적특, 반 짐, 짐) → (이김 몫, 짐 몫). kind: ah(홈 기준 핸디) / ou(오버 기준)"""
    N = M.shape[0]
    D = np.subtract.outer(np.arange(N), np.arange(N)) if kind == "ah" else np.add.outer(np.arange(N), np.arange(N))
    def one(l):
        d = D + l if kind == "ah" else D - l
        return float(M[d > 1e-9].sum()), float(M[d < -1e-9].sum())
    if abs(line * 4) % 2 == 1:
        a, b = one(line - 0.25), one(line + 0.25)
        return (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    return one(line)


def fair_table(Mm, mk):
    """최종 확률(모델 점수표와 배당 점수표 반반) 기준 적정 배당 재료. 사이트에서 적정 배당 = 1 + 짐/이김."""
    Mk = market_matrix(mk)
    M = Mm if Mk is None else (Mm + Mk) / 2
    r = lambda v: round(float(v), 4)
    ph, pd, pa = probs(M)
    N = M.shape[0]; D = np.subtract.outer(np.arange(N), np.arange(N))
    h3 = []
    for h in (-2, -1, 1, 2):   # 베트맨식 핸디(무 포함): 홈 골에 h를 더함
        h3.append([h, r(M[D + h > 0].sum()), r(M[D + h == 0].sum()), r(M[D + h < 0].sum())])
    gd = float((D * M).sum())
    c = -round(gd * 4) / 4
    ah = []
    for k in range(-6, 7):
        line = c + k * 0.25
        w, l = _parts(M, line, "ah")
        if 0.12 < w < 0.88:
            ah.append([line, r(w), r(l), r(l), r(w)])   # 원정은 반대
    ou = []
    for k in range(2, 19):
        line = k * 0.25
        w, l = _parts(M, line, "ou")
        if 0.12 < w < 0.88:
            ou.append([line, r(w), r(l)])
    return {"x12": [r(ph), r(pd), r(pa)], "h3": h3, "ah": ah, "ou": ou, "mix": Mk is not None}


# ───────────────────────── 시장·픽 ─────────────────────────
def markets(M, lh, la, odds):
    ph, pd, pa = probs(M)
    mk = {"x12": {"p": [round(ph, 3), round(pd, 3), round(pa, 3)]}}
    o = odds or {}
    imp = [am_to_p(o.get("h")), am_to_p(o.get("d")), am_to_p(o.get("a"))]
    if all(imp):
        s = sum(imp); mk["x12"]["imp"] = [round(x / s, 3) for x in imp]; mk["x12"]["odds"] = [o.get("h"), o.get("d"), o.get("a")]
    # 언더오버
    line = o.get("ou") or 2.5
    pov, ppush = p_over(M, line)
    mk["ou"] = {"line": line, "p_over": round(pov, 3), "p_under": round(1 - pov - ppush, 3), "exp": round(lh + la, 2)}
    io, iu = am_to_p(o.get("over")), am_to_p(o.get("under"))
    if io and iu:
        mk["ou"]["imp"] = [round(io / (io + iu), 3), round(iu / (io + iu), 3)]; mk["ou"]["odds"] = [o.get("over"), o.get("under")]
    # 핸디(아시안): ESPN spread는 홈 기준
    sp = o.get("spread")
    if sp is None:   # 배당이 없으면 모델 기대 득실차에 가까운 .5 라인
        g = lh - la
        sp = -round(g * 2) / 2
        if float(sp).is_integer():
            sp = sp - 0.5 if g > 0 else sp + 0.5
    wh, push = ah_result_prob(M, sp)
    wa = 1 - wh - push
    mk["ah"] = {"line": sp, "p_h": round(wh + push / 2, 3), "p_a": round(wa + push / 2, 3), "exp_gd": round(lh - la, 2), "push": round(push, 3)}
    ih, ia = am_to_p(o.get("hs")), am_to_p(o.get("as"))
    if ih and ia:
        mk["ah"]["imp"] = [round(ih / (ih + ia), 3), round(ia / (ih + ia), 3)]; mk["ah"]["odds"] = [o.get("hs"), o.get("as")]
    mk["prov"] = o.get("prov")
    return mk


# ───────────── 언오버 새 계산 (2026-12-14) ─────────────
# 지금 픽이 언오버로 나온 경기에만 씀. 승무패·핸디 픽은 그대로.
# 출발점: 배당이 보는 예상 골 수. 여기에
#   ① 두 팀 최근 8경기 평균 골 - 오늘 예상 골 (많이 났으면 오히려 줄임)
#   ② 두 팀 최근 경기 양쪽 유효슈팅 합 평균 - 9 (많으면 늘림)
#   ③ 배당 예상 골 - 3
# 1,209경기 검증(절반씩 맞추고 나머지로 채점): 언오버 경기 적중 53.6% → 55.6%, 앞·뒤 절반 모두 상승.
OU_B = (-0.1269, 0.0427, -0.0675)


def market_total(lh, la, line, io):
    """언오버 배당(오버 확률 io)에 맞는 총 예상 골 수. 골 비율은 모델 것을 씀."""
    sh = lh / (lh + la) if lh + la > 0 else 0.5
    lo, hi = 0.3, 7.0
    for _ in range(40):
        T = (lo + hi) / 2
        w, p = p_over(score_matrix(T * sh, T * (1 - sh)), line)
        q = w / (1 - p) if p < 1 else 0.5
        if q < io:
            lo = T
        else:
            hi = T
    return (lo + hi) / 2


def recent_ou(book, tid, kick, n=8):
    gs, sots = [], []
    for m in sorted(book.before(tid, kick), key=lambda m: m["date"], reverse=True):
        s = summ(m["id"])
        st = (s or {}).get("stats") or {}
        if not st:
            continue
        gs.append(m["hs"] + m["as"])
        a = (st.get(m["h"]["id"]) or {}).get("shotsOnTarget"); b = (st.get(m["a"]["id"]) or {}).get("shotsOnTarget")
        if a is not None and b is not None:
            sots.append(a + b)
        if len(gs) >= n:
            break
    return len(gs), (sum(gs) / len(gs) if gs else None), (sum(sots) / len(sots) if sots else None)


def ou_new(book, hid, aid, kick, lh, la, mk):
    o = mk.get("ou") or {}
    if not o.get("imp"):
        return None
    line = o["line"]; Tm = market_total(lh, la, line, o["imp"][0])
    nh, gh, sh_ = recent_ou(book, hid, kick); na, ga, sa = recent_ou(book, aid, kick)
    x = [0.0, 0.0, Tm - 3.0]
    if nh >= 5 and na >= 5:
        x[0] = (gh + ga) / 2 - Tm
        if sh_ is not None and sa is not None:
            x[1] = (sh_ + sa) / 2 - 9.0
    T = Tm * math.exp(sum(b * v for b, v in zip(OU_B, x)))
    sh = lh / (lh + la) if lh + la > 0 else 0.5
    w, p = p_over(score_matrix(T * sh, T * (1 - sh)), line)
    return {"p_over": round(w, 3), "p_under": round(1 - w - p, 3), "exp": round(T, 2), "mkt_exp": round(Tm, 2),
            "old": {"p_over": o["p_over"], "p_under": o["p_under"], "exp": o["exp"]},
            "recent": {"h": round(gh, 2) if gh is not None else None, "a": round(ga, 2) if ga is not None else None,
                       "sot": round((sh_ + sa) / 2, 1) if sh_ is not None and sa is not None else None}}


MIN_X12_DEC = 1.20
OU_MW = float(os.environ.get("OU_MW") or 0.5)   # 시험용: 언오버 최종 확률에서 모델 비중 (기본 0.5 = 지금 규칙)


def am_to_dec(am):
    if am in (None, 0):
        return None
    am = float(am)
    return round(1 + (am / 100 if am > 0 else 100 / -am), 2)


def choose_pick(mk, F, hn, an, only_mkt=None):
    """경기당 픽 하나.
    최종 확률 = 모델 50% + 배당 50% (배당이 없으면 모델만). 무승부를 뺀 선택지 중 최종 확률이 가장 높은 것.
    (이번 시즌 738경기 검증: '모델과 배당 차이가 가장 큰 쪽' 방식은 적중률 51.5%,
     이 방식은 62.6% — 수익률은 같음(-2.4%). 그래서 이쪽을 채택)"""
    side_sum = sum(f.side * f.w for f in F); tot_sum = sum(f.tot * f.w for f in F)
    cands = []
    x = mk["x12"]
    imp = x.get("imp") or [None] * 3
    for i, (lab, nm) in enumerate((("h", f"{hn} 승"), ("d", "무승부"), ("a", f"{an} 승"))):
        p = x["p"][i]
        cands.append({"mkt": "승무패", "sel": lab, "label": nm, "p": p, "imp": imp[i],
                      "align": side_sum if lab == "h" else (-side_sum if lab == "a" else 0)})
    a = mk["ah"]
    for lab, p, ii, nm in (("h", a["p_h"], 0, f"{hn} {fmt_line(a['line'])}"), ("a", a["p_a"], 1, f"{an} {fmt_line(-a['line'])}")):
        gap = (a["exp_gd"] + a["line"]) if lab == "h" else (-a["exp_gd"] - a["line"])
        cands.append({"mkt": "핸디", "sel": lab, "label": nm, "line": a["line"], "p": p,
                      "imp": a["imp"][ii] if a.get("imp") else None, "gap": round(gap, 2),
                      "align": side_sum if lab == "h" else -side_sum})
    o = mk["ou"]
    for lab, p, ii, nm in (("over", o["p_over"], 0, f"오버 {o['line']}"), ("under", o["p_under"], 1, f"언더 {o['line']}")):
        gap = (o["exp"] - o["line"]) if lab == "over" else (o["line"] - o["exp"])
        cands.append({"mkt": "언오버", "sel": lab, "label": nm, "line": o["line"], "p": p,
                      "imp": o["imp"][ii] if o.get("imp") else None, "gap": round(gap, 2),
                      "align": tot_sum if lab == "over" else -tot_sum})
    for c in cands:
        mw = OU_MW if c["mkt"] == "언오버" else 0.5
        c["fin"] = round(mw * c["p"] + (1 - mw) * c["imp"], 3) if c.get("imp") else c["p"]
        c["edge"] = round(c["p"] - c["imp"], 3) if c.get("imp") else 0.0
    # 승무패 배당이 1.20 미만(1.1대 같은 아주 낮은 배당)이면 픽 후보에서 뺌 (사용자 요청, 2026-12-12)
    xo = x.get("odds") or [None] * 3
    for c, am in zip(cands[:3], xo):
        c["dec"] = am_to_dec(am)
    pool = [c for c in cands if c["sel"] != "d" and not (c["mkt"] == "승무패" and c.get("dec") and c["dec"] < MIN_X12_DEC)]
    # 12-17 시험 스위치: 오버 3.5 이상 픽 막기 (지금 모델 시험에서 오버 3.5 픽 24경기 29% −48%). 기본 0 = 안 막음
    if NO_O35 and not only_mkt:
        pool = [c for c in pool if not (c["mkt"] == "언오버" and c["sel"] == "over" and (c.get("line") or 0) >= 3.5)] or pool
    if only_mkt:
        pool = [c for c in pool if c["mkt"] == only_mkt] or pool
    best = dict(max(pool, key=lambda c: (c["fin"], c["align"])))
    best["alts"] = [{k: c.get(k) for k in ("mkt", "sel", "line", "label", "p", "imp", "fin", "edge", "gap")} for c in cands]
    best["has_odds"] = bool(mk["x12"].get("imp") or mk["ou"].get("imp"))
    return best


def fmt_line(x):
    if x is None:
        return ""
    return ("+" if x > 0 else "") + (f"{x:g}" if x else "0")


def direction(pick):
    """픽이 홈 쪽(+1)/원정 쪽(-1)/오버(+2)/언더(-2)/무(0)."""
    if pick["mkt"] == "언오버":
        return 2 if pick["sel"] == "over" else -2
    if pick["sel"] == "d":
        return 0
    return 1 if pick["sel"] == "h" else -1


def story(pick, F, hn, an):
    d = direction(pick)
    def val(f):
        if abs(d) == 2:
            return f.tot * (1 if d > 0 else -1) * f.w
        if d == 0:
            return f.draw * f.w - abs(f.side) * 0.3
        return f.side * d * f.w
    pros = sorted([f for f in F if val(f) > 0.004], key=val, reverse=True)
    cons = sorted([f for f in F if val(f) < -0.004], key=val)
    groups = sorted({f.grp.split("(")[0].split("×")[0] for f in pros})
    s = {"pros": [{"g": f.grp, "t": f.text} for f in pros[:7]], "cons": [{"g": f.grp, "t": f.text} for f in cons[:5]],
         "groups": groups}
    # 사람처럼 풀어 쓴 판단
    lines = []
    if pros:
        lines.append(pros[0].text + ".")
    if len(pros) > 1:
        lines.append(pros[1].text + ".")
    if cons:
        lines.append("다만 " + cons[0].text + ".")
        weight_p = sum(val(f) for f in pros); weight_c = -sum(val(f) for f in cons)
        if weight_p > weight_c * 1.5:
            lines.append("그래도 반대 근거보다 근거 쪽 무게가 확실히 커서 상쇄된다고 봤다.")
        else:
            lines.append("반대 근거도 가볍지 않아서, 모델과 배당을 합친 최종 확률이 결정을 갈랐다.")
    if len(groups) >= 3:
        lines.append(f"{', '.join(groups)} 쪽이 같은 방향을 가리킨다.")
    lines.append(f"그래서 {pick['label']}.")
    s["text"] = " ".join(lines)
    s["aligned"] = len(groups)
    return s
