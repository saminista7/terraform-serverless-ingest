#!/usr/bin/env python3
"""Fail if a second terraform plan wants to change anything.

Reads the JSON form of a saved plan. One difference is allowed, because it comes from
the emulator and not from the code: LocalStack does not store tags on CloudWatch alarms,
so Terraform always wants to put them back. Anything else is real drift and fails the build.
"""

import json
import sys

KNOWN_EMULATOR_GAPS = {
    "aws_cloudwatch_metric_alarm": {"tags", "tags_all"},
}

plan = json.load(open(sys.argv[1], encoding="utf-8"))
unexpected, tolerated = [], []

for rc in plan.get("resource_changes", []):
    actions = rc["change"]["actions"]
    if actions in (["no-op"], ["read"]):
        continue
    before, after = rc["change"].get("before") or {}, rc["change"].get("after") or {}
    changed = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
    allowed = KNOWN_EMULATOR_GAPS.get(rc["type"], set())
    if actions == ["update"] and changed and changed <= allowed:
        tolerated.append(rc["address"])
    else:
        unexpected.append(f'{rc["address"]}: {"/".join(actions)} {sorted(changed)}')

if tolerated:
    print(f"ignored {len(tolerated)} alarm tag differences (LocalStack does not store alarm tags)")
if unexpected:
    print("unexpected changes on a second plan:")
    for line in unexpected:
        print("  -", line)
    sys.exit(1)
print("no drift: a second plan changes nothing")
