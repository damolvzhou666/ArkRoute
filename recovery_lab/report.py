"""Local HTML with links to existing evidence. No scripts or remote assets."""
from html import escape
from pathlib import Path
from urllib.parse import quote
import os
from . import __version__

STYLE = """
*{box-sizing:border-box}body{margin:0;background:#101820;color:#e6edf0;font:15px/1.7 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:1100px;padding:40px 24px 70px;margin:auto}h1,h2{line-height:1.3;margin:10px 0}
h1{font-size:clamp(26px,5vw,42px)}h2{font-size:24px}small,p{color:#b6c6ce}b,a,summary{color:#75ddcc}
header,section{border-top:1px solid #39515d;padding:24px 0}header{border-top:4px solid #75ddcc}
section{margin-top:12px}.tag{font:600 13px ui-monospace,monospace;letter-spacing:1.2px;color:#75ddcc}
aside{padding:14px 18px;border-left:3px solid #ebbf7b;background:#252c31;color:#f7d69e}
nav{display:flex;gap:12px;flex-wrap:wrap}nav a{border:1px solid #48606a;border-radius:4px;padding:5px 12px;text-decoration:none}
table{width:100%;border-collapse:collapse;text-align:left;font-variant-numeric:tabular-nums}
th,td{padding:12px 10px;vertical-align:top;border-bottom:1px solid #314451}th{font-size:13px;color:#b6c6ce}
td:first-child{white-space:nowrap}summary{cursor:pointer}details{margin-top:16px}details p{margin:5px 0}
.scroll{overflow:auto}img{width:100%;max-width:800px;display:block;margin-top:12px}
.metrics{display:flex;flex-wrap:wrap;gap:22px;margin:22px 0}.metrics span{min-width:110px}
.metrics strong{display:block;font-size:26px;color:#fff}small{font-size:13px}
"""


def link(path,output):
    try:
        return quote(Path(os.path.relpath(path,output)).as_posix(),safe="/.")
    except ValueError:
        return path.resolve().as_uri()


def render(summary,source,output):
    cases=summary["cases"]
    total=sum(c["size"] for c in cases.values())
    ok=sum(c["status"].get("ok",0) for c in cases.values())
    checks=[r for group in summary["audit"].values() for r in group]
    errors=sum(bool(r["errors"]) for r in checks)
    html=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
          '<title>ArkRoute · 离线补位审计</title><style>',STYLE,'</style><main><header>',
          f'<div class="tag">ARKROUTE / {__version__}　　OFFLINE</div><h1>战场补位回放</h1>',
          '<p>从干员卡冷却、费用和空位找出可以重新评估部署的时刻。点击进度查看原图。</p>',
          '<div class="metrics">']
    for value,caption in [(total,"输入截图"),(ok,"可分析帧"),(total-ok,"跳过帧"),
                          (f"{len(checks)-errors}/{len(checks)}" if checks else "未提供","人工抽样相符")]:
        html.append(f'<span><strong>{value}</strong>{caption}</span>')
    html.append('</div><aside>每行都是从原录像重新计算的独立选择，不能逐行照抄。坐标仅核对了基础地形和作业冲突。实时占格、伤害来源、治疗覆盖和补位后的胜负仍待验证。</aside></header><nav>')
    for name,c in cases.items():
        html.append(f'<a href="#{escape(name)}">{escape(c["title"])}</a>')
    html.append('</nav>')
    faces={"Left":"向左","Right":"向右","Up":"向上","Down":"向下"}
    for name,c in cases.items():
        status=c["status"]
        html.append(f'<section id="{escape(name)}"><h2>{escape(c["title"])}</h2>')
        html.append(f'<small>{c["size"]} 帧中可分析 {status.get("ok",0)} 帧 · 无战斗界面 {status.get("no_hud",0)} · 遮挡 {status.get("overlay",0)} · 数字不清 {status.get("unreadable",0)} · 冷却身份不明 {c["uncertain"]}</small>')
        html.append(f'<p>{escape(c["note"])}</p>')
        html.append('<div class="scroll"><table><thead><tr><th>进度 / 400</th><th>起始击杀 / 耐久</th><th>费用 / 空位</th><th>模拟部署顺序 · MAA 坐标</th><th>余费</th></tr></thead><tbody>')
        for win in c["windows"]:
            url=link(source/f"run{name}1"/win["file"],output)
            steps="<br>".join(f'{escape(m["name"])} {m["cell"]} {escape(faces.get(m["face"],m["face"]))} · {m["price"]} 费' for m in win["moves"])
            left=win["dp"]-sum(m["price"] for m in win["moves"])
            start=win["progress"]
            end=win["end_progress"]
            span=str(start) if start==end else f"{start}–{end}"
            html.append(f'<tr><td><a href="{url}">{span}</a></td><td>{win["kills"]} / {win["life"]}</td><td>{win["dp"]} / {win["slots"]}</td><td>{steps}</td><td>{left}</td></tr>')
        html.append('</tbody></table></div><details><summary>查看退场证据和作业风险</summary>')
        for e in c["events"]:
            tag="作业安排过撤退，排除" if e["planned"] else "连续两帧出现冷却"
            html.append(f'<p>进度 {e["progress"]}　{escape(e["name"])} · {tag}</p>')
        for item in c["lint"]:
            html.append(f'<p>作业第 {item["step"]} 步　{escape(item["detail"])}</p>')
        html.append(f'</details><details><summary>核对模拟理由与原图</summary>')
        seen=set()
        for w in c["windows"]:
            k=tuple(m["name"] for m in w["moves"])
            if k in seen:
                continue
            seen.add(k)
            reason=" / ".join(m["name"]+" · "+m["why"] for m in w["moves"])
            url=link(source/f"run{name}1"/w["file"],output)
            html.append(f'<p>{w["progress"]}/400　{escape(reason)}</p><img loading="lazy" src="{url}" alt="录像截图">')
        html.append('</details></section>')
    html.append('<section><h2>核验范围</h2>')
    for n,seq in summary["audit"].items():
        title=cases.get(n,{}).get("title",n+"（额外数字检查）")
        html.append(f'<p>{escape(title)}　{sum(not s["errors"] for s in seq)}/{len(seq)} 帧相符，共检查 {sum(s["card_count"] for s in seq)} 个卡片字段。</p>')
        for item in seq:
            if item["errors"]:
                html.append(f'<p>帧 {item["frame"]}　{escape(str(item["errors"]))}</p>')
    html.append(f'<p>数字和头像模板来自 {summary["calibration_frames"]} 张本地截图。可使用独立标注帧检查费用、空位、进度、击杀、耐久和部分卡片。抽样结果不能代表通用准确率。</p>')
    html.append(f'<p>本机决策耗时 P95 为 {summary["decision_p95_ms"]} 毫秒，仅含状态更新与规则判断，不含截图、识别和输入时间。</p>')
    html.append('<p>相同建议在遮挡后可能重新出现。窗口指相邻采样帧给出同一组合，未推断帧间实际状态。原图保留在本地，分享前请检查隐私。</p></section></main></html>')
    return "".join(html)
