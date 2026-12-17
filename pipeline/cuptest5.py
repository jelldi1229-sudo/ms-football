"""컵대회: 추천 픽 배당 구간별 + '홈 기준 핸디 라인 −0.5·−1, 배당 1.7+' 조건 (12-18). cuptest2 행 사용."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cuptest2 as C

rows = C.rows; agg = C.agg
H = [r for r in rows if r["best"] <= 2]
REC = [r for r in H if (r["mkt"] == "승무패" or r["fin"] >= 0.65) and r["aligned"] >= 2]
print("\n\n===== 5차: 배당 =====")
print("컵 추천 기준 전체", agg(REC))
B = ((1.0, 1.3), (1.3, 1.4), (1.4, 1.55), (1.55, 1.7), (1.7, 1.85), (1.85, 2.0), (2.0, 9))
for lo, hi in B:
    print(f"  추천 {lo:.2f}~{hi:.2f}", agg([r for r in REC if lo <= r["od"] < hi]))
print("\n컵 첫 픽 전체 배당별")
for lo, hi in B:
    print(f"  전체 {lo:.2f}~{hi:.2f}", agg([r for r in rows if lo <= r["od"] < hi]))
print("\n1부 팀 있는 경기 배당별")
for lo, hi in B:
    print(f"  1부 {lo:.2f}~{hi:.2f}", agg([r for r in H if lo <= r["od"] < hi]))
hl = lambda r: r["mkt"] == "핸디" and r.get("line") in (-0.5, -0.75, -1, -1.0)
for lo in (1.6, 1.7, 1.8):
    print(f"\n[홈 기준 라인 −0.5·−1 핸디 첫 픽, 배당 {lo}+]")
    print("  컵 전체      ", agg([r for r in rows if hl(r) and r["od"] >= lo]))
    print("    홈 −0.5·−1 ", agg([r for r in rows if hl(r) and r["od"] >= lo and r["sel"] == "h"]))
    print("    원정 +0.5·+1", agg([r for r in rows if hl(r) and r["od"] >= lo and r["sel"] == "a"]))
    print("  1부 있음     ", agg([r for r in H if hl(r) and r["od"] >= lo]))
    print("  1부 없음     ", agg([r for r in rows if r["best"] >= 3 and hl(r) and r["od"] >= lo]))
print("\n[1부 있음 + 배당 1.7+ 메인 픽, 종류별]")
for k in ("승무패", "핸디", "언오버"):
    print(f"  {k}", agg([r for r in H if r["od"] >= 1.7 and r["mkt"] == k]))
print("  그림 2+ ", agg([r for r in H if r["od"] >= 1.7 and r["aligned"] >= 2]))
print("  최종 55%+", agg([r for r in H if r["od"] >= 1.7 and r["fin"] >= 0.55]))
