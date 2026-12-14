"""선수 한글 이름: 위키데이터에서 찾아 model/player_ko.json 에 쌓고, 화면용으로 site/data/player_ko.json 저장.
- 곧 열릴 경기(시작 가까운 순) 라인업·결장자 이름부터, 한 번 갱신에 최대 MAX명만 새로 찾음
- 축구 선수로 적힌 항목만 씀. 한글 이름이 없으면 비워 두고 30일 뒤 다시 찾아봄
- model/player_ko_fix.json 에 적은 표기가 있으면 그게 우선"""
import os, json, glob, time, urllib.parse, datetime as dt
from common import DATA, MODEL, load, save, http_json

CACHE = os.path.join(MODEL, "player_ko.json")
FIX = os.path.join(MODEL, "player_ko_fix.json")
OUT = os.path.join(DATA, "player_ko.json")
MAX, BUDGET = 150, 150   # 한 번에 최대 인원, 최대 초
API = "https://www.wikidata.org/w/api.php"
UA = {"User-Agent": "ms-football/1.0 (https://github.com/jelldi1229-sudo/ms-football; personal analysis site)"}
FOOT = ("football", "soccer", "footballer", "goalkeeper", "defender", "midfielder", "forward", "striker")


def names_from_games():
    """곧 열릴 경기·최근 경기의 선수 이름 (시작 가까운 순)"""
    now = dt.datetime.now(dt.timezone.utc)
    rows = []
    for f in glob.glob(os.path.join(DATA, "g", "*.json")):
        g = load(f) or {}
        try:
            k = dt.datetime.fromisoformat(g["kick"].replace("Z", "+00:00"))
        except Exception:
            continue
        L = (g.get("an") or {}).get("lineup") or {}
        ns = []
        for s in ("h", "a"):
            x = L.get(s) or {}
            ns += [q.get("n") for q in x.get("xi", [])] + [q.get("n") for q in x.get("abs", [])] + list(x.get("miss", [])) + [q.get("n") for q in x.get("scorers", [])]
        rows.append((abs((k - now).total_seconds()), [n for n in ns if n]))
    rows.sort(key=lambda r: r[0])
    seen, out = set(), []
    for _, ns in rows:
        for n in ns:
            if n not in seen:
                seen.add(n); out.append(n)
    return out


def lookup(name):
    """위키데이터에서 이름으로 찾기 → 축구 선수 항목의 한국어 이름 (없으면 '')"""
    q = urllib.parse.urlencode({"action": "wbsearchentities", "search": name, "language": "en", "type": "item", "limit": 5, "format": "json"})
    r = http_json(f"{API}?{q}", headers=UA, tries=2, pause=0.1, timeout=15)
    ids = [x["id"] for x in r.get("search", []) if any(w in (x.get("description") or "").lower() for w in FOOT)]
    if not ids:
        return ""
    q = urllib.parse.urlencode({"action": "wbgetentities", "ids": "|".join(ids[:3]), "props": "labels", "languages": "ko", "format": "json"})
    r = http_json(f"{API}?{q}", headers=UA, tries=2, pause=0.1, timeout=15)
    for i in ids[:3]:
        lab = (((r.get("entities") or {}).get(i) or {}).get("labels") or {}).get("ko")
        if lab and lab.get("value"):
            return lab["value"]
    return ""


def run():
    C = load(CACHE, {}) or {}
    fix = load(FIX, {}) or {}
    today = dt.date.today()
    t0, n_new, n_hit = time.time(), 0, 0
    for n in names_from_games():
        if n_new >= MAX or time.time() - t0 > BUDGET:
            break
        if n in fix:
            continue
        c = C.get(n)
        if c and (c[0] or (today - dt.date.fromisoformat(c[1])).days < 30):
            continue
        try:
            ko = lookup(n)
        except Exception as e:
            print("  한글 이름 찾기 실패", n, e)
            continue
        C[n] = [ko, today.isoformat()]
        n_new += 1; n_hit += 1 if ko else 0
    save(CACHE, C)
    out = {n: v[0] for n, v in C.items() if v[0]}
    out.update({n: v for n, v in fix.items() if v})
    save(OUT, out)
    print(f"선수 한글 이름: 새로 {n_new}명 찾음(한글 있음 {n_hit}명), 전체 {len(out)}명")
