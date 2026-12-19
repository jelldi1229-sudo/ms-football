"""눈여겨볼 기록 (참고용, 모델에는 안 씀)
- 전 구단: 18개 대회 팀마다 최근 기록 중 눈에 띄는 것을 찾아 site/data/teamrec.json
- 곧 열리는 경기: 두 팀 기록 중 그 경기에 맞는 것(홈 팀은 홈 쪽, 원정 팀은 원정 쪽) + 상대 전적 → site/data/notes.json

찾는 것
  범위: 전체 / 홈 / 원정 / 리그 / 리그 홈 / 리그 원정
  상황: 패배 다음 경기 / 승리 다음 경기 / 3일 이내 휴식 / 상위권 상대 / 하위권 상대 (전체·홈·원정과 겹쳐서)
  종류: 승·패·무패·무승·오버·언더·양팀 득점·2골 차 이상 승리·크게 안 짐·무실점·무득점·2골 이상 득점·2골 이상 실점
  모양: 이긴 경기 중 2골 차 이상 / 무실점 / 2골 차 이상 무실점, 진 경기 중 1골 차 / 2골 차 이상, 비긴 경기 중 0:0
  연속: 연승·연패·연속 무패·연속 무승
표본이 적으면 깎아서(윌슨 하한) 정말 두드러지는 것만 남김."""
import os, math, bisect, datetime as dt
from collections import defaultdict
from common import DATA, MAIN, COMP_KO, REC_ONLY, save, parse_utc, now_kst
COMP_KO = dict(COMP_KO, **REC_ONLY)
import model as MD

LEAGUES = [c for c in MAIN if not c.startswith("uefa.")] + list(REC_ONLY)

# (키, 판정, 평균 비율, 문장 끝)
KINDS = [
    ("승", lambda f, a: f > a, 0.40, "승리"),
    ("패", lambda f, a: f < a, 0.32, "패배"),
    ("무패", lambda f, a: f >= a, 0.68, "무패"),
    ("무승", lambda f, a: f <= a, 0.60, "무승"),
    ("오버", lambda f, a: f + a >= 3, 0.52, "2.5 오버"),
    ("언더", lambda f, a: f + a <= 2, 0.48, "2.5 언더"),
    ("오버35", lambda f, a: f + a >= 4, 0.33, "3.5 오버"),   # 12-20 사용자 요청: 3.5 기준 경기도 많아서
    ("언더35", lambda f, a: f + a <= 3, 0.67, "3.5 언더"),
    ("양팀득점", lambda f, a: f > 0 and a > 0, 0.52, "양팀 득점"),
    ("마핸", lambda f, a: f - a >= 2, 0.22, "2골 차 이상 승리"),
    ("플핸", lambda f, a: f - a >= -1, 0.80, "2골 차 이상으로는 안 짐"),
    ("무실점", lambda f, a: a == 0, 0.30, "무실점"),
    ("무득점", lambda f, a: f == 0, 0.25, "무득점"),
    ("다득점", lambda f, a: f >= 2, 0.38, "2골 이상 득점"),
    ("다실점", lambda f, a: a >= 2, 0.38, "2골 이상 실점"),
]
# 이긴/진/비긴 경기 안에서의 모양: (키, 조건 이름, 조건, 판정, 평균, 문장 끝, 최소, 최대)
COND = [
    ("마핸", "승리", lambda f, a: f > a, lambda f, a: f - a >= 2, 0.45, "2골 차 이상", 6, 15),
    ("무실점", "승리", lambda f, a: f > a, lambda f, a: a == 0, 0.50, "무실점", 6, 15),
    ("완승", "승리", lambda f, a: f > a, lambda f, a: f - a >= 2 and a == 0, 0.30, "2골 차 이상 무실점", 6, 15),
    ("플핸", "패배", lambda f, a: f < a, lambda f, a: a - f == 1, 0.55, "1골 차", 5, 12),
    ("크게짐", "패배", lambda f, a: f < a, lambda f, a: a - f >= 2, 0.45, "2골 차 이상", 5, 12),
    ("무득점", "무승부", lambda f, a: f == a, lambda f, a: f == 0, 0.35, "0:0", 5, 12),
]
STREAK = [("승", lambda f, a: f > a, 4, "연속 승리"), ("패", lambda f, a: f < a, 4, "연속 패배"),
          ("무패", lambda f, a: f >= a, 8, "연속 무패"), ("무승", lambda f, a: f <= a, 8, "연속 무승")]


