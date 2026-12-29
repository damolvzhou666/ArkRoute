"""A static, self-contained stage review. No third party assets."""
from html import escape
from .report import STYLE


def esc(value):
    return escape(str(value if value is not None else "—"))


def table(headers, rows):
    body = "".join("<tr>"+"".join(f"<td>{esc(v)}</td>" for v in row)+"</tr>" for row in rows)
    if not body:
        return "<p>暂无记录</p>"
    return ('<div class="scroll"><table><thead><tr>'+"".join(f"<th>{esc(h)}</th>" for h in headers)
            +"</tr></thead><tbody>"+body+"</tbody></table></div>")


def grid(data,board):
    heat = {tuple(t["cell"]):t["scheduled"] for t in data["intercepts"]}
    maximum = max(heat.values(),default=1)
    width = len(board["tiles"][0])
    html = [f'<div class="scroll"><div class="map" style="grid-template-columns:repeat({width},minmax(32px,1fr))">']
    for y,row in enumerate(board["tiles"]):
        for x,t in enumerate(row):
            pos = (x,y)
            count = heat.get(pos,0)
            kind = t["buildableType"]
            label = {0:"",1:"地",2:"高",3:"双"}.get(kind,"")
            color = "#283742" if kind else "#17212c"
            if pos in data["exits"]:
                label,color = "终","#20559a"
            elif pos in data["starts"]:
                label,color = "起","#943f49"
            elif count:
                color = f"hsl(167 54% {17+int(16*count/maximum)}%)"
                label = str(count)
            html.append(f'<div style="background:{color}"><small>{x},{y}</small>{label}</div>')
    return "".join(html)+"</div></div>"


def render(report,board):
    a,r,h,p = (report[k] for k in ("atlas","roster","history","preflight"))
    style = STYLE+"""
    .scroll{overflow:auto}.map{display:grid;gap:3px;margin:18px auto;max-width:820px}
    .map div{text-align:center;font-weight:700;padding:4px 0;min-height:47px;border-radius:4px}
    .map small{display:block;font:11px monospace;color:#dadee4}
    details{margin:14px 0}summary{cursor:pointer}td{min-width:70px}
    """
    html = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width,initial-scale=1">',
            f'<title>ArkRoute · {esc(a["code"])}</title><style>{style}</style><main>',
            f'<header><b>ARKROUTE / 战前报告</b><h1>{esc(a["code"])} · {esc(a["stage"])}</h1>',
            f'<p>{esc(a["description"])}</p>',
            f'<p>部署上限 {esc(a["limits"].get("slots"))}　初始费用 {esc(a["limits"].get("initial_dp"))}'
            f'　路线 {len(a["routes"])} 条　其中飞行 {len(a["air_routes"])} 条</p></header>',
            '<aside>'+'<br>'.join(esc(s) for s in a["warnings"]+r["warnings"])+'</aside>',
            '<section><h2>接防位置</h2>',
            '<p>左上角为 0,0。数字是估算经过可部署地面格的主波次出敌配置数量，'
            '不代表同时阻挡需求。地、高、双表示部署类型。起、终表示出入口。</p>',
            grid(a,board),
            '<p>地面按最短路补点，飞行按直线估计。折返与传送仅统计最后连续段。机关与动态地形需要复核。</p>',
            '<h3>出口前两格</h3><p>仅核对作业中出现过的部署，不保证当时在场，也不要求每一路都在门前阻挡。</p>',
            table(["行进方向","路线数","作业里的接防动作"],
                  ((" → ".join(f"{x},{y}" for x,y in g["tail"]),len(g["routes"]),
                    "飞行，核对对空火力" if g["air"] else
                    "、".join(f"第{v['step']}步 {v['name']}" for v in g["blocks"]) or "未见基础阻挡，核对上游防线")
                   for g in a["approaches"])),
            '<h3>关卡装置</h3>',
            table(["名称","预置格","初始卡数"],((d["name"],d.get("cell"),d.get("initial_count")) for d in a["devices"])),
            '<details><summary>出敌片段与推测路径</summary>',
            table(["波 / 段","敌人","路线","数量","片段内延迟 / 间隔（秒）","条件"],
                  ((f"{s['wave']} / {s['fragment']}",s["enemy"],s["route"],s["count"],
                    f"{s['delay']} / {s['interval']}","是" if s["conditional"] else "—") for s in a["schedule"])),
            table(["路线","类型","路径（按行进方向）"],
                  ((k,"飞行" if k in a["air_routes"] else "地面"," → ".join(f"{x},{y}" for x,y in path))
                   for k,path in a["routes"].items())),"</details></section>",
            "<section><h2>作业风险</h2>",
            table(["步骤","等级","发现","建议"],((v["step"],v["severity"],v["detail"],v["fix"]) for v in p["issues"])),
            '<p>'+' '.join(map(esc,p["assumptions"]))+'</p></section>',
            f'<section><h2>干员与技能</h2><p>快照 {esc(r["at"])}，共 {r["size"]} 人。'
            '只列作业相关单位。阻挡按基础状态估计，技力等待为各等级的基础范围，不含天赋、模组和外部回技。'
            '手动技能就绪即开仅提示复核。候选仅按同分支筛选，未验证技能等价。</p>']
    rows = []
    for u in r["rows"]:
        s = u.get("skill",{})
        rank = f"精{u['elite']} Lv.{u['level']}" if "elite" in u else "—"
        status = {"keep":"保留","skill_review":"核对技能","unverified":"未核实",
                  "group":"作业分组","device":"关卡装置","absent_from_snapshot":"快照未见"}[u["status"]]
        wait = s.get("base_sp_wait_s")
        timing = " · 就绪即开待核对" if u.get("review_timing") else ""
        rows.append((u["name"],rank,u.get("block"),s.get("name","—")+timing,
                     f"{wait[0]}–{wait[1]} 秒" if wait else "—",status,
                     "、".join(c["name"] for c in u["candidates"]) or "—"))
    html.extend([table(["干员","练度","挡","技能","基础等待","处理","同分支备选"],rows),
                 "</section><section><h2>历史对照</h2>",
                 f'<p>纳入 {h["included"]} 局，涉及 {len(h["stages"])} 关。排除 {esc(h["excluded"])}。'
                 '仅统计同时出现该信号的场次，不能推断因果。至少两个不同关卡有同模式失败记录才标记为跨关。</p>',
                 table(["信号","模式","败 / 胜","出现失败的关卡","本次需复核步骤"],
                       ((i["name"],i["mode"],f"{i['failures']} / {i['wins']}",
                         ("跨关 · " if i["cross_stage"] else "")+"、".join(i["failure_stages"]),
                         ", ".join(map(str,i["steps"])) if i["relevant"] else "—") for i in h["patterns"])),
                 '</section></main></html>'])
    return "".join(html)
