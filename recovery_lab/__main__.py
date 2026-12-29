import argparse
import json
from pathlib import Path
from .lint import check
from .audit_cli import add_options, execute
from . import tactical_cli, prepare


def main():
    parser=argparse.ArgumentParser(description="ArkRoute 作业检查与离线补位模拟")
    sub=parser.add_subparsers(dest="cmd",required=True)
    add_options(sub)
    tactical_cli.add_options(sub)
    prepare.add_options(sub)
    sub.add_parser("demo",help="用合成战况演示补位决策")
    lint=sub.add_parser("lint")
    lint.add_argument("plans",type=Path,nargs="+")
    replay=sub.add_parser("replay")
    replay.add_argument("--source",type=Path,required=True)
    replay.add_argument("--maps",type=Path,required=True)
    replay.add_argument("--config",type=Path,required=True)
    replay.add_argument("--audit",type=Path)
    replay.add_argument("--out",type=Path,default=Path("private/replay-v023"))
    args=parser.parse_args()
    if args.cmd in ("preflight","diagnose","calibrate","tactics","direct","prepare"):
        try:
            if args.cmd=="prepare":
                return prepare.execute(args)
            if args.cmd in ("tactics","direct"):
                return tactical_cli.execute(args)
            return execute(args)
        except (OSError,ValueError,KeyError,TypeError,IndexError,ImportError) as exc:
            parser.error(str(exc))
    if args.cmd=="demo":
        from .demo import simulate
        for event in simulate():
            print(json.dumps(event,ensure_ascii=False))
        return
    if args.cmd=="lint":
        for p in args.plans:
            print(json.dumps({"plan":p.name,"warnings":check(json.loads(p.read_text(encoding="utf-8-sig")))},ensure_ascii=False))
        return
    from .replay import run
    result=run(args.source,args.maps,args.config,args.audit,args.out)
    for n,c in result["cases"].items():
        print(n,c["status"],"windows",len(c["windows"]))
    errors=[(n,r) for n,rows in result["audit"].items() for r in rows if r["errors"]]
    print((args.out/"report.html").resolve())
    if errors:
        raise SystemExit(f"核验未通过 {errors}")


if __name__=="__main__":
    main()
