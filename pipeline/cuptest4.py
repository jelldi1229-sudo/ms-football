"""컵 추천 기준(1부 팀 있음 + 승무패 또는 65%+)에서 그림 개수별 / 0~1개 빼기 (12-17)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cuptest2 as C

rows = C.rows; agg = C.agg
H = [r for r in rows if r["best"] <= 2]
BASE = [r for r in H if r["mkt"] == "승무패" or r["fin"] >= 0.65]
R = [r for r in H if r not in BASE]
print("\n\n===== 4차: 그림 개수 =====")
print("기준 전체", agg(BASE))
for a in range(6):
    print(f"  기준 · 그림 {a}개", agg([r for r in BASE if min(r['aligned'], 5) == a]))
print("기준 - 그림 0~1개 뺌", agg([r for r in BASE if r["aligned"] >= 2]))
print("기준 - 그림 0개 뺌  ", agg([r for r in BASE if r["aligned"] >= 1]))
print("기준 중 그림 0~1개  ", agg([r for r in BASE if r["aligned"] <= 1]))
for k in ("승무패", "핸디", "언오버"):
    print(f"  {k}: 0~1개 {agg([r for r in BASE if r['mkt'] == k and r['aligned'] <= 1])} | 2개+ {agg([r for r in BASE if r['mkt'] == k and r['aligned'] >= 2])}")
print("\n1부 있음 전체 그림별")
for a in range(6):
    print(f"  그림 {a}개", agg([r for r in H if min(r['aligned'], 5) == a]))
print("나머지(65% 미만 핸디·언오버) 그림 2개", agg([r for r in R if r["aligned"] == 2]))
print("나머지 그림 2개+ & 60%+", agg([r for r in R if r["aligned"] >= 2 and r["fin"] >= 0.6]))
