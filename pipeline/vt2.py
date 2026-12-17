"""valtest 후속: '핸디 −0.5/−1'은 홈 기준 라인이었음 → 홈 −0.5/−1 픽과 원정 +0.5/+1 픽을 나눠 봄 (12-18)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import valtest as V
M = [c for c in V.C if c["main"] and c["comp"] != "aus.1" and c["mkt"] == "핸디"]
for lo in (1.6, 1.7, 1.8):
    S = [c for c in M if c["od"] >= lo]
    hl = lambda c: c["line"] in (-0.5, -0.75, -1, -1.0)
    print(f"\n=== 배당 {lo}+ 메인 핸디 픽")
    print("  홈 기준 −0.5·−1 전체 ", V.agg([c for c in S if hl(c)]))
    print("    홈 팀 −0.5·−1 픽     ", V.agg([c for c in S if hl(c) and c["sel"] == "h"]))
    print("    원정 팀 +0.5·+1 픽   ", V.agg([c for c in S if hl(c) and c["sel"] == "a"]))
    print("  원정 팀 −0.5·−1 픽     ", V.agg([c for c in S if c["line"] in (0.5, 0.75, 1, 1.0) and c["sel"] == "a"]))
    print("  홈 팀 +0.5·+1 픽       ", V.agg([c for c in S if c["line"] in (0.5, 0.75, 1, 1.0) and c["sel"] == "h"]))
    print("  픽 팀 −0.5·−1 (홈·원정)", V.agg([c for c in S if (c["sel"] == "h" and hl(c)) or (c["sel"] == "a" and c["line"] in (0.5, 0.75, 1, 1.0))]))
    print("  픽 팀 +0.5·+1 (홈·원정)", V.agg([c for c in S if (c["sel"] == "a" and hl(c)) or (c["sel"] == "h" and c["line"] in (0.5, 0.75, 1, 1.0))]))
    print("  (챔피언십 빼고) 홈 기준 −0.5·−1", V.agg([c for c in S if hl(c) and c["comp"] != "eng.2"]))
