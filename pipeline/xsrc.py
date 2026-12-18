"""12-19 예상 라인업 교차 확인용 다른 출처 (사용자 지시: 예상 라인업·결장 정보가 중요하니 여러 곳을 같이 보기).
출처: Sportsgambler(대부분 리그, 전체 이름), Sports Mole(경기 미리보기의 'possible starting lineup', 성만), RotoWire(5대 리그, 부상 OUT/QUES 포함).
산출물: cache/xsrc.json {경기번호: {"h": {출처: [이름...]}, "a": {...}, "inj": {"h": [[이름, 상태]], "a": [...]}, "at": 시각}}
요청을 줄이려고 출처 페이지마다 저장해 두고 일정 시간(킥오프 3시간 안 20분, 그 밖 90분) 안에는 다시 안 받음."""
import os, re, json, time, difflib, html, unicodedata, datetime as dt, urllib.request
from common import CACHE, load, save, parse_utc

OUT = os.path.join(CACHE, "xsrc.json")
PG = os.path.join(CACHE, "xsrc_pages.json")
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"}
SG = {"eng.1": "england-premier-league", "eng.2": "england-championship", "sco.1": "scottish-premiership", "esp.1": "spain-la-liga",
      "esp.2": "spain-la-liga-2", "ita.1": "italy-serie-a", "ita.2": "italy-serie-b", "ger.1": "germany-bundesliga", "fra.1": "france-ligue-1",
      "ned.1": "netherlands-eredivisie", "bel.1": "belgium-first-division-a", "por.1": "portugal-primeira-liga", "tur.1": "turkey-super-lig",
      "uefa.champions": "uefa-champions-league", "uefa.europa": "uefa-europa-league", "jpn.1": "japan-j1-league", "aus.1": "australia-a-league",
      "eng.fa": "england-fa-cup", "eng.league_cup": "england-efl-cup", "esp.copa_del_rey": "spain-copa-del-rey", "ger.dfb_pokal": "germany-dfb-pokal",
      "fra.coupe_de_france": "coupe-de-france", "ned.cup": "netherlands-knvb-cup", "uefa.europa.conf": "uefa-europa-conference-league", "sco.tennents": "scottish-cup"}
ALIAS = {"wolves": "wolverhampton", "spurs": "tottenham", "man": "manchester", "brighton and hove albion": "brighton", "nottm": "nottingham",
         "psg": "paris saint germain", "inter": "internazionale", "atletico": "atletico madrid", "bayern": "bayern munich", "gladbach": "monchengladbach",
         "leverkusen": "bayer leverkusen", "qpr": "queens park rangers", "west brom": "west bromwich albion", "sheff": "sheffield"}
RW = {"eng.1": "EPL", "esp.1": "LIGA", "ita.1": "SERI", "ger.1": "BUND", "fra.1": "FRAN"}


def norm(s):
    s = html.unescape(s or "").translate(str.maketrans({"ø": "o", "æ": "ae", "ß": "ss", "ł": "l", "ı": "i"}))
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(fc|cf|afc|sc|ac|as|ssc|us|ud|cd|rcd|sd|sv|vfb|vfl|tsg|bsc|rb|fk|sk|kv|kvc|krc|rsc|cs|sl|bv|rc|real)\b", " ", s)
    s = s.replace("utd", "united").replace("&", "and")
    for k, v in ALIAS.items():
        s = re.sub(rf"\b{k}\b", v, s)
    return re.sub(r"[^a-z ]+", " ", s).split()


def tsim(a, b):
    A, B = norm(a), norm(b)
    if not A or not B:
        return 0
    ja = " ".join(A); jb = " ".join(B)
    r = difflib.SequenceMatcher(None, ja, jb).ratio()
    if set(A) & set(B):
        r = max(r, 0.7 + 0.3 * len(set(A) & set(B)) / max(len(set(A)), len(set(B))))
    if ja.startswith(jb) or jb.startswith(ja):
        r = max(r, 0.85)
    return r


_pages = None
T0 = None
STOP = False
BUDGET = 90   # 한 번 갱신에 새로 받는 데 쓰는 시간(초) — 넘으면 저장본만 씀 (가까운 경기부터 받음)


