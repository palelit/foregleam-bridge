"""python -I tests/run_all.py [test_models]：跑全部（或一个文件的）不联网测试。"""
import os
import sys
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)

if __name__ == "__main__":
    pattern = (sys.argv[1] + ".py") if len(sys.argv) > 1 else "test_*.py"  # run_all.py test_models：只跑一个文件
    suite = unittest.defaultTestLoader.discover(os.path.join(TOOLS, "tests"), pattern=pattern, top_level_dir=TOOLS)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
