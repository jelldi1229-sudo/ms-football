import os, runpy
os.environ["PART"] = "2"
runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "coachnew.py"), run_name="__main__")
