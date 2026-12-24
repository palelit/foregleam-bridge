"""Example Foregleam bridge plugin: prints usage and quotas for a made-up tool with two accounts.

Copy this folder to ~/.weiming/plugins/my-tool and the bridge runs it within a minute.
Replace read_usage() and read_quotas() with code that reads your tool's own records.
"""
import json
import os
import time


def read_usage(since):
    """One line per model call. `since` (ISO 8601) is a hint: lines sent twice are counted once, by id."""
    return [{"id": "my-tool:session-1:message-1", "ts": time.time() - 600, "model": "claude-opus-5-5",
             "input": 1200, "output": 340, "cacheRead": 56000, "cacheWrite": 0}]


def read_quotas():
    """One line per limit. Leave `account` out for the main account."""
    now = time.time()
    week = {"label": "week", "kind": "window", "windowSeconds": 7 * 86400, "resetAt": now + 3 * 86400, "readAt": now}
    return [
        {**week, "id": "my-tool.week", "usedPercent": 40},
        {**week, "id": "my-tool.week", "usedPercent": 75, "account": "account-id-2", "accountName": "Work"},
    ]


for row in read_usage(os.environ.get("WEIMING_SINCE")):
    print(json.dumps({"type": "usage", "tool": "my-tool", "provider": "anthropic", **row}))
for row in read_quotas():
    print(json.dumps({"type": "quota", "tool": "my-tool", "provider": "anthropic", **row}))
