"""API-Football(api-sports) — 3way 핸디(유럽식 핸디) 배당 확인용.
키는 깃허브 비밀값 APISPORTS_KEY 에서만 읽고, 절대 출력하지 않는다.
무료 요금제가 하루 100번이라 12시간에 한 번만 부른다."""
import os, json, time, urllib.request, datetime as dt
from common import CACHE, load, save

BASE = "https://v3.football.api-sports.io"
PROBE = os.path.join(CACHE, "apisports_probe.json")


def get(path):
    key = os.environ.get("APISPORTS_KEY")
    if not key:
        return None
    req = urllib.request.Request(BASE + path, headers={"x-apisports-key": key})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def probe():
    """오늘 경기 배당 한 쪽(page 1)을 받아서 어떤 배당 종류가 있는지, 3way 핸디가 있는지 기록."""
    if not os.environ.get("APISPORTS_KEY"):
        print("   API-Football: 키 없음 (건너뜀)"); return
    old = load(PROBE, {}) or {}
    if old.get("t") and time.time() - old["t"] < 12 * 3600:
        print("   API-Football: 12시간 안에 확인함 (건너뜀) ·", old.get("summary")); return
    day = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y-%m-%d")
    try:
        j = get(f"/odds?date={day}&page=1") or {}
    except Exception as e:
        print("   API-Football 실패:", str(e)[:120]); return
    errs = j.get("errors")
    res = j.get("response") or []
    names, hres = {}, []
    for f in res:
        for b in f.get("bookmakers") or []:
            for bet in b.get("bets") or []:
                names[bet.get("name")] = names.get(bet.get("name"), 0) + 1
                if "handicap result" in str(bet.get("name", "")).lower() and len(hres) < 3:
                    hres.append({"bookmaker": b.get("name"), "fixture": (f.get("fixture") or {}).get("id"),
                                 "values": (bet.get("values") or [])[:9]})
    summary = f"경기 {len(res)}개 · 전체 {(j.get('paging') or {}).get('total')}쪽 · 3way 핸디 {'있음' if hres else '없음'}"
    save(PROBE, {"t": time.time(), "day": day, "summary": summary, "errors": errs, "remaining": (j.get('paging') or {}),
                 "bets": sorted(names, key=lambda k: -names[k])[:40], "handicap_result": hres})
    print("   API-Football:", summary, "· 오류:", errs or "없음")
    print("   배당 종류:", ", ".join(sorted(names, key=lambda k: -names[k])[:25]))
    for h in hres[:2]:
        print("   3way 핸디 예:", h["bookmaker"], h["values"])
