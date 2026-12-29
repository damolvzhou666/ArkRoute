"""Commands for offline tactical review and per-frame shadow decisions."""
import json
from pathlib import Path
import sys
from .audit_cli import read
from .director import Director
from .tactics import Field, advise


def add_options(sub):
    tactics=sub.add_parser("tactics",help="对照路线、干员能力与预警区生成调整建议")
    tactics.add_argument("plan",type=Path)
    tactics.add_argument("--diagnosis",type=Path)
    tactics.add_argument("--decisions",type=Path,help="同一局截图回放生成的建议 NDJSON")
    tactics.add_argument("--json",action="store_true")
    direct=sub.add_parser("direct",help="从逐帧数据流或截图产生实时建议，不连接设备")
    src=direct.add_mutually_exclusive_group(required=True)
    src.add_argument("--events",help="NDJSON 路径，- 表示实时标准输入")
    src.add_argument("--frames",type=Path)
    direct.add_argument("--profile",type=Path)
    direct.add_argument("--follow",action="store_true",help="只观察启动后新到的截图")
    direct.add_argument("--warnings",action="store_true",help="在标准错误流单独显示首帧预警")
    direct.add_argument("--idle",type=float,default=30)
    for p in (direct,tactics):
        p.add_argument("--strategy",type=Path,required=True)
        p.add_argument("--board",type=Path)
        p.add_argument("--battle-data",type=Path)
        p.add_argument("--out",type=Path,help="独立报告文件")


def inputs(args,field):
    if args.frames:
        if not args.profile:
            raise ValueError("--frames 需要 --profile")
        from .watch import Observer, images
        observer=Observer(field,args.profile,args.strategy.parent)
        for f,t in images(args.frames,args.follow,args.idle):
            yield observer.scan(f,t)
    else:
        if args.follow:
            raise ValueError("实时逐帧输入请用 --events -，--follow 仅用于截图")
        stream=sys.stdin if args.events=="-" else Path(args.events).open(encoding="utf-8-sig")
        try:
            for line in stream:
                if line.strip():
                    row=json.loads(line)
                    if not isinstance(row,dict):
                        raise ValueError("每行须为一帧 JSON 对象")
                    yield row
        finally:
            if stream is not sys.stdin:
                stream.close()


def execute(args):
    field=Field(read(args.strategy),read(args.board) if args.board else None,
                read(args.battle_data) if args.battle_data else None)
    if args.out:
        files=[args.strategy,args.board,args.battle_data,getattr(args,"profile",None),
               getattr(args,"plan",None),getattr(args,"diagnosis",None),getattr(args,"decisions",None)]
        if getattr(args,"events",None) and args.events!="-":
            files.append(Path(args.events))
        if any(x and x.resolve()==args.out.resolve() for x in files):
            raise ValueError("输出不得覆盖输入")
        args.out.parent.mkdir(parents=True,exist_ok=True)
    if args.cmd=="tactics":
        decisions=([json.loads(s) for s in args.decisions.read_text(encoding="utf-8-sig").splitlines()
                    if s.strip()] if args.decisions else [])
        result=advise(field,read(args.plan),read(args.diagnosis) if args.diagnosis else None,decisions)
        payload=json.dumps(result,ensure_ascii=False,indent=2)
        if args.out:
            args.out.write_text(payload,encoding="utf-8")
        if args.json:
            print(payload)
        else:
            print(result["stage"],result["limits"])
            for note in result["notes"]:
                print(f"• {note['reason']} {note['change']} {note['verify']}")
        return
    director=Director(field)
    count=valid=0
    sink=args.out.open("w",encoding="utf-8") if args.out else None
    try:
        for row in inputs(args,field):
            count+=1
            valid+=row.get("status")=="ok"
            decision=director.step(row)
            if args.warnings and director.warning:
                print(json.dumps(director.warning,ensure_ascii=False),file=sys.stderr,flush=True)
            if decision:
                line=json.dumps(dict(decision,mode="shadow"),ensure_ascii=False)
                print(line,flush=True)
                if sink:
                    print(line,file=sink,flush=True)
            if director.ended:
                break
    finally:
        if sink:
            sink.close()
    print(f"只读观察 {count} 帧，正常画面 {valid} 帧，输出 {director.serial} 条建议。",file=sys.stderr)
