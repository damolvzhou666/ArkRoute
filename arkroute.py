"""Offline-first, single-writer route planner. Never starts a battle."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def current(route, events):
    index, failed = 0, []
    for event in events:
        if index >= len(route) or event["stage"] != route[index]["stage"]:
            raise ValueError("记录和路线不一致")
        node = route[index]
        stars = event["stars"]
        if type(stars) is not int or not 0 <= stars <= 3:
            raise ValueError("只接受明确结算的 0–3 星，未知结果请勿记录")
        plan = str(event["plan"])
        if not re.fullmatch("[1-9][0-9]*", plan) or plan in failed:
            raise ValueError("作业编号无效或已失败")
        goal = node.get("stars", 2)
        if type(goal) is not int or goal not in (2, 3):
            raise ValueError("目标只能是 2 或 3 星")
        if stars >= goal:
            if index + 1 < len(route) and event.get("unlocked") != route[index+1]["stage"]:
                raise ValueError("请先核实下一关解锁，勿重复开战")
            index += 1
            failed = []
        else:
            if event.get("unlocked") or not str(event.get("reason") or "").strip():
                raise ValueError("未达目标时须记录原因，不能跳关")
            failed.append(plan)
    if index == len(route):
        return {"action": "done"}
    return {"action": "review" if len(failed) >= 2 else "find",
            "stage": route[index]["stage"], "excluded": failed}


def candidates(state, response):
    data = response.get("data", response)
    if (response.get("ok") is False or data.get("stage") != state["stage"]
            or not data.get("stage_id") or data.get("raid") is not False):
        raise ValueError("无法核实普通关卡或查询失败")
    result, checks = [], []
    seen = set(state["excluded"])
    for item in data["plans"]:
        sid = (item.get("stage") or "").rsplit("/", 1)[-1].removeprefix("level_")
        pid = str(item.get("id"))
        if sid != data["stage_id"] or not re.fullmatch("[1-9][0-9]*", pid) or pid in seen:
            continue
        if (item.get("all_owned") is not True
                or not (item.get("opers") or item.get("groups"))):
            continue
        seen.add(pid)
        if item.get("meets") is True:
            result.append(pid)
        elif item.get("meets") is None and item.get("unchecked"):
            checks.append({"id": pid, "verify": item["unchecked"]})
    return result, checks[:3]


def inspect_plan(plan):
    actions = plan["actions"]
    kinds = [str(a.get("type", "Deploy")).lower() for a in actions]
    return {"stage_id": plan["stage_name"], "actions": len(actions),
            "manual_skills": kinds.count("skill"), "bullet_time": kinds.count("bullettime"),
            "cost_changes": sum(bool(a.get("cost_changes")) for a in actions),
            "kill_triggers": sorted({a["kills"] for a in actions if a.get("kills")})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", default="route.json")
    parser.add_argument("--log", default="private/history.json")
    parser.add_argument("--exe", default="maapilot")
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("status")
    commands.add_parser("find").add_argument("--file")
    commands.add_parser("inspect").add_argument("file")
    record = commands.add_parser("record")
    record.add_argument("stage")
    record.add_argument("plan")
    record.add_argument("stars", type=int)
    record.add_argument("--unlocked")
    record.add_argument("--reason")
    args = parser.parse_args()
    if args.cmd == "inspect":
        return inspect_plan(read(args.file))
    route = read(args.route)
    if not route or any(not re.fullmatch(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+", n["stage"]) for n in route):
        raise ValueError("请检查关卡编号")
    path = Path(args.log)
    history = read(path) if path.exists() else {"route": route, "events": []}
    if route != history["route"]:
        raise ValueError("路线已更改，请指定另一份 --log")
    events = history["events"]
    state = current(route, events)
    if args.cmd == "record":
        events.append({k: vars(args)[k] for k in ("stage","plan","stars","unlocked","reason")})
        state = current(route, events)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp.json")
        temp.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)
    if args.cmd == "find" and state["action"] == "find":
        if args.file:
            data = read(args.file)
        else:
            raw = subprocess.check_output([args.exe, "copilot", "find", state["stage"]],
                                          timeout=120, encoding="utf-8",
                                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            data = json.loads(raw)
        ids, checks = candidates(state, data)
        state.update(action="preview" if ids else "review", candidates=ids, checks=checks)
        if ids:
            state["preview"] = [args.exe, "maa", "copilot", "prts://" + ids[0], "--formation"]
    return state


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (ValueError, TypeError, AttributeError, KeyError, OSError, subprocess.SubprocessError) as err:
        sys.exit(f"ArkRoute: {err}")