def get(u, ttl, hdr=None):
    """출처 페이지 받기 (ttl 초 안이면 저장본)"""
    global _pages, T0
    if _pages is None:
        _pages = load(PG, {}) or {}
    T0 = T0 or time.time()
    c = _pages.get(u)
    if c and time.time() - c["t"] < ttl:
        return c["b"]
    if time.time() - T0 > BUDGET or STOP:
        return c["b"] if c else None
    try:
        b = urllib.request.urlopen(urllib.request.Request(u, headers=dict(UA, **(hdr or {}))), timeout=25).read().decode("utf-8", "replace")
    except Exception as e:
        print("   다른 출처 받기 실패", u[:80], repr(e)[:80])
        return c["b"] if c else None
    print("   다른 출처 받음", u[:90], f"{time.time()-T0:.0f}초", flush=True)
    _pages[u] = {"t": time.time(), "b": b}
    time.sleep(0.4)
    return b


def strip(t):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(t or ""))).strip()


# ── Sportsgambler ──
def sg_league(slug, ttl):
    t = get(f"https://www.sportsgambler.com/lineups/football/{slug}/", ttl)
    if not t:
        return []
    t = re.sub(r"\s+", " ", t)
    out = []
    # 정규식이 큰 페이지에서 멈춘 적이 있어(12-19 쿠프드프랑스) 문자열 나누기로 찾음
    for chunk in t.split('<span class="fxs-team home">')[1:]:
        h = chunk.split("</span>", 1)[0]
        i = chunk.find('<span class="fxs-team">')
        k = chunk.find("reply_click(")
        if i < 0 or k < 0 or k < i:
            continue
        a = chunk[i + 23:].split("</span>", 1)[0]
        g = re.match(r"(\d+)", chunk[k + 12:k + 30])
        if g:
            out.append((strip(h), strip(a), g.group(1)))
    return out


def sg_game(gid, ttl, ref):
    t = get(f"https://www.sportsgambler.com/lineups/lineups-load2.php?id={gid}", ttl, {"X-Requested-With": "XMLHttpRequest", "Referer": ref})
    if not t:
        return None
    t = re.sub(r"\s+", " ", t)
    hs = t.find('class="lineups-home'); aw = t.find('class="lineups-away')
    if hs < 0 or aw < 0:
        return None
    name = lambda s: [strip(x) for x in re.findall(r'<span class="player-name">(.*?)</span>', s)]
    h, a = name(t[hs:aw])[:11], name(t[aw:])[:11]
    conf = "Confirmed Lineup" in t
    return {"h": h, "a": a, "conf": conf} if len(h) >= 9 and len(a) >= 9 else None


# ── Sports Mole ──
def sm_index(ttl):
    t = get("https://www.sportsmole.co.uk/football/preview/", ttl)
    if not t:
        return []
    return sorted(set(re.findall(r'href="(/football/[^"]*?/preview/[^"]*?-vs-[^"]*?_\d+\.html)"', t)))


def sm_game(path, ttl):
    t = get("https://www.sportsmole.co.uk" + path, ttl)
    if not t:
        return None
    res = []
    for m in re.finditer(r"<(?:strong|b)>\s*([^<]{2,60}?) possible starting line-?up:?\s*</(?:strong|b)>\s*(?:</p>\s*<p[^>]*>)?\s*(?:<br\s*/?>)?\s*([^<]{20,400})", t, re.I):
        team, line = strip(m.group(1)), strip(m.group(2))
        names = [x.strip(" .") for x in re.split(r"[;,]", line) if x.strip(" .")]
        names = [re.sub(r"\s*\(.*?\)", "", x) for x in names][:11]
        if len(names) >= 9:
            res.append((team, names))
    return res


# ── RotoWire ──
def rw_league(code, ttl):
    t = get(f"https://www.rotowire.com/soccer/lineups.php?league={code}", ttl)
    if not t:
        return []
    t = re.sub(r"\s+", " ", t)
    out = []
    for blk in t.split('<div class="lineup is-soccer">')[1:]:
        tm = re.findall(r'<div class="lineup__mteam is-(home|visit)">\s*(.*?)\s*<', blk)
        if len(tm) < 2:
            continue
        sides = {}
        for side, ul in re.findall(r'<ul class="lineup__list is-(home|visit)">(.*?)</ul>', blk):
            mid = ul.find("lineup__title is-middle")
            xi_part, inj_part = (ul[:mid], ul[mid:]) if mid >= 0 else (ul, "")
            xi = re.findall(r'<li class="lineup__player">.*?<a title="([^"]+)"', xi_part)[:11]
            inj = re.findall(r'<a title="([^"]+)"[^>]*>.*?</a>\s*<span class="lineup__inj">([A-Z]+)</span>', inj_part)
            conf = "is-confirmed" in xi_part
            sides["h" if side == "home" else "a"] = {"xi": xi, "inj": inj, "conf": conf}
        out.append((tm[0][1], tm[1][1], sides))
    return out


