"""전체 갱신: ESPN → 결장자(FotMob·FPL) → 레이팅 → 경기 분석·픽 고정 → 채점 → site/data.
저장소 루트에서: python3 pipeline/run.py"""
import os, sys, glob, datetime as dt, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MODEL, DATA, MAIN, CUPS, load, save, now_kst, kst_date, parse_utc
import fetch_espn, injuries, build
import model as MD

t0 = time.time()
ms = fetch_espn.main()
now = dt.datetime.now(dt.timezone.utc)
up = [m for m in ms if m["comp"] in MAIN and not m["done"] and now - dt.timedelta(hours=1) <= parse_utc(m["date"]) <= now + dt.timedelta(days=3)]
# 컵대회는 라인업 확인용으로 킥오프 3시간 안 경기만 FotMob에서 봄 (결장 정보는 리그만)
up += [m for m in ms if m["comp"] in CUPS and not m["done"] and now - dt.timedelta(hours=1) <= parse_utc(m["date"]) <= now + dt.timedelta(hours=3)]
print("결장자 수집", len(up), "경기")
# 라인업 시간대(분석 경기 킥오프 100분 안)엔 오래 걸리는 시험용 자료 모으기(감독·기대 득점, 약 4분)를 건너뜀 → 갱신 1~2분
LU_HOT = any((m["comp"] in MAIN or m["comp"] in CUPS) and not m["done"] and now < parse_utc(m["date"]) <= now + dt.timedelta(minutes=100) for m in ms)
if LU_HOT:
    print("라인업 시간대 → 감독·기대 득점 기록 모으기 건너뜀")
try:
    absent = injuries.run(up)
except Exception as e:
    print("결장자 수집 실패(분석은 계속):", e)
    absent = (load(os.path.join(CACHE, "absences.json"), {}) or {}).get("teams", {})
# 12-19 예상 라인업 교차 확인용 다른 출처 (Sportsgambler·Sports Mole·RotoWire)
# 다른 출처가 멈춰도 갱신이 막히지 않게 따로 돌리고 최대 120초(라인업 시간대 60초)만 기다림
import threading, time as _t
def _xs():
    try:
        import xsrc
        xsrc.BUDGET = 40 if LU_HOT else 90
        xsrc.run([m for m in ms if m["comp"] in MAIN or m["comp"] in CUPS], now)
    except Exception as e:
        print("다른 출처 예상 라인업 실패(계속):", repr(e)[:200])
_t0 = _t.time(); _th = threading.Thread(target=_xs, daemon=True); _th.start(); _th.join(60 if LU_HOT else 120)
if _th.is_alive():
    import xsrc as _xm; _xm.STOP = True; _th.join(15)
print(f"다른 출처 예상 라인업 {'시간 초과(지난 자료로 계속)' if _th.is_alive() else '끝'} {int(_t.time()-_t0)}초", flush=True)
# 픽이 있었던 끝난 경기(최근 4일)의 기대득점 — 억까 판단용
try:
    _pk = load(os.path.join(MODEL, "picks.json"), {}) or {}
    _done = [m for m in ms if m["id"] in _pk and m["done"] and m.get("hs") is not None
             and now - dt.timedelta(days=4) <= parse_utc(m["date"]) <= now]
    injuries.fotmob_xg(_done)
except Exception as e:
    print("xG 수집 실패(계속):", e)
# 감독 기록 모으기 (시험용, 모델에는 아직 안 씀)
try:
    import coaches
    if not LU_HOT: coaches.run(ms)
except Exception as e:
    print("감독 기록 실패(계속):", e)
# 리그 순위표 (ESPN)
try:
    import standings
    standings.run()
except Exception as e:
    print("순위표 실패(계속):", e)
# 시즌 막판 동기 (순위표 → 주의 표시, site/data/motiv.json)
try:
    import motiv
    motiv.run(ms)
except Exception as e:
    print("막판 동기 실패(계속):", e)
# 경기장 날씨 예보 → 강풍·폭우 주의 (화면 표시만, site/data/wx.json)
try:
    import weather
    weather.run(ms, budget=15 if LU_HOT else 40)
except Exception as e:
    print("날씨 예보 실패(계속):", e)
