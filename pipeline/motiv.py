"""시즌 막판 동기 (순위표로 판정) → 주의 표시 (픽·추천은 안 바꿈, 화면 표시만).

12-17 시험(football-data 11개 리그 6시즌, 경기 당시 순위표를 결과로 다시 만들어 배당과 비교):
  막판 8경기 안 · 두 팀 다 걸린 것 없음 358경기 → 2.5골 넘김 64% vs 배당 57% (6시즌 중 5)
  막판 5경기 안 · 두 팀 다 강등 싸움 186경기 → 2.5골 넘김 41% vs 배당 50% (6시즌 모두)
  막판 5경기 안 · 강등 싸움 팀의 홈 경기 620경기 → 홈 승 36% vs 배당 32% (6시즌 중 5)
남은 경기가 많은 지금(시즌 중반)은 아무것도 안 뜬다. 산출물: site/data/motiv.json {경기번호: {"t": [표시 문구], "k": [종류], "rem": 남은 경기}}
"""
import os, sys, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA, load, save, parse_utc

# 대회: (강등권 칸 수(플레이오프 포함), 목표권 칸 수(유럽대항전·승격 플레이오프 포함)) — 시험과 같은 값
LG = {"eng.1": (3, 6), "eng.2": (3, 6), "esp.1": (3, 7), "esp.2": (4, 6), "ita.1": (3, 7), "ita.2": (3, 8),
      "ger.1": (3, 7), "fra.1": (3, 6), "ned.1": (3, 7), "por.1": (3, 5), "tur.1": (4, 4)}


def status(rows, R, E):
    """rows: [팀id, 이름, 순위, 경기, 승, 무, 패, 득, 실, 득실, 승점, ...] → {팀id: (남은 경기, 강등 싸움, 걸린 것 없음)}"""
    rows = sorted(rows, key=lambda r: r[2])
    N = len(rows); TOT = 2 * (N - 1)
    if N < 10 or R >= N or E >= N:
        return {}
    pts = [r[10] for r in rows]
    dropP = pts[N - R]; eP = pts[E - 1]
    out = {}
    for i, r in enumerate(rows):
        rem = TOT - r[3]; p = r[10]; pos = i + 1
        danger = pos > N - R - 2 and p - dropP <= 4
        safe_nothing = (p - dropP > 3 * rem) and (p + 3 * rem < eP)
        top_lock = (p - pts[E] > 3 * rem) and pos > 1 and pts[0] - p > 3 * rem
        out[str(r[0])] = (rem, danger, safe_nothing or top_lock)
    return out


def run(ms):
    S = load(os.path.join(DATA, "standings.json"), {}) or {}
    now = dt.datetime.now(dt.timezone.utc)
    out = {}
    st = {c: status(((S.get(c) or {}).get("groups") or [{}])[0].get("rows") or [], *LG[c]) for c in LG if S.get(c)}
    for m in ms:
        c = m["comp"]
        if c not in st or m.get("done") or not (now - dt.timedelta(hours=3) < parse_utc(m["date"]) <= now + dt.timedelta(days=10)):
            continue
        h, a = st[c].get(str(m["h"]["id"])), st[c].get(str(m["a"]["id"]))
        if not h or not a:
            continue
        rem = min(h[0], a[0]); t, k = [], []
        if rem <= 8 and h[2] and a[2]:
            t.append("막판 · 두 팀 다 걸린 것 없음 → 골 늘어나는 쪽 (시험 2.5골 넘김 64% vs 배당 57%)"); k.append("both_nothing")
        if rem <= 5 and h[1] and a[1]:
            t.append("막판 · 두 팀 다 강등 싸움 → 골 줄어드는 쪽 (시험 2.5골 넘김 41% vs 배당 50%)"); k.append("both_danger")
        elif rem <= 5 and h[1] and not a[1]:
            t.append("막판 · 홈팀 강등 싸움 → 홈 쪽 (시험 홈 승 36% vs 배당 32%)"); k.append("home_danger")
        if t:
            out[m["id"]] = {"t": t, "k": k, "rem": rem}
    save(os.path.join(DATA, "motiv.json"), out, compact=True)
    print(f"시즌 막판 동기 표시 {len(out)}경기")