def lb(k, n, z=1.28):
    if not n:
        return 0
    p = k / n
    d = 1 + z * z / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / d


def best_n(flags, base, lo=8, hi=30, need=0.75):
    """최근 N경기(lo~hi) 중 가장 눈에 띄는 N: (점수, k, n)"""
    top, k = None, 0
    for i, v in enumerate(flags[:hi]):
        k += v
        n = i + 1
        if n < lo or k / n < need:
            continue
        s = lb(k, n) - base
        if top is None or s > top[0]:
            top = (s, k, n)
    return top


class Index:
    """팀별 지난 경기 목록(최근 것부터) + 상대 강도(리그 경기당 승점) + 직전 결과·휴식일"""

    def __init__(self, ms):
        self.by = defaultdict(list)
        lg = defaultdict(list)
        for m in ms:
            if not m.get("done") or m.get("hs") is None:
                continue
            d = parse_utc(m["date"])
            for side, t, o, f, a in (("h", m["h"], m["a"], m["hs"], m["as"]), ("a", m["a"], m["h"], m["as"], m["hs"])):
                self.by[t["id"]].append(dict(d=d, f=f, a=a, opp=o["id"], comp=m["comp"], v=side, t=t))
                if m["comp"] in LEAGUES:
                    lg[t["id"]].append((d, 3 if f > a else 1 if f == a else 0))
        self.lg = {k: sorted(v, key=lambda x: x[0]) for k, v in lg.items()}
        self.lgd = {k: [x[0] for x in v] for k, v in self.lg.items()}
        for tid, rows in self.by.items():
            rows.sort(key=lambda r: r["d"])
            prev = None
            for r in rows:
                r["gap"] = (r["d"] - prev["d"]).days if prev else None
                r["prev"] = (1 if prev["f"] > prev["a"] else 0 if prev["f"] == prev["a"] else -1) if prev else None
                r["oppg"] = self.ppg(r["opp"], r["d"])
                prev = r
            rows.reverse()

    def ppg(self, tid, before, n=15):
        ds = self.lgd.get(tid)
        if not ds:
            return None
        i = bisect.bisect_left(ds, before)
        xs = self.lg[tid][max(0, i - n):i]
        return sum(p for _, p in xs) / len(xs) if len(xs) >= 6 else None

    def rows(self, tid, before, days=730):
        """기록은 최근 2년 안에서만 (오래된 기록은 지금 팀과 달라서 뺌)"""
        lo = before - dt.timedelta(days=days)
        return [r for r in self.by.get(tid, []) if lo <= r["d"] < before]


SCOPES = [("", None, False), ("홈 ", "h", False), ("원정 ", "a", False), ("리그 ", None, True), ("리그 홈 ", "h", True), ("리그 원정 ", "a", True)]
# 상황: (키, 이름, 판정). '직전 패배 뒤' = 바로 앞 경기(홈·원정 상관없이)를 진 뒤의 경기
CTX = [("L", "직전 패배 뒤", lambda r: r["prev"] == -1), ("W", "직전 승리 뒤", lambda r: r["prev"] == 1),
       ("D", "직전 무승부 뒤", lambda r: r["prev"] == 0),
       ("R3", "3일 이내 휴식 뒤", lambda r: r["gap"] is not None and r["gap"] <= 3),
       ("TOP", "상위권 상대", lambda r: r["oppg"] is not None and r["oppg"] >= 1.8),
       ("BOT", "하위권 상대", lambda r: r["oppg"] is not None and r["oppg"] < 1.1)]


