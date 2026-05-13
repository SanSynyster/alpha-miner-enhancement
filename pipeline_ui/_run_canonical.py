import os
import sys


def run(relative_script_path):
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    script_path = os.path.join(project_root, relative_script_path)
    os.chdir(project_root)
    os.execv(sys.executable, [sys.executable, script_path, *sys.argv[1:]])
