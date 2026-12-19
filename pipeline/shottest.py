"""슈팅 기록 모으기 확인용 (run-test 에 shottest): 20초만 받아 보고 몇 개 출력"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import shothist as SH
ms = load(os.path.join(CACHE, "matches.json"), []) or []
X = SH.run(ms, budget=20)
for k in list(X)[:6]:
    print(k, X[k])
