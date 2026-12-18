"""outest 컵 버전 (cuptest2 행)"""
import os, sys
os.environ["OU_CUP"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import outest  # noqa
