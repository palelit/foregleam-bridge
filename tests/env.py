"""测试环境：所有数据目录都指到临时文件夹，不碰本机真实的记录、账本和配置。必须在导入 weiming_bridge 之前导入。"""
import atexit
import os
import shutil
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

ROOT = tempfile.mkdtemp(prefix="weiming-test-")
atexit.register(shutil.rmtree, ROOT, True)
PATHS = {
    "WEIMING_HOME": os.path.join(ROOT, "home"),
    "WEIMING_BRIDGE_CONFIG": os.path.join(ROOT, "bridge.json"),
    "CLAUDE_CONFIG_DIR": os.path.join(ROOT, "claude"),
    "CODEX_HOME": os.path.join(ROOT, "codex"),
    "WEIMING_AGY_HOME": os.path.join(ROOT, "agy"),
    "WEIMING_ORCA_FILE": os.path.join(ROOT, "orca", "orca-usage-readings.json"),
    "WEIMING_HERDR_USAGE_FILE": os.path.join(ROOT, "herdr-usage", "usage.json"),
    "WEIMING_HERDR_LEDGER": os.path.join(ROOT, "herdr-quota", "ledger.sqlite"),
    "WEIMING_OPENCODE_HOME": os.path.join(ROOT, "opencode"),
    "WEIMING_AGY_BIN": os.path.join(ROOT, "no-agy"),  # 测试不启动本机真的 agy
    "WEIMING_MUSE_SESSIONS": os.path.join(ROOT, "muse", "sessions"),
}
os.environ.update(PATHS)
os.environ.pop("HERDR_QUOTA_AGY_HOME", None)
os.environ["WEIMING_HOST_LANG"] = "zh"  # 测试里的提示文字按中文断言，不看本机系统语言


def reset():
    """清空所有数据目录和配置（每个用例开始时调用）。"""
    for key, path in PATHS.items():
        if key == "WEIMING_BRIDGE_CONFIG":
            if os.path.exists(path):
                os.remove(path)
        elif key in ("WEIMING_ORCA_FILE", "WEIMING_HERDR_USAGE_FILE", "WEIMING_HERDR_LEDGER"):
            shutil.rmtree(os.path.dirname(path), ignore_errors=True)
        else:
            shutil.rmtree(path, ignore_errors=True)
