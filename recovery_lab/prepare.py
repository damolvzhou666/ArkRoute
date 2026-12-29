"""Build offline review inputs from local MAA, MaaPilot and level exports."""
from pathlib import Path
import json
from .atlas import atlas
from .audit_cli import read
from .experience import summarize
from .preflight import preflight
from .roster import inspect_roster
from .tactics import Field
from .lint import kind
from .preflight import location


def approaches(data,plan,units):
    """Group by final approach, never pool two lanes merely sharing a goal."""
    groups = {}
    if data["source"]!="level":
        return []
    for name,path in data["routes"].items():
        tail = tuple(path[-3:])
        flying = name in data["air_routes"]
        group = groups.setdefault((tail,flying),dict(tail=tail,air=flying,routes=[],blocks=[]))
        group["routes"].append(name)
    for group in groups.values():
        if group["air"]:
            continue
        for i,act in enumerate(plan["actions"],1):
            if kind(act)=="skilldaemon":
                break
            spec = units.get(act.get("name"),{})
            if (kind(act)=="deploy" and spec.get("block",0)>0
                    and location(act) in group["tail"][:-1]):
                group["blocks"].append(dict(step=i,name=act["name"],cell=location(act)))
    return list(groups.values())


def add_options(sub):
    p = sub.add_parser("prepare",help="读取本地关卡、干员快照和历史，生成战前报告")
    p.add_argument("plan",type=Path)
    p.add_argument("--maa",type=Path,required=True,help="包含 resource 的目录")
    p.add_argument("--pilot",type=Path,help="默认使用 MAA 目录下的 MaaPilot")
    p.add_argument("--box",type=Path,help="替代默认的 private/state/box.json")
    p.add_argument("--levels",type=Path,help="按 levelId 命名的关卡 JSON 目录")
    p.add_argument("--history",type=Path,help="递归汇总 diagnose.json")
    p.add_argument("--out",type=Path,required=True,help="新建目录，避免覆盖已有报告")


def resolve_board(root, stage):
    if not isinstance(stage,str) or not stage:
        raise ValueError("作业必须提供 stage_name")
    # Don't interpret identifiers from a third-party plan as glob or path syntax.
    matches = [p for p in root.glob("*.json") if p.name.lower().startswith(stage.lower()+"-")]
    valid = [b for b in map(read,matches) if b.get("stageId")==stage]
    if len(valid)!=1:
        raise ValueError(f"{stage} 无法唯一匹配 MAA 地图，请使用内部 stageId")
    return valid[0]


def build(plan,board,meta,level,roster,files=()):
    if board["stageId"]!=plan["stage_name"]:
        raise ValueError("地图与作业不同")
    if (meta and (meta.get("stageId")!=board["stageId"] or
            (meta.get("levelId") or "").lower()!=board["levelId"].lower())):
        raise ValueError("关卡表与地图不匹配")
    data = atlas(board,level,meta)
    for device in data["devices"]:
        device["name"] = roster.get("device_names",{}).get(device["id"],device["id"])
    data["approaches"] = approaches(data,plan,roster["units"])
    context = dict(stage=board["stageId"],units=roster["units"],**data["limits"])
    pre = preflight(plan,context,board)
    strategy = None
    if data["routes"]:
        strategy = dict(context, routes=data["routes"],air_routes=data["air_routes"],
                        spots=data["spots"],route_source=data["source"],zones={},objectives=[])
        Field(strategy,board)
    report = dict(atlas=data,roster={k:v for k,v in roster.items() if k!="units"},
                  preflight=pre,history=summarize(files,pre))
    return report,context,strategy


def execute(args):
    from .prepare_report import render
    root = args.maa/"resource"
    pilot = args.pilot or args.maa/"MaaPilot"
    plan = read(args.plan)
    board = resolve_board(root/"Arknights-Tile-Pos",plan["stage_name"])
    level = None
    if args.levels:
        if not args.levels.is_dir():
            raise ValueError("--levels 目录不存在")
        filename = Path(board["levelId"]).name.lower()+".json"
        src = args.levels/filename
        if src.is_file():
            level = read(src)
    if args.history and not args.history.is_dir():
        raise ValueError("--history 目录不存在")
    files = args.history.rglob("diagnose.json") if args.history else ()
    meta = read(pilot/"data/stage_table.json")["stages"].get(board["stageId"])
    roster = inspect_roster(plan,read(args.box or pilot/"private/state/box.json"),
            read(pilot/"data/character_table.json"),read(pilot/"data/skill_table.json"),
            read(root/"battle_data.json")["ranges"],level)
    report,context,strategy = build(plan,board,meta,level,roster,files)
    html = render(report,board)
    output = {"report":report,"context":context}
    if strategy:
        output["strategy"] = strategy
    args.out.mkdir(parents=True,exist_ok=False)
    for key,value in output.items():
        (args.out/(key+".json")).write_text(json.dumps(value,indent=2,ensure_ascii=False,
                                               allow_nan=False),encoding="utf-8")
    (args.out/"report.html").write_text(html,encoding="utf-8")
    data = report["atlas"]
    print(f"{data['code']} · {data['source']} · 路线 {len(data['routes'])}，"
          f"其中飞行 {len(data['air_routes'])} · 已读干员 {len(context['units'])} · "
          f"可用历史 {report['history']['included']} 局")
    for note in data["warnings"]+roster["warnings"]:
        print(note)
    print((args.out/"report.html").resolve())
