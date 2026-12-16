"""API-Football 라인업 시험: 오늘 사우디 경기 라인업이 지금 나와 있는지 (요청 2~3번)"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import apisports as A
d = A.get("/fixtures?date=2026-12-16&timezone=Asia/Seoul") or {}
print("남은 요청", d.get("_rem"), "오류", d.get("errors"))
for f in [x for x in d.get("response", []) if x["league"]["id"] == 307]:
    fx = f["fixture"]; t = f["teams"]
    print(fx["id"], fx["date"], t["home"]["name"], "-", t["away"]["name"], fx["status"]["short"])
    if "NEOM" in t["away"]["name"].upper() or "NEOM" in t["home"]["name"].upper():
        l = A.get("/fixtures/lineups?fixture=%d" % fx["id"]) or {}
        for x in l.get("response", []):
            print("  라인업", x["team"]["name"], x.get("formation"), [p["player"]["name"] for p in x.get("startXI", [])])
        if not l.get("response"): print("  라인업 아직 없음", l.get("errors"))
