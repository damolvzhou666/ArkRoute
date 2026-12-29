"""Offline interfaces. Image dependencies are loaded only for screenshot input."""
import json
from html import escape
from pathlib import Path
from .diagnosis import diagnose
from .preflight import preflight
from .report import STYLE, link


def add_options(sub):
    cal=sub.add_parser("calibrate",help="将本地标注截图编译为数字模板")
    cal.add_argument("config",type=Path)
    cal.add_argument("--source",type=Path,required=True)
    cal.add_argument("--out",type=Path,required=True)
    pre=sub.add_parser("preflight",help="战前检查作业顺序、容量和时间条件")
    post=sub.add_parser("diagnose",help="对齐单局日志与截图或结构化录像")
    for p in (pre,post):
        p.add_argument("plan",type=Path)
        p.add_argument("--context",type=Path)
        p.add_argument("--slots",type=int)
        p.add_argument("--board",type=Path)
        p.add_argument("--out",type=Path,help="写入本地报告目录")
        p.add_argument("--json",action="store_true",help="打印完整 JSON")
    pre.add_argument("--strict",action="store_true",help="有高优先风险时返回 2")
    post.add_argument("--log",type=Path,required=True)
    frames=post.add_mutually_exclusive_group(required=True)
    frames.add_argument("--frames",type=Path,help="单局截图目录")
    frames.add_argument("--events",type=Path,help="逐帧 JSONL")
    post.add_argument("--images",type=Path,help="JSONL 对应的原图目录")
    post.add_argument("--profile",type=Path)
    post.add_argument("--total",type=int)
    post.add_argument("--mode",choices=["practice","live","unknown"],default="unknown")
    post.add_argument("--gap",type=float,default=5)
    post.add_argument("--offset",type=float,default=0)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def brief(r):
    if "issues" in r:
        lines=[f"战前检查 · {r['stage']} · {len(r['issues'])} 条提示"]
        lines.extend(r["assumptions"])
        for i in r["issues"][:5]:
            lines.append(f"#{i['step']} {i['code']}　{i['detail']}　{i['fix']}")
        return lines
    mode={"live":"正式","practice":"演习","unknown":"模式未知"}[r["mode"]]
    result={"victory":"胜利画面","failure":"失败画面","unknown":"结算待核对"}[r["result"]]
    lines=[f"{r['stage']} · {mode} · {result} · {r['samples']} 帧"]
    b=r["first_loss"]
    if b:
        p=b.get("progress")
        lines.append(f"首个失守证据　{b['at']:%H:%M:%S}　第 {b['frame']} 帧　"
                     + (f"进度 {p}　" if p is not None else "") + b["detail"])
    for i in r["findings"][:3]:
        lines.append(f"候选原因　{i['detail']} {i['fix']} 验证时{ i['verify'] }")
    lines.extend(r["notes"][:4])
    return lines


def render(r,folder,images):
    def e(value):
        return escape(str(value)) if value is not None else "—"
    def table(headers,rows):
        return ('<div class="scroll"><table><thead><tr>'+''.join(f'<th>{e(h)}</th>' for h in headers)
                +'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{e(c)}</td>' for c in row)
                  +'</tr>' for row in rows)+'</tbody></table></div>')
    lines=brief(r)
    html=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
          '<title>ArkRoute · 离线诊断</title><style>',STYLE,'</style><main><header><div class="tag">ARKROUTE / OFFLINE</div>',
          f'<h1>{e(lines[0])}</h1>',*(f'<p>{e(line)}</p>' for line in lines[1:]),'</header>']
    if "timeline" in r:
        html.append('<aside>步骤时间来自本地日志。间隔包含识别、执行和等待，不能等同于游戏时间。进入步骤不能证明动作成功。结算与脚本结束分开核对。</aside>')
        html.append('<section><h2>关键帧</h2>')
        for f in r["evidence"]:
            file=f.get("file","")
            path=images/file if images and file else None
            label=f'{f["at"]:%H:%M:%S} · #{f["index"]} · {file}'
            if path and path.is_file():
                url=escape(link(path.resolve(),folder.resolve()),quote=True)
                html.append(f'<details><summary>{e(label)}</summary><a href="{url}"><img loading="lazy" src="{url}" alt="关键帧"></a></details>')
            else:
                html.append(f'<p>{e(label)}</p>')
        html.append(table(["帧","步骤","进度","耐久","费用","空位","技力","画面"],
                          ([f.get(k) for k in ("index","step","progress","life","dp","slots","sp","status")] for f in r["evidence"])))
        html.append('</section><section><h2>日志时间线</h2>')
        html.append(table(["本地时间","步骤","动作","对象","现实间隔（秒）"],
                          ((s["at"].time(),s["step"],s["type"],s["name"],s["wall_s"]) for s in r["timeline"])))
        html.extend(f'<p>{e(x["at"])}　{e(x["message"])}</p>' for x in r["errors"])
        html.append('</section>')
    pre=r.get("preflight",r)
    html.append('<section><h2>作业风险</h2>')
    html.extend(f'<p>{e(line)}</p>' for line in pre["assumptions"])
    html.append(table(["步骤","类型","待核实事项","建议"],
                      ((i["step"],i["code"],i["detail"],i["fix"]) for i in pre["issues"])))
    html.append('</section></main></html>')
    return ''.join(html)


def execute(args):
    if args.cmd=="calibrate":
        from .screen import calibrate
        calibrate(args.config,args.source,args.out)
        print(args.out.resolve())
        return
    ctx=read(args.context) if args.context else {}
    if args.slots is not None:
        ctx["slots"]=args.slots
    plan=read(args.plan)
    board=read(args.board) if args.board else None
    images=None
    if args.cmd=="preflight":
        result=preflight(plan,ctx,board)
    else:
        images=args.frames or args.images
        if args.frames:
            if not args.profile or not args.total:
                raise ValueError("截图诊断需要 --profile 和 --total")
            from .screen import scan_directory
            rows=scan_directory(args.frames,args.profile,args.total)
        else:
            rows=[json.loads(line) for line in args.events.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
            if not rows:
                raise ValueError("逐帧记录为空")
        result=diagnose(plan,args.log.read_text(encoding="utf-8-sig"),rows,ctx,args.mode,args.offset,args.gap,board)
    payload=json.dumps(result,ensure_ascii=False,indent=2,default=lambda t:t.isoformat())
    if args.out:
        args.out.mkdir(parents=True,exist_ok=True)
        target=args.out/args.cmd
        target.with_suffix(".json").write_text(payload,encoding="utf-8")
        target.with_suffix(".html").write_text(render(result,args.out,images),encoding="utf-8")
    print(payload if args.json else "\n".join(brief(result)))
    if args.out and not args.json:
        print(target.with_suffix(".html").resolve())
    if args.cmd=="preflight" and args.strict and any(i["severity"]=="high" for i in result["issues"]):
        raise SystemExit(2)
