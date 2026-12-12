"""전체 갱신: ESPN → 결장자(FotMob·FPL) → 레이팅 → 경기 분석·픽 고정 → 채점 → site/data.
저장소 루트에서: python3 pipeline/run.py"""
import os, sys, glob, datetime as dt, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MODEL, DATA, MAIN, load, save, now_kst, kst_date, parse_utc
import fetch_espn, injuries, build
import model as MD

t0 = time.time()
ms = fetch_espn.main()
now = dt.datetime.now(dt.timezone.utc)
up = [m for m in ms if m["comp"] in MAIN and not m["done"] and now - dt.timedelta(hours=1) <= parse_utc(m["date"]) <= now + dt.timedelta(days=3)]
print("결장자 수집", len(up), "경기")
try:
    absent = injuries.run(up)
except Exception as e:
    print("결장자 수집 실패(분석은 계속):", e)
    absent = (load(os.path.join(CACHE, "absences.json"), {}) or {}).get("teams", {})
R = MD.fit_ratings(ms, now)
print("레이팅 팀 수", len(R["att"]), "홈 이점", {k: round(v, 2) for k, v in R["hadv"].items()})
book = MD.Book(ms)
picks = build.run(ms, R, absent, book)
build.record(picks)
files = sorted(os.path.basename(f)[:-5] for f in glob.glob(os.path.join(DATA, "20*.json")))
save(os.path.join(DATA, "index.json"), {"dates": files, "today": kst_date(0), "updated": now_kst().strftime("%Y-%m-%d %H:%M"),
                                        "sources": {"absent": bool(absent)}})
print(f"완료 {time.time()-t0:.0f}초")
