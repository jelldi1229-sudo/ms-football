"""운 되돌림 시험을 FotMob 진짜 기대 득점(model/xg_hist.json)으로 (12-19)"""
import os, sys
os.environ["XGL_FM"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xgluck
xgluck.main()
