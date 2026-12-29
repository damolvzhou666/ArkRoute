"""Compare configured positions against ordered enemy paths, terrain and hazards."""
from datetime import datetime, timedelta
from .preflight import covers, preflight, location
from .lint import kind

FACES = ("Right", "Down", "Left", "Up")


def prior_occupants(actions, before):
    occupied={}
    for a in actions[:before-1]:
        op=kind(a)
        pos=location(a)
        if op=="retreat" and pos:
            occupied.pop(pos,None)
        elif op in ("deploy","retreat","setunitlocation","设置单位坐标"):
            occupied={k:n for k,n in occupied.items() if n!=a.get("name")}
            if pos and op!="retreat":
                occupied[pos]=a.get("name")
    return set(occupied)


def cell(p):
    if not isinstance(p,(tuple,list)) or len(p)!=2 or any(type(i)!=int or i<0 for i in p):
        raise ValueError(f"地图坐标无效 {p}")
    return tuple(p)


class Field:
    def __init__(self, cfg, board=None, battle_data=None):
        self.cfg=cfg
        self.stage=cfg["stage"]
        self.units={name:dict(spec) for name,spec in cfg["units"].items()}
        self.routes={k:[cell(p) for p in v] for k,v in cfg["routes"].items()}
        self.air_routes=set(cfg.get("air_routes",[]))
        if not self.air_routes.issubset(self.routes):
            raise ValueError("飞行路线不存在")
        if not self.routes or any(len(path)<2 or len(path)!=len(set(path)) for path in self.routes.values()):
            raise ValueError("每条路线须按前进顺序提供至少两个不重复的格子，末格为出口")
        if board is not None and board.get("stageId")!=self.stage:
            raise ValueError("地图关卡与策略不同")
        if battle_data:
            chars={op["name"]:op for op in battle_data["chars"].values()}
            for name,u in self.units.items():
                if "range_right" not in u and name in chars and "phase" in u:
                    rid=chars[name]["rangeId"][u["phase"]]
                    if rid in battle_data["ranges"]:
                        u["range_right"]=battle_data["ranges"][rid]
        self.spots={}
        for spot in cfg["spots"]:
            p=cell(spot["cell"])
            terrain=spot.get("terrain")
            if board is not None:
                x,y=p
                tiles=board["tiles"]
                if y>=len(tiles) or x>=len(tiles[y]):
                    raise ValueError(f"地图外位置 {p}")
                actual=tiles[y][x]["buildableType"]
                if terrain and actual not in (3,terrain):
                    raise ValueError(f"配置地形与地图不符 {p}")
                terrain=terrain or actual
            if terrain not in (1,2,3) or p in self.spots:
                raise ValueError(f"缺少有效地形或位置重复 {p}")
            faces=spot.get("faces",FACES)
            if not faces or any(face not in FACES for face in faces):
                raise ValueError("部署朝向无效")
            self.spots[p]=dict(spot,terrain=terrain,faces=faces)
        self.zones={name:{cell(p) for p in tiles} for name,tiles in cfg.get("zones",{}).items()}
        for name,u in self.units.items():
            if u.get("terrain") not in (1,2) or type(u.get("block")) is not int or u["block"]<0:
                raise ValueError(f"{name} 缺少有效地形或阻挡数")
            if type(u.get("slots",1)) is not int or u.get("slots",1)<0:
                raise ValueError(f"{name} 占位无效")
            if u.get("skill",{}).get("kind") not in (None,"burst","ammo","defense","dp","warmup"):
                raise ValueError(f"{name} 技能类别无效")

    def hazards(self, names):
        blocked=set()
        for name in names:
            if name not in self.zones:
                raise ValueError(f"未知危险区 {name}")
            blocked.update(self.zones[name])
        return blocked

    def placements(self, name, route, start=0, blocked=()):
        u=self.units[name]
        path=self.routes[route][start:-1]
        for pos,spot in self.spots.items():
            if pos in blocked or spot["terrain"] not in (u["terrain"],3):
                continue
            if "allow" in spot and name not in spot["allow"]:
                continue
            for face in spot["faces"]:
                hits=[p for p in path if covers(pos,face,u.get("range_right"),p)]
                stops=pos in path and u["block"]>0 and route not in self.air_routes
                if not stops and not hits:
                    continue
                yield dict(name=name,cell=list(pos),face=face,covered=[list(p) for p in hits],
                           block=u["block"] if stops else 0,
                           steps_from_exit=len(path)-path.index(pos) if stops else None)

    def best(self, name, route, blocked=(), role="damage"):
        if route in self.air_routes and (role=="block" or not self.units[name].get("air")):
            return None
        def score(m):
            return ((m["block"] if role=="block" else 0),len(m["covered"]),
                    m["steps_from_exit"] or 0)
        options=[m for m in self.placements(name,route,blocked=blocked)
                 if (m["block"] if role=="block" else m["covered"])]
        return max(options,key=score,default=None)


