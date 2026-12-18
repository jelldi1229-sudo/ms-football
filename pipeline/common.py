"""공통: 경로, 대회 목록, HTTP(재시도·캐시), 한국 시간."""
import os, json, time, gzip, urllib.request, urllib.error, datetime as dt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "cache")          # Actions 캐시로 보관(커밋 안 함)
MODEL = os.path.join(ROOT, "model")          # 커밋되는 상태 파일(픽 기록 등)
SITE = os.path.join(ROOT, "site")
DATA = os.path.join(SITE, "data")
for _d in (CACHE, MODEL, DATA):
    os.makedirs(_d, exist_ok=True)

KST = dt.timezone(dt.timedelta(hours=9))
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer"

# 분석 대상 18개 대회 (ESPN 코드, 한글 이름, 종류)
COMPS = [
    ("eng.1", "프리미어리그", "league"),
    ("eng.2", "챔피언십", "league"),
    ("sco.1", "스코틀랜드 리그", "league"),
    ("esp.1", "라리가", "league"),
    ("esp.2", "라리가2", "league"),
    ("ita.1", "세리에A", "league"),
    ("ita.2", "세리에B", "league"),
    ("ger.1", "분데스리가", "league"),
    ("fra.1", "리그1", "league"),
    ("ned.1", "에레디비시", "league"),
    ("bel.1", "벨기에 리그", "league"),
    ("por.1", "프리메이라리가", "league"),
    ("tur.1", "튀르키예 리그", "league"),
    ("uefa.champions", "챔피언스리그", "europe"),
    ("uefa.europa", "유로파리그", "europe"),
    ("jpn.1", "J1리그", "league"),
    ("ksa.1", "사우디 리그", "league"),
    ("aus.1", "A리그", "league"),
]
COMP_KO = {c[0]: c[1] for c in COMPS}
MAIN = [c[0] for c in COMPS]
# 피로도·로테이션 계산용 일정만 받는 대회(국내 컵, 컨퍼런스리그)
CUPS = {
    "eng.fa": "FA컵", "eng.league_cup": "카라바오컵", "esp.copa_del_rey": "코파델레이",
    "fra.coupe_de_france": "쿠프드프랑스", "ita.coppa_italia": "코파이탈리아", "ger.dfb_pokal": "DFB포칼",
    "ned.cup": "KNVB컵", "por.taca.portugal": "타사드포르투갈", "uefa.europa.conf": "컨퍼런스리그",
    "esp.super_cup": "수페르코파", "ita.super_cup": "수페르코파 이탈리아나",
}
ALL_COMP_KO = dict(COMP_KO, **CUPS)
ANALYZE = MAIN + list(CUPS)   # 사이트에 픽을 내는 대회 (컵은 추천·모델 성적과 따로)
# 픽 없이 구단 기록만 만드는 리그 (지금은 없음)
REC_ONLY = {}
# 픽은 내지만 추천·로또픽·모델 성적·그림별 픽에서 빼는 리그 (시험: 확률 높은 픽일수록 덜 맞음)
NOSTAT = {"aus.1"}
# 12-18 큰 구단 (ESPN 이름) — 큰 구단 승 추천(build.big_bet)·시험(mktest) 같이 씀
BIG_CLUBS = {b.lower() for b in ["Arsenal", "Chelsea", "Liverpool", "Manchester City", "Manchester United", "Tottenham Hotspur",
    "Real Madrid", "Barcelona", "Atletico Madrid", "Atlético Madrid", "Juventus", "Internazionale", "AC Milan", "Napoli", "AS Roma",
    "Bayern Munich", "Borussia Dortmund", "Paris Saint-Germain", "Marseille", "Ajax", "PSV Eindhoven", "Feyenoord",
    "Benfica", "FC Porto", "Sporting CP", "Galatasaray", "Fenerbahce", "Fenerbahçe", "Besiktas", "Beşiktaş", "Celtic", "Rangers",
    "Al Hilal", "Al Nassr", "Al Ittihad", "Al Ahli", "Club Brugge", "Anderlecht"]}
HIST_FROM = 2010   # 장기 역사 기록은 이 해부터


def now_kst():
    return dt.datetime.now(KST)


def kst_date(offset=0):
    return (now_kst() + dt.timedelta(days=offset)).strftime("%Y-%m-%d")


def parse_utc(s):
    s = s.replace("Z", "+00:00")
    if len(s) == 22:  # 2026-12-12T15:00+00:00
        s = s[:16] + ":00" + s[16:]
    return dt.datetime.fromisoformat(s)


def to_kst(s):
    return parse_utc(s).astimezone(KST)


_last = [0.0]


def http_json(url, headers=None, tries=4, pause=0.15, timeout=30):
    h = {"User-Agent": "Mozilla/5.0 (ms-football)", "Accept": "application/json,text/html;q=0.9,*/*;q=0.8"}
    if headers:
        h.update(headers)
    err = None
    for i in range(tries):
        wait = pause - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                _last[0] = time.time()
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                txt = raw.decode("utf-8", "replace")
                if "json" in (r.headers.get("Content-Type") or "") or txt[:1] in "{[":
                    return json.loads(txt)
                return txt
        except urllib.error.HTTPError as e:
            err = e
            if e.code in (400, 403, 404):
                raise
        except Exception as e:  # 네트워크 일시 오류
            err = e
        time.sleep(1.5 * (i + 1))
    raise err


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save(path, obj, compact=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