def run(ms, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    up = sorted([m for m in ms if not m.get("done") and now - dt.timedelta(minutes=30) < parse_utc(m["date"]) < now + dt.timedelta(hours=48)],
                key=lambda m: m["date"])
    if not up:
        return {}
    soon = lambda m: (parse_utc(m["date"]) - now).total_seconds() < 3 * 3600
    ttl_all = 20 * 60 if any(soon(m) for m in up) else 90 * 60
    res = {}

    def put(m, side, src, names):
        if names and len(names) >= 9:
            res.setdefault(m["id"], {"h": {}, "a": {}, "inj": {"h": [], "a": []}})[side][src] = names

    def best(cands, m):
        """출처의 (홈 이름, 원정 이름)이 이 경기와 맞는 정도"""
        return tsim(cands[0], m["h"]["name"]) + tsim(cands[1], m["a"]["name"])
    by_comp = {}
    for m in up:
        by_comp.setdefault(m["comp"], []).append(m)
    n = {"sportsgambler": 0, "sportsmole": 0, "rotowire": 0}
    # 1) 목록 페이지 먼저 (리그별 Sportsgambler·RotoWire, Sports Mole 목록) — 가까운 경기 리그부터
    comps = sorted(by_comp, key=lambda c: by_comp[c][0]["date"])
    sgL = {c: sg_league(SG[c], ttl_all) for c in comps if c in SG}
    # Sports Mole·RotoWire는 갱신이 멈춘 원인 확인 전까지 끔 (XS_ALL=1이면 켬)
    ALL = os.environ.get("XS_ALL") == "1"
    rwL = {c: rw_league(RW[c], ttl_all) for c in comps if c in RW} if ALL else {}
    idx = sm_index(ttl_all) if ALL else []
    # 2) 경기별 페이지는 킥오프 가까운 순서로
    for m in up:
        L = sgL.get(m["comp"]) or []
        c = max(L, key=lambda x: best(x, m), default=None)
        if c and best(c, m) >= 1.4:
            g = sg_game(c[2], 20 * 60 if soon(m) else ttl_all, f"https://www.sportsgambler.com/lineups/football/{SG[m['comp']]}/")
            if g:
                put(m, "h", "sportsgambler", g["h"]); put(m, "a", "sportsgambler", g["a"]); n["sportsgambler"] += 1

        def slug_score(p):
            s = re.search(r"/preview/([^/]+?)-prediction", p)
            if not s or "-vs-" not in s.group(1):
                return 0
            hh, aa = s.group(1).split("-vs-", 1)
            return tsim(hh.replace("-", " "), m["h"]["name"]) + tsim(aa.replace("-", " "), m["a"]["name"])
        p = max(idx, key=slug_score, default=None)
        if p and slug_score(p) >= 1.5:
            g = sm_game(p, 60 * 60 if soon(m) else 3 * 3600)
            for team, names in (g or []):
                side = "h" if tsim(team, m["h"]["name"]) >= tsim(team, m["a"]["name"]) else "a"
                put(m, side, "sportsmole", names)
            if g:
                n["sportsmole"] += 1

        L = rwL.get(m["comp"]) or []
        c = max(L, key=lambda x: best(x, m), default=None)
        if c and best(c, m) >= 1.4:
            for s_ in ("h", "a"):
                d = c[2].get(s_) or {}
                put(m, s_, "rotowire", d.get("xi"))
                if d.get("inj"):
                    res.setdefault(m["id"], {"h": {}, "a": {}, "inj": {"h": [], "a": []}})["inj"][s_] = [[a, b] for a, b in d["inj"]]
            n["rotowire"] += 1
    for v in res.values():
        v["at"] = now.strftime("%Y-%m-%dT%H:%MZ")
    old = load(OUT, {}) or {}
    for k, v in old.items():      # 이번에 못 받은 경기는 지난 자료 유지(3시간 안)
        if k not in res and v.get("at", "") >= (now - dt.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%MZ"):
            res[k] = v
    save(OUT, res)
    save(PG, {u: c for u, c in (_pages or {}).items() if time.time() - c["t"] < 6 * 3600})
    print("   다른 출처 예상 라인업:", n, "경기", len(res))
    return res