def ctx_now(IX, tid, kick, opp):
    """곧 열릴 경기의 상황 키 (직전 결과, 휴식일, 상대 강도)"""
    rows = IX.rows(tid, kick)
    if not rows:
        return []
    last = rows[0]
    r = {"prev": 1 if last["f"] > last["a"] else 0 if last["f"] == last["a"] else -1,
         "gap": (kick - last["d"]).days, "oppg": IX.ppg(opp, kick)}
    return [k for k, _, f in CTX if f(r)]


def find(rows, comp, tk, venue=None, cut=0.12, now_ctx=None, allonly=False):
    """한 팀의 눈에 띄는 기록 후보. venue='h'/'a'면 그쪽 범위만(곧 열릴 경기용). allonly=True면 홈·원정 상관없는 범위만(12-19)."""
    out = []

    def add(s, kind, k, n, scope, text, src, ctx=None):
        d0 = src[n - 1]["d"].strftime("%Y.%m") if len(src) >= n else None
        out.append(dict(s=round(s, 3), kind=kind, k=k, n=n, scope=scope.strip(), text=f"{tk}, 최근 {text}", since=d0, ctx=ctx))

    def many(k, n):
        return "모두" if k == n else f"중 {k}경기"

    scopes = [x for x in SCOPES if (venue is None or x[1] in (None, venue)) and (not allonly or x[1] is None)]
    for sname, sv, league in scopes:
        rs = [r for r in rows if (sv is None or r["v"] == sv) and (not league or r["comp"] == comp)]
        if len(rs) < 5:
            continue
        for key, fn, base, word in KINDS:
            r = best_n([fn(x["f"], x["a"]) for x in rs], base)
            if r and r[0] > cut:
                add(r[0], key, r[1], r[2], sname, f"{sname}{r[2]}경기 {many(r[1], r[2])} {word}", rs)
        for key, lab, pre, fn, base, word, lo, hi in COND:
            xs = [x for x in rs if pre(x["f"], x["a"])]
            r = best_n([fn(x["f"], x["a"]) for x in xs], base, lo, hi, 0.8)
            if r and r[0] > cut:
                add(r[0], key, r[1], r[2], sname + lab, f"{sname}{lab} {r[2]}경기 {many(r[1], r[2])} {word}", xs)
        if league:
            continue
        for ck, cname, cf in CTX:
            if now_ctx is not None and ck not in now_ctx:
                continue
            xs = [x for x in rs if cf(x)]
            if len(xs) < 6:
                continue
            pre = (sname.strip() + " · ") if sname else ""
            for key, fn, base, word in KINDS:
                r = best_n([fn(x["f"], x["a"]) for x in xs], base, 6, 20, 0.8)
                if r and r[0] > cut + 0.05:
                    add(r[0] - 0.03, key, r[1], r[2], sname + cname, f"{pre}{cname} {r[2]}경기 {many(r[1], r[2])} {word}", xs, ck)
    for key, fn, lo, word in STREAK:
        n = 0
        for x in rows:
            if not fn(x["f"], x["a"]):
                break
            n += 1
        if n >= lo:
            add(0.1 + n * 0.035, key, n, n, "연속", f"{n}경기 {word}", rows)
    out.sort(key=lambda x: -x["s"])
    seen, cnt, res = set(), defaultdict(int), []
    for x in out:
        if (x["kind"], x["scope"]) in seen or cnt[x["kind"]] >= 2:
            continue
        seen.add((x["kind"], x["scope"]))
        cnt[x["kind"]] += 1
        res.append(x)
    return res


# ── 기록 ↔ 픽 연결 (12-17): 기록이 말하는 일과 픽이 맞는 일이 점수 시나리오에서 같이 일어나는지(같이 일어날 확률 / 따로 곱) ──
KP = {k: fn for k, fn, _, _ in KINDS}
KP.update({"완승": lambda f, a: f - a >= 2 and a == 0, "크게짐": lambda f, a: f - a <= -2})