def advise(field, plan, report=None, decisions=()):
    if field.stage!=plan.get("stage_name") or (report and report["stage"]!=field.stage):
        raise ValueError("作业、诊断和战术配置必须属于同一关卡")
    cfg=field.cfg
    pre=preflight(plan,{"units":field.units,"slots":cfg.get("slots")})
    if report:
        recorded=report.get("preflight",{}).get("trace",[])
        if recorded and [(r["type"],r["name"],r["earliest_kills"]) for r in recorded]!=[
                (r["type"],r["name"],r["earliest_kills"]) for r in pre["trace"]]:
            raise ValueError("报告中的步骤与作业不匹配")
    notes=[]
    def add(code,reason,change,test,**kw):
        notes.append(dict(code=code,reason=reason,change=change,verify=test,**kw))
    loss=(report or {}).get("first_loss")
    if decisions and not report:
        raise ValueError("对比决策时需要同一局 --diagnosis")
    for d in decisions:
        if d["stage"]!=field.stage or d.get("source")!="screen" or not d.get("observation"):
            raise ValueError("请使用同一关卡的截图决策流")
        if not loss or loss["code"]!="life_loss":
            continue
        when=datetime.fromisoformat(str(loss["at"]))
        observed=datetime.strptime(d["observation"].rsplit(".",1)[0],"%H%M%S_%f")
        if not report.get("timeline"):
            continue
        start=datetime.fromisoformat(str(report["timeline"][0]["at"]))
        end=datetime.fromisoformat(str(report["timeline"][-1]["end"] or loss["at"]))
        at=datetime.combine(start.date(),observed.time())
        if at<start:
            at+=timedelta(days=1)
        if not start<=at<=end+timedelta(seconds=1):
            raise ValueError("建议与诊断时间不重合")
        lead=(when-at).total_seconds()
        cmd=d["action"]
        delay=d.get("confirmation_s")
        timing=(f"首帧信号提前 {lead+delay:.2f} 秒，连续确认耗时 {delay:.2f} 秒。"
                if delay is not None and lead+delay>=0 else "")
        if lead<=0:
            add("late_signal",f"{d['observation']} 确认时已扣耐久。"+timing,
                "检查上游预警格和采样间隔。","不能将这次建议计作提前接防。")
            continue
        change=(f"优先验证 {cmd['name']} 在 {cmd['location']} 朝 {cmd['direction']} 接防。"
                if cmd["type"]=="Deploy" else f"核实 {cmd['name']} 开技窗口。")
        add("window",f"{d['observation']} 比首次确认扣耐久早 {lead:.2f} 秒。{timing}{d['reason']}",
            change,"确认格子、操作耗时及敌人是否已越过，不能推断一定救回。",
            lead_wall_s=round(lead,3),action=cmd,observation=d["observation"])
    for issue in pre["issues"]:
        if issue["code"]=="gate_order":
            add("sequence",issue["detail"],"检查是否能把接防放到前置等待之前，复核费用、占格与冷却。",
                "用实际部署帧和首次失守帧验证。",steps=[issue["blocked_by"],issue["step"]])
    for finding in (report or {}).get("findings",[]):
        step=finding.get("step")
        if not step or not 1<=step<=len(plan["actions"]):
            continue
        if finding["code"] in ("skill_pending","skill_not_ready","full_slots","gate_missed","slots_jump","cost_pending"):
            add(finding["code"],finding["detail"],finding["fix"],finding["verify"],
                steps=[step],frames=finding["frames"])
    for lane in cfg.get("objectives",[]):
        route=lane["route"]
        path=field.routes[route][:-1]
        danger=field.hazards(lane.get("zones",[]))
        options=[]
        for name in lane["units"]:
            if name not in field.units:
                raise ValueError(f"缺少干员配置 {name}")
            role=lane["role"]
            if role not in ("block","damage"):
                raise ValueError("role 必须为 block 或 damage")
            overall=field.best(name,route,danger,role)
            if overall:
                options.append(overall)
            for j,a in enumerate(plan["actions"],1):
                if kind(a)!="deploy" or a.get("name")!=name or not location(a):
                    continue
                p=location(a)
                excluded=danger|prior_occupants(plan["actions"],j)
                best=field.best(name,route,excluded,role)
                if p in danger:
                    add("exposure",f"若 {lane['zones']} 生效，第 {j} 步 {name} 的 {p} 在危险区。",
                        (f"比较 {best['cell']} 朝 {best['face']}，或等危险解除再部署。" if best else
                         "没有未被前序作业占用的安全候选，先核实炮击落点和接防时间。"),
                        "确认预警区域与锁定目标没有随部署改变。",steps=[j],option=best)
                elif role=="damage" and best:
                    current=[c for c in path if covers(p,a.get("direction"),field.units[name].get("range_right"),c)]
                    if len(best["covered"])>len(current):
                        add("coverage",f"{name} 第 {j} 步在 {route} 覆盖 {len(current)}/{len(path)} 格。",
                            f"候选 {best['cell']} 朝 {best['face']} 覆盖 {len(best['covered'])}/{len(path)} 格。",
                            "确认新位置可用，原路火力足够，敌人停留在新增覆盖格。",steps=[j],option=best)
        if not options:
            add("uncovered",f"{route} 缺少符合条件的 {lane['role']} 位置。","补充可用格、射程或后备。",
                "核对地形、朝向和危险区域。")
        elif lane["role"]=="block":
            desc="，".join(f"{m['name']} {m['cell']} 挡 {m['block']}" for m in options)
            add("relief",f"{route} 接防位置按路线和阻挡筛选，排除 {len(danger)} 个危险格。",
                desc,"以当帧冷却、费用、部署位和实际空格筛选，敌人通过的格子不接防。",options=options)
    for op in plan.get("opers",[]):
        spec=field.units.get(op["name"],{}).get("skill",{})
        if spec.get("kind")=="burst" and op.get("skill_usage")==1:
            add("burst",f"{op['name']} 的限时爆发配置为就绪即开。",
                f"改为单一控制器在射程内至少有 {spec.get('min_targets',2)} 个有效目标或出现紧急威胁时触发。",
                "核实开技时的敌人位置和后续关键波次。")
    return dict(stage=field.stage,notes=notes,
                limits="路线和技能来自配置。候选位置独立比较，不能叠加执行或据此预测通关。")
