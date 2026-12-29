"""Align a single MaaPilot Copilot log to wall-clock samples, not game seconds."""
from datetime import datetime, timedelta
from pathlib import Path
import re
from .lint import kind

STAMP = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:[.,]\d+)?)\s+\w+\s*\]\s*(.*)")
FRAME = re.compile(r"^(\d{6})_(\d{1,6})$")
TYPES = {"switchspeed":"speedup", "useskill":"skill", "二倍速":"speedup", "子弹时间":"bullettime",
         "摆完挂机":"skilldaemon", "移动镜头":"movecamera", "重置全局计时器":"resetstopwatch"}


def parse_log(text, plan):
    steps, faults, notices = [], [], []
    start = end = completed = None
    cursor = 0
    actions = plan["actions"]
    for line in text.splitlines():
        m = STAMP.match(line)
        if not m:
            continue
        at = datetime.fromisoformat(m[1].replace(",", "."))
        msg = m[2].strip()
        if end and at < end:
            raise ValueError("日志时间倒退，请仅提供单局日志")
        end = at
        if msg == "Copilot Start":
            if start or steps:
                raise ValueError("检测到多局作战，请拆分日志")
            start = at
        if msg == "Copilot Completed":
            completed = at
        if any(key in msg for key in ("ScreencapFailed","Disconnected","Reconnect","ConnectionFailed")):
            faults.append(dict(at=at, message=msg))
        if not msg.startswith("CurrentSteps "):
            continue
        words = msg.split(maxsplit=2)
        op = TYPES.get(words[1].lower(), kind({"type":words[1]}))
        name = words[2].strip() if len(words)>2 else ""
        found = None
        for j in range(cursor, len(actions)):
            a = actions[j]
            typ = TYPES.get(kind(a),kind(a))
            if typ == op and (not name or not a.get("name") or name == a["name"]):
                found = j
                break
        if found is None or (found != cursor and any(kind(x)==op for x in actions[cursor:found])):
            notices.append(f"日志未可靠对齐 {msg}，不按同名后续动作推断。")
            found = None
        else:
            if found != cursor:
                notices.append(f"第 {cursor+1} 至 {found} 步无匹配日志。")
            cursor = found + 1
        steps.append(dict(at=at, step=None if found is None else found+1, type=op, name=name))
    if not steps and not faults:
        raise ValueError("未找到可识别的 MaaPilot 步骤或连接异常")
    for i, step in enumerate(steps):
        stop = steps[i+1]["at"] if i+1<len(steps) else completed
        step["end"] = stop
        step["wall_s"] = (stop-step["at"]).total_seconds() if stop else None
    return dict(steps=steps, faults=faults, notices=notices, completed=completed,
                start=start or (steps or faults)[0]["at"], end=end)


def align(rows, log, offset=0):
    """Frame filename timestamps are local clock readings without a date."""
    start = log["start"]
    previous = None
    offset = timedelta(seconds=offset)
    dated = []
    for i, raw in enumerate(rows):
        row = dict(raw)
        row.setdefault("index",i)
        file = row.get("file","")
        if file and (Path(file).name != file or "/" in file or "\\" in file or ":" in file
                     or Path(file).suffix.lower() not in (".jpg",".jpeg",".png")):
            raise ValueError("证据文件须为本地截图文件名")
        if row.get("timestamp"):
            at = datetime.fromisoformat(row["timestamp"])
            if at.tzinfo is not None:
                raise ValueError("timestamp 请使用与日志一致的本地时间")
        else:
            m = FRAME.fullmatch(Path(file).stem)
            if not m:
                raise ValueError("需提供 timestamp 或 HHMMSS_微秒.jpg")
            time = datetime.strptime(m[1]+m[2].ljust(6,"0"),"%H%M%S%f").time()
            at = datetime.combine(start.date(), time)
            at = min((at+timedelta(days=d) for d in (-1,0,1)), key=lambda t:abs((t-start).total_seconds()))
        row["at"] = at + offset
        dated.append(row)
    dated.sort(key=lambda f:f["at"])
    steps = log["steps"]
    n = -1
    for row in dated:
        if previous is not None and row["at"] == previous:
            raise ValueError("重复时间戳，请核实是否混入多局录像")
        previous = row["at"]
        while n+1<len(steps) and steps[n+1]["at"]<=row["at"]:
            n += 1
        active = n>=0 and (steps[n]["end"] is None or row["at"]<steps[n]["end"])
        row["step"] = steps[n]["step"] if active else None
        row["interval"] = n if active else None
    if dated and not any(start-timedelta(seconds=5)<=r["at"]<=log["end"]+timedelta(seconds=5) for r in dated):
        raise ValueError("录像与日志时间不重合，请核对局次和时间偏移")
    return dated
