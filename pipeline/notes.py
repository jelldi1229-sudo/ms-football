"""눈여겨볼 기록: 곧 열리는 경기 두 팀의 최근 기록 중 눈에 띄는 것을 뽑아 site/data/notes.json 에 저장.
참고용(모델에는 안 씀). 예) 벤피카, 최근 홈 9경기 중 8경기 승리 / 5연승 / 상대 전적 6경기 중 5승"""
import os, math, datetime as dt
from common import DATA, MAIN, COMP_KO, save, parse_utc, now_kst
import model as MD

# 종류: (이름, 팀 기준 결과 → 참/거짓, 리그 평균 비율)
KINDS = [
    ("승", lambda gf, ga: gf > ga, 0.40, "승리"),
    ("패", lambda gf, ga: gf < ga, 0.32, "패배"),
    ("무패", lambda gf, ga: gf >= ga, 0.68, "무패"),
    ("무승", lambda gf, ga: gf <= ga, 0.60, "무승"),
    ("오버", lambda gf, ga: gf + ga >= 3, 0.52, "2.5 오버"),
    ("언더", lambda gf, ga: gf + ga <= 2, 0.48, "2.5 언더"),
    ("양팀득점", lambda gf, ga: gf > 0 and ga > 0, 0.52, "양팀 득점"),
]


def lb(k, n, z=1.28):
    """윌슨 하한(대략 90%): 표본이 적으면 깎아서 '정말 눈에 띄는지' 봄"""
    if not n:
        return 0
    p = k / n
    d = 1 + z * z / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / d


def hist(ms, tid, before, side=None):
    out = []
    for m in ms:
        if not m.get("done") or m.get("hs") is None or parse_utc(m["date"]) >= before:
            continue
        if m["h"]["id"] == tid and side in (None, "h"):
            out.append((m["date"], m["hs"], m["as"], m["a"]["id"]))
        elif m["a"]["id"] == tid and side in (None, "a"):
            out.append((m["date"], m["as"], m["hs"], m["h"]["id"]))
    out.sort(reverse=True)
    return out


def best(rows, fn, base):
    """최근 N경기(8~30) 중 가장 눈에 띄는 N"""
    top = None
    for n in range(8, min(30, len(rows)) + 1):
        k = sum(1 for r in rows[:n] if fn(r[1], r[2]))
        if k / n < 0.75:
            continue
        s = lb(k, n) - base
        if top is None or s > top[0]:
            top = (s, k, n)
    return top


def streak(rows, fn):
    n = 0
    for r in rows:
        if not fn(r[1], r[2]):
            break
        n += 1
    return n


def run(ms, up):
    now = dt.datetime.now(dt.timezone.utc)
    items = []
    for m in up:
        if m["comp"] not in MAIN or m["done"]:
            continue
        k = parse_utc(m["date"])
        if not (now - dt.timedelta(minutes=10) <= k <= now + dt.timedelta(hours=48)):
            continue
        hk, ak = MD.tko(m["h"]), MD.tko(m["a"])
        base = {"eid": m["id"], "kick": m["date"], "comp": m["comp"], "compKo": COMP_KO.get(m["comp"], m["comp"]), "h": hk, "a": ak}
        cand = []
        for t, tk, side, sk in ((m["h"], hk, "h", "홈"), (m["a"], ak, "a", "원정")):
            allr = hist(ms, t["id"], k)
            vr = hist(ms, t["id"], k, side)
            for name, fn, b, word in KINDS:
                for rows, scope in ((allr, ""), (vr, sk + " ")):
                    r = best(rows, fn, b)
                    if r and r[0] > 0.12:
                        cand.append((r[0], dict(base, team=tk, tid=t["id"], logo=t.get("logo"), kind=name, k=r[1], n=r[2],
                                                text=f"{tk}, 최근 {scope}{r[2]}경기 중 {r[1]}경기 {word}")))
                st = streak(allr, fn)
                if name in ("승", "패") and st >= 4 or name in ("무패", "무승") and st >= 8:
                    cand.append((0.1 + st * 0.04, dict(base, team=tk, tid=t["id"], logo=t.get("logo"), kind=name, k=st, n=st,
                                                     text=f"{tk}, 최근 {st}경기 연속 {word}")))
        # 상대 전적
        h2h = [r for r in hist(ms, m["h"]["id"], k) if r[3] == m["a"]["id"]][:10]
        if len(h2h) >= 5:
            for tk, t, who in ((hk, m["h"], 1), (ak, m["a"], -1)):
                w = sum(1 for r in h2h if (r[1] - r[2]) * who > 0)
                if w / len(h2h) >= 0.7:
                    cand.append((lb(w, len(h2h)) - 0.3, dict(base, team=tk, tid=t["id"], logo=t.get("logo"), kind="승", k=w, n=len(h2h),
                                                              text=f"{tk}, 상대 전적 최근 {len(h2h)}경기 중 {w}경기 승리")))
        cand.sort(key=lambda x: -x[0])
        seen = set()
        for s, it in cand:
            key = (it["team"], it["kind"])
            if key in seen:
                continue
            seen.add(key)
            it["s"] = round(s, 3)
            items.append(it)
            if sum(1 for x in items if x["eid"] == m["id"]) >= 3:
                break
    items.sort(key=lambda x: -x["s"])
    save(os.path.join(DATA, "notes.json"), {"at": now_kst().strftime("%Y-%m-%d %H:%M"), "items": items[:40]})
    print("눈여겨볼 기록", len(items), "개")