def ev_pred(kind, scope=""):
    if kind == "무득점" and (scope or "").endswith("무승부"):
        return lambda f, a: f == 0 and a == 0
    if kind == "무실점" and (scope or "").endswith("승리"):
        return lambda f, a: f > a and a == 0
    return KP.get(kind)


def _pm(lam, n=11):
    lh, la = float(lam["h"]), float(lam["a"])
    ph = [math.exp(-lh) * lh ** i / math.factorial(i) for i in range(n)]
    pa = [math.exp(-la) * la ** j / math.factorial(j) for j in range(n)]
    return [(i, j, ph[i] * pa[j]) for i in range(n) for j in range(n)]


def support(kind, scope, home, pick, lam, PM=None):
    """+1 기록이 이 픽을 받쳐 줌, −1 반대, 0 상관없음. home=기록 주인이 홈 팀인지."""
    import build
    fn = ev_pred(kind, scope)
    if not fn or not lam or lam.get("h") is None:
        return 0
    W = E = WE = 0.0
    for i, j, q in PM or _pm(lam):
        e = fn(i, j) if home else fn(j, i)
        w = max(build.settle(pick, i, j), 0)
        W += q * w; E += q * e; WE += q * w * e
    if W <= 1e-6 or E < 0.02 or E > 0.98:
        return 0
    lift = WE / (W * E)
    return 1 if lift >= 1.1 else (-1 if lift <= 0.9 else 0)


def game_records(IX, m, lim=6):
    """경기 전 기준 두 팀 기록(그 경기 쪽 범위·상황만, 팀마다 lim개) + 상대 전적. [(item, 홈 팀 기록?)]"""
    k = parse_utc(m["date"]); out = []
    for t, o, side in ((m["h"], m["a"], "h"), (m["a"], m["h"], "a")):
        rows = IX.rows(t["id"], k)
        comp = m["comp"] if m["comp"] in LEAGUES else team_comp(rows)
        for x in find(rows, comp, MD.tko(t), venue=side, now_ctx=ctx_now(IX, t["id"], k, o["id"]))[:lim]:
            out.append((x, side == "h"))
    h2h = [r for r in IX.rows(m["h"]["id"], k) if r["opp"] == m["a"]["id"]][:10]
    if len(h2h) >= 5:
        for who in (1, -1):
            w = sum(1 for r in h2h if (r["f"] - r["a"]) * who > 0)
            if w / len(h2h) >= 0.7:
                out.append((dict(kind="승", scope="상대 전적", k=w, n=len(h2h), s=round(lb(w, len(h2h)) - 0.3, 3)), who == 1))
    return out


def team_comp(rows):
    c = defaultdict(int)
    for r in rows[:30]:
        if r["comp"] in LEAGUES:
            c[r["comp"]] += 1
    return max(c, key=c.get) if c else None


