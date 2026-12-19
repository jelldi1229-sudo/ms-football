import os, runpy
os.environ["WT_CUP"] = "1"
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "wtest.py"), run_name="__main__")