# 끝난 경기 전반 점수 모으기 (model/ht_hist.json, 전반 끝 기준 표용)
try:
    import json as _js
    _hp = os.path.join(MODEL, "ht_hist.json")
    _H = load(_hp, {}) or {}
    _n0 = len(_H)
    for _m in ms:
        if _m.get("done") and _m["id"] not in _H and _m["comp"] in MAIN and now - parse_utc(_m["date"]) < dt.timedelta(days=3):
            _s = MD.summ(_m["id"]) or {}
            if _s.get("ht"):
                _H[_m["id"]] = _s["ht"]
    if len(_H) != _n0:
        with open(_hp, "w") as _f:
            _js.dump(_H, _f, separators=(",", ":"))
    print("   전반 점수 기록:", len(_H), "(새로", len(_H) - _n0, ")")
    # 같은 전반 점수가 최종 어떻게 끝났나 (전체·리그별) → 사이트 '전반 끝 기준' 카드
    _st = {"all": {}, "comp": {}}
    for _m in ms:
        _h = _H.get(_m["id"])
        if not _h or not _m.get("done") or _m.get("hs") is None:
            continue
        _k = f"{_h[0]}-{_h[1]}"
        for _T in (_st["all"], _st["comp"].setdefault(_m["comp"], {})):
            _v = _T.setdefault(_k, [0, 0, 0, 0, 0])
            _v[0] += 1; _v[1] += _m["hs"] > _m["as"]; _v[2] += _m["hs"] == _m["as"]; _v[3] += _m["hs"] < _m["as"]; _v[4] += _m["hs"] + _m["as"] > 2.5
    _st["f2"] = 0.557   # 후반 골 비율 (6,928경기)
    save(os.path.join(DATA, "htstats.json"), _st, compact=True)
except Exception as e:
    print("전반 점수 기록 실패(계속):", e)
# 지난 경기 기대 득점 모으기 (시험용, 모델에는 아직 안 씀)
try:
    import xghist
    if not LU_HOT: xghist.run(ms)
except Exception as e:
    print("기대 득점 기록 실패(계속):", e)
# 눈여겨볼 기록 (참고용)
try:
    import player_ko
    player_ko.run()
except Exception as e:
    print("선수 한글 이름 실패(계속):", e)
try:
    import notes
    notes.run(ms, up)
except Exception as e:
    print("눈여겨볼 기록 실패(계속):", e)
# API-Football: 3way 핸디 배당 확인 (12시간에 한 번)
try:
    import apisports
    apisports.fetch_eh(ms)
except Exception as e:
    print("API-Football 확인 실패(계속):", e)
R = MD.fit_ratings(ms, now)
print("레이팅 팀 수", len(R["att"]), "홈 이점", {k: round(v, 2) for k, v in R["hadv"].items()})
book = MD.Book(ms)
picks = build.run(ms, R, absent, book)
# 12-19 마핸 가능 검증 카드 (화면 표시만, site/data/mh.json)
try:
    import mhcheck
    mhcheck.run(ms, now)
except Exception as e:
    print("마핸 검증 카드 실패(계속):", repr(e)[:200])
# 12-19 분석 흐름 판단 (경기 분석 → 배당 → 걸 형태, 화면 표시, site/data/judge.json)
try:
    import judge
    judge.run(ms, now)
except Exception as e:
    print("분석 흐름 판단 실패(계속):", repr(e)[:200])
build.record(picks)
try:
    st = MD.FM_STAT
    if st:
        print(f"   FotMob 자리 맞춤 {len(st)}팀 | 직전 경기와 같은 쪽 우세 {sum(1 for x in st if x[0] > x[1])}, 뒤집은 쪽 우세 {sum(1 for x in st if x[1] > x[0])}, 같음 {sum(1 for x in st if x[0] == x[1])} | 자리표 {sorted(set(x[3] for x in st))[:12]}")
except Exception as e:
    print("FotMob 자리 기록 실패(계속):", e)
files = sorted(os.path.basename(f)[:-5] for f in glob.glob(os.path.join(DATA, "20*.json")))
save(os.path.join(DATA, "index.json"), {"dates": files, "today": kst_date(0), "updated": now_kst().strftime("%Y-%m-%d %H:%M"),
                                        "sources": {"absent": bool(absent)}})
print(f"완료 {time.time()-t0:.0f}초")