def run(ms, up):
    now = dt.datetime.now(dt.timezone.utc)
    IX = Index(ms)
    teams = {}
    since = now - dt.timedelta(days=150)
    for tid in list(IX.by):
        rows = IX.rows(tid, now)
        # 지금 18개 대회 리그에서 뛰는 팀만 (최근 150일 안에 리그 경기)
        lgr = [r for r in rows if r["comp"] in LEAGUES and r["d"] >= since]
        if not lgr:
            continue
        comp = team_comp(lgr)
        if comp is None:
            continue
        t = rows[0]["t"]
        tk = MD.tko(t)
        items = find(rows, comp, tk)[:12]
        if not items:
            continue
        teams[str(tid)] = dict(ko=tk, logo=t.get("logo"), comp=comp, compKo=COMP_KO.get(comp, comp), items=items)
    # 기록만 하는 리그는 사이트에 경기 화면이 없으니 다음 경기 정보만 붙임 (링크 없음)
    up = list(up) + [m for m in ms if m["comp"] in REC_ONLY and not m["done"] and now <= parse_utc(m["date"]) <= now + dt.timedelta(days=7)]
    for m in sorted(up, key=lambda m: m["date"]):
        if m["done"]:
            continue
        for t, o, v in ((m["h"], m["a"], "홈"), (m["a"], m["h"], "원정")):
            x = teams.get(str(t["id"]))
            if x and "next" not in x:
                x["next"] = dict(eid=None if m["comp"] in REC_ONLY else m["id"], kick=m["date"], opp=MD.tko(o), v=v, compKo=COMP_KO.get(m["comp"], m["comp"]),
                                 ctx=ctx_now(IX, t["id"], parse_utc(m["date"]), o["id"]))
    save(os.path.join(DATA, "teamrec.json"), {"at": now_kst().strftime("%Y-%m-%d %H:%M"), "teams": teams})
    items = []
    # 경기가 시작·종료돼도 그 경기 기록은 30시간 동안 그대로 남김 (경기 전 기준으로 계산해서 값도 안 바뀜)
    for m in ms:
        if m["comp"] not in MAIN:
            continue
        k = parse_utc(m["date"])
        if not (now - dt.timedelta(hours=30) <= k <= now + dt.timedelta(hours=48)):
            continue
        hk, ak = MD.tko(m["h"]), MD.tko(m["a"])
        base = {"eid": m["id"], "kick": m["date"], "comp": m["comp"], "compKo": COMP_KO.get(m["comp"], m["comp"]), "h": hk, "a": ak}
        cand = []
        for t, tk, side in ((m["h"], hk, "h"), (m["a"], ak, "a")):
            rows = IX.rows(t["id"], k)
            comp = m["comp"] if m["comp"] in LEAGUES else team_comp(rows)
            for x in find(rows, comp, tk, venue=side, now_ctx=ctx_now(IX, t["id"], k, (m["a"] if side == "h" else m["h"])["id"])):
                cand.append(dict(base, team=tk, tid=t["id"], logo=t.get("logo"), **x))
        h2h = [r for r in IX.rows(m["h"]["id"], k) if r["opp"] == m["a"]["id"]][:10]
        if len(h2h) >= 5:
            for tk, t, who in ((hk, m["h"], 1), (ak, m["a"], -1)):
                w = sum(1 for r in h2h if (r["f"] - r["a"]) * who > 0)
                if w / len(h2h) >= 0.7:
                    cand.append(dict(base, team=tk, tid=t["id"], logo=t.get("logo"), s=round(lb(w, len(h2h)) - 0.3, 3), kind="승", k=w, n=len(h2h),
                                     scope="상대 전적", text=f"{tk}, 상대 전적 최근 {len(h2h)}경기 " + ("모두" if w == len(h2h) else f"중 {w}경기") + " 승리"))
        # 12-19 사용자 요청: 홈·원정 상관없는 기록도 따로 (경기 상세에서 나눠 보여 줌, grp="o")
        for t, tk, side in ((m["h"], hk, "h"), (m["a"], ak, "a")):
            rows = IX.rows(t["id"], k)
            comp = m["comp"] if m["comp"] in LEAGUES else team_comp(rows)
            seen_o, got_o = set(), 0
            for x in find(rows, comp, tk, allonly=True, now_ctx=ctx_now(IX, t["id"], k, (m["a"] if side == "h" else m["h"])["id"])):
                if x["kind"] in seen_o:
                    continue
                seen_o.add(x["kind"])
                items.append(dict(base, team=tk, tid=t["id"], logo=t.get("logo"), grp="o", **x))
                got_o += 1
                if got_o >= 5:
                    break
        cand.sort(key=lambda x: -x["s"])
        seen, got = set(), 0
        for it in cand:
            key = (it["team"], it["kind"])
            if key in seen:
                continue
            seen.add(key)
            items.append(it)
            got += 1
            if got >= 5:
                break
    items.sort(key=lambda x: -x["s"])
    items = [x for x in items if x.get("grp") != "o"][:300] + [x for x in items if x.get("grp") == "o"][:2000]
    save(os.path.join(DATA, "notes.json"), {"at": now_kst().strftime("%Y-%m-%d %H:%M"), "items": items})
    print("눈여겨볼 기록: 구단", len(teams), "곳, 곧 열릴 경기 기록", len(items), "개")
