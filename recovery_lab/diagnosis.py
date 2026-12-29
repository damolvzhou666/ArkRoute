"""Evidence-first postmortem for one run. Attribution is always a hypothesis."""
from collections import Counter
from datetime import timedelta
from .preflight import preflight
from .timeline import align, parse_log


def visible(row):
    return row.get("status") == "ok" or (row.get("status") == "overlay" and row.get("hud_visible"))


def adjacent(a,b,gap):
    return 0 < (b["at"]-a["at"]).total_seconds() <= gap


def diagnose(plan, text, samples, context=None, mode="unknown", offset=0, gap=5, board=None):
    if gap <= 0:
        raise ValueError("帧间隔上限须大于 0")
    report = preflight(plan,context,board)
    log = parse_log(text,plan)
    rows = align(samples,log,offset)
    steps = log["steps"]
    notes = log["notices"]
    if len({r["index"] for r in rows})!=len(rows):
        raise ValueError("请使用互不重复的帧号")
    if any(r["at"] < log["start"]-timedelta(seconds=60) or
           r["at"] > log["end"]+timedelta(seconds=60) for r in rows):
        raise ValueError("截图超出单局日志范围一分钟，请检查局次、偏移或裁剪录像")
    if any(not adjacent(a,b,gap) for a,b in zip(rows,rows[1:])):
        notes.append("存在超出连续采样间隔的缺口，已切断连续帧判定。")
    if rows and not any(r["interval"] is not None for r in rows):
        notes.append("未能把截图对齐到执行步骤。")
    if rows and not any(visible(r) for r in rows):
        notes.append("未识别到战斗面板，请核对分辨率、校准和关卡。")
    if rows and not any(r.get("progress") is not None for r in rows if visible(r)):
        notes.append("没有可信进度，请核对目标总数与画面布局。")
    result = "unknown"
    observed = set()
    last_life = None
    breach = None
    events = []
    def event(code,i,detail,**data):
        e = dict(code=code, frame=rows[i]["index"], at=rows[i]["at"], step=rows[i]["step"],
                 detail=detail, **data)
        events.append(e)
        return e

    for i,r in enumerate(rows):
        if r["at"] < log["start"]:
            continue
        if r.get("status") == "result" and r.get("result") in ("failure","victory"):
            observed.add(r["result"])
            if r["result"]=="failure" and breach is None:
                breach = event("failure_seen",i,"已见失败画面，未捕捉到首次扣耐久。")
            continue
        if not visible(r):
            continue
        prev = rows[i-1] if i else None
        nxt = rows[i+1] if i+1<len(rows) else None
        if prev and visible(prev) and adjacent(prev,r,gap):
            if (prev.get("status")==r["status"]=="ok" and prev.get("slots") is not None
                    and r.get("slots") is not None and r["slots"]-prev["slots"]>=2):
                event("slots_jump",i,f"空位 {prev['slots']} → {r['slots']}，核对撤退和集中退场。")
            for name,card in r.get("cards",{}).items():
                if (r["status"] == prev["status"] == "ok" and card.get("state")=="cooling"
                        and prev.get("cards",{}).get(name,{}).get("state")=="cooling"
                        and (i<2 or rows[i-2].get("status")!="ok" or not adjacent(rows[i-2],prev,gap)
                             or rows[i-2].get("cards",{}).get(name,{}).get("state")!="cooling")):
                    event("cooldown",i,f"{name} 连续两帧冷却，需区分计划撤退与意外退场。",name=name)
        life = r.get("life")
        if life is None:
            continue
        if last_life is None:
            last_life=life
        elif life<last_life:
            confirmed = (nxt and adjacent(r,nxt,gap) and
                         ((visible(nxt) and nxt.get("life") is not None and nxt["life"]<=life)
                          or nxt.get("result")=="failure"))
            if confirmed:
                e=event("life_loss",i,f"耐久 {last_life} → {life}", progress=r.get("progress"), life=life)
                if breach is None:
                    breach=e
                last_life=life
            else:
                event("uncertain_loss",i,"耐久下降仅见单帧，保留复核。")
    if len(observed)==1:
        result=next(iter(observed))
    elif len(observed)>1:
        notes.append("结算证据矛盾，请检查是否混入多局。")
    if not breach:
        notes.append("未确认耐久下降。单帧变化、缺帧或录像中断均可能导致漏检。")
    if result=="unknown":
        notes.append("没有唯一可信的结算画面，不能从完成日志或进度推断胜负。")
    cutoff = breach["at"] if breach else log["end"]
    findings=[]
    def finding(code,rank,step,items,detail,fix,verify):
        findings.append(dict(code=code,priority=rank,step=step,detail=detail,fix=fix,
                             verify=verify,frames=list(dict.fromkeys(r["index"] for r in items))))
    if log["faults"]:
        hard = any("Disconnected" in f["message"] or "ScreencapFailed" in f["message"] for f in log["faults"])
        finding("capture_fault",0 if hard and log["faults"][0]["at"]<=cutoff else 4,None,[],
                f"日志有 {len(log['faults'])} 条重连、断线或截图异常。缺失时段不能归因于战术。",
                "先核对设备连接和采样连续性。","恢复后检查是否连续获得有效帧。")
    for n,st in enumerate(steps):
        if not st["step"]:
            continue
        number=st["step"]
        act=plan["actions"][number-1]
        title=f"第 {number} 步 {st['name']}"
        if st["at"]>cutoff:
            later=[r for r in rows if r["interval"]==n and r.get("status")=="ok"
                   and r.get("dp") is not None and r["dp"]<act.get("costs",0)]
            if any(adjacent(a,b,gap) for a,b in zip(later,later[1:])):
                finding("later_cost",5,number,[later[0],later[-1]],
                        f"首次失守后，{title} 才进入 {act['costs']} 费门槛，不能解释首次漏怪。",
                        "单独评估后续补位是否被推迟。","比较后半程部署和漏怪。")
            continue
        segment=[(i,r) for i,r in enumerate(rows) if r["interval"]==n and visible(r)
                 and r["at"]<=cutoff+timedelta(seconds=gap)]
        if not segment:
            continue
        prior=[r for i,r in segment if r["at"]<=cutoff]
        at_loss=bool(breach and breach["step"]==number)
        def spans(test):
            blocks=[]
            for i,r in segment:
                if not test(r):
                    continue
                if not blocks or i!=blocks[-1][-1][0]+1 or not adjacent(blocks[-1][-1][1],r,gap):
                    blocks.append([])
                blocks[-1].append((i,r))
            return [[r for _,r in block] for block in blocks if len(block)>=2 and block[0][1]["at"]<=cutoff]
        if st["type"]=="deploy":
            gate=act.get("kills",0)
            def value(r):
                return r["kills"] if r.get("kills") is not None else r.get("progress")
            weight=(context or {}).get("units",{}).get(st["name"],{}).get("slots",1)
            if (at_loss and gate and prior and value(prior[-1]) is not None and value(prior[-1])<gate
                    and (cutoff-prior[-1]["at"]).total_seconds()<=gap):
                r=prior[-1]
                finding("gate_missed",1,number,[r],f"{title} 要求 {gate} 杀，失守附近最后观测为 {value(r)}，当时 {r.get('dp')} 费、{r.get('slots')} 空位。",
                        "提前接防或取消过晚门槛。","在原失守前确认后备已经落地。")
            full=spans(lambda r:r["status"]=="ok" and r.get("slots")==0 and weight>0
                       and (not gate or (value(r) is not None and value(r)>=gate))
                       and (r.get("dp") or 0)>=act.get("costs",0))
            if full:
                s=max(full,key=len)
                peak=max(s,key=lambda r:r.get("dp") or 0)
                rel=next((x.get("release_step") for x in report["issues"]
                          if x["step"]==number and x["code"]=="capacity"),None)
                extra=f"释放部署位安排在第 {rel} 步。" if rel else ""
                if s[-1] != prior[-1] and any(r.get("slots") for r in prior if r["at"]>s[-1]["at"]):
                    extra+="此后已出现空位，需另查冷却和占格。"
                finding("full_slots",1 if at_loss or rel else 3,number,[s[0],peak,s[-1]],
                        f"{title} 区间内连续 {len(s)} 帧无空位，最高 {peak.get('dp') if peak.get('dp') is not None else '未知'} 费。{extra}",
                        "核实是否已部署，检查能否把撤退移到等待之前。","确认原防线仍安全且增援提前到位。")
        if st["type"]=="skill":
            cold=spans(lambda r:len(r.get("sp") or [])==2 and r["sp"][0]<r["sp"][1])
            if cold:
                s=cold[0]
                r=min(s,key=lambda x:abs((cutoff-x["at"]).total_seconds()))
                finding("skill_not_ready",1 if at_loss else 3,number,[s[0],r,s[-1]],
                        f"{title} 所在区间的技能面板为 {r['sp'][0]}/{r['sp'][1]}，尚未就绪。角色名来自日志。",
                        "提前部署蓄力，或把紧急补位移到技能前。","核对首次漏怪前实际开技及接防时刻。")
            elif at_loss:
                finding("skill_pending",2,number,prior[-1:],f"{title} 期间失守，未确认技力或技能执行结果。",
                        "检查技能面板和后续补位。","区分技力不足、条件等待和识别失败。")
        cost=act.get("costs",0)
        if cost:
            waiting=spans(lambda r:r["status"]=="ok" and r.get("dp") is not None and r["dp"]<cost)
            if waiting:
                s=max(waiting,key=len)
                finding("cost_pending",2 if at_loss else 4,number,[s[0],s[-1]],f"{title} 要求 {cost} 费，连续 {len(s)} 帧低于门槛。",
                        "核对下一次部署的实际费用。","确认降低门槛后没有挤占关键部署费用。")
    jumps=[e for e in events if e["code"]=="slots_jump" and e["at"]<=cutoff]
    if jumps:
        j=jumps[-1]
        finding("slots_jump",2,j["step"],[r for r in rows if r["index"]==j["frame"]],
                j["detail"],"检查临近帧的站位、炮击及撤退动作。","对照后备接防后能否持续守住。")
    losses=[e for e in events if e["code"]=="cooldown" and e["at"]<=cutoff]
    for loss in losses:
        name=loss["name"]
        related=[s for s in steps if s["at"]<=loss["at"] and s["name"]==name
                 and s["type"] in ("deploy","retreat")]
        if related and related[-1]["type"]=="retreat":
            loss["planned_possible"]=True
            continue
        candidates=[(r,m) for r in rows if loss["at"]<=r["at"]<=cutoff and r["status"]=="ok"
                    for m in r.get("moves",[]) if m.get("loss")==name]
        sample=[r for r in rows if r["index"]==loss["frame"]]
        extra=""
        if candidates:
            f,m=candidates[0]
            sample.append(f)
            extra=f"第 {f['index']} 帧有 {f['dp']} 费、{f['slots']} 空位，模拟候选 {m['name']} 需 {m['price']} 费。"
        finding("cooldown_before_loss",2 if candidates else 4,loss["step"],sample,
                loss["detail"]+extra,"检查撤退记录和原防线的替补。","确认候选落点与射程，不推断一定能守住。")
    findings.sort(key=lambda x:x["priority"])
    selected=set()
    if breach:
        selected.add(breach["frame"])
    for item in findings[:3]:
        selected.update(item["frames"])
    if observed:
        selected.add(next(r["index"] for r in rows if r["at"]>=log["start"] and r.get("status")=="result" and r.get("result") in observed))
    key=set()
    for i,r in enumerate(rows):
        if r["index"] in selected:
            key.update(range(max(0,i-1),min(len(rows),i+2)) if breach and r["index"]==breach["frame"] else [i])
    if not key and rows:
        key.add(len(rows)-1)
    evidence=[rows[i] for i in sorted(key)]
    return dict(stage=report["stage"],mode=mode,result=result,script_completed=bool(log["completed"]),
                samples=len(rows),status=dict(Counter(r.get("status") for r in rows)),first_loss=breach,
                findings=findings,events=events,evidence=evidence,timeline=steps,errors=log["faults"],
                notes=notes,preflight=report)
