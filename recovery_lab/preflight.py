"""Read-only Copilot preflight. Model the normal path, never assume a death."""
from collections import Counter
from .lint import check, kind


def location(action):
    p = action.get("location")
    if isinstance(p, list) and len(p) == 2 and all(type(v) is int for v in p):
        return tuple(p)
    return None


def covers(pos, direction, offsets, target):
    """Offsets face right in map coordinates. Unknown inputs are not a miss."""
    rotations={"Right":0,"Down":1,"Left":2,"Up":3,"右":0,"下":1,"左":2,"上":3}
    if not offsets or direction not in rotations:
        return None
    for dx,dy in offsets:
        for _ in range(rotations[direction]):
            dx,dy=-dy,dx
        if (pos[0]+dx,pos[1]+dy)==tuple(target):
            return True
    return False


def preflight(plan, context=None, board=None):
    ctx = context or {}
    actions = plan.get("actions")
    if not isinstance(actions, list) or not actions or not all(isinstance(a, dict) for a in actions):
        raise ValueError("作业需要 actions 数组")
    if ctx.get("stage") and ctx["stage"] != plan.get("stage_name"):
        raise ValueError("场景参数与作业关卡不同")
    if board is not None and (not board.get("tiles") or board.get("stageId") != plan.get("stage_name")):
        raise ValueError("地图与作业关卡不匹配")
    limit = ctx.get("slots")
    if limit is not None and (type(limit) is not int or limit < 0):
        raise ValueError("slots 必须为非负整数")
    specs = ctx.get("units", {})
    starts = ctx.get("game_seconds", {})
    deadlines = ctx.get("deadlines", {})
    issues, trace, active, cells, last_exit = [], [], {}, {}, {}
    seq = Counter()
    floor = source = 0
    uncertain = False

    def flag(code, severity, detail, fix, **fields):
        issues.append(dict(step=i, code=code, severity=severity, detail=detail, fix=fix, **fields))

    def free(who):
        if who in active:
            old = active.pop(who)
            cells.pop(old["cell"], None)
            last_exit[who] = i

    for i, a in enumerate(actions, 1):
        if not isinstance(a.get("type","Deploy"),str) or not isinstance(a.get("name",""),str):
            raise ValueError(f"第 {i} 步 type 与 name 应为文本")
        if "location" in a and location(a) is None:
            raise ValueError(f"第 {i} 步 location 应为整数坐标对")
        for key in ("costs","pre_delay","timeout"):
            if type(a.get(key,0)) is not int or a.get(key,0)<(-1 if key=="timeout" else 0):
                raise ValueError(f"第 {i} 步 {key} 格式错误")
        op = kind(a)
        pos = location(a)
        name = a.get("name") or "?"
        if pos is not None and op in ("retreat", "skill"):
            name = cells.get(pos, "?")
        spec = specs.get(name, {})
        weight = spec.get("slots", 1)
        if type(weight) is not int or weight < 0:
            raise ValueError("干员占位必须是非负整数")
        gate = a.get("kills", 0)
        if type(gate) is not int or gate < 0:
            raise ValueError(f"第 {i} 步 kills 应为非负整数")
        if gate and gate < floor:
            flag("gate_order", "review", f"{name} 标注 {gate} 杀，前面第 {source} 步需 {floor} 杀，本步最早 {floor} 杀",
                 "核对接防期限。若需要更早到场，先处理前面的门槛。", blocked_by=source, earliest_kills=floor)
        if gate > floor:
            floor, source = gate, i
        used = sum(v["slots"] for v in active.values())
        row = dict(step=i, type=op, name=name, earliest_kills=floor, occupied=used,
                   free=None if limit is None else max(0, limit-used), conditional=uncertain)
        trace.append(row)
        if op == "skilldaemon":
            break
        if a.get("costs",0)>ctx.get("max_dp",float("inf")):
            flag("impossible_cost","high",f"要求 {a['costs']} 费，超过配置上限 {ctx['max_dp']}",
                 "确认本关费用上限与特殊回费机制。")
        if floor>ctx.get("max_kills",float("inf")) and gate==floor:
            flag("impossible_kills","high",f"要求 {gate} 杀，超过已知上限 {ctx['max_kills']}",
                 "核实关卡、波次及真实可击杀数量。")
        if op in ("movecamera", "移动镜头"):
            if not a.get("keep_kills"):
                floor = source = 0
            uncertain = True
            continue
        if op in ("click", "点击", "swipe", "滑动"):
            uncertain = True
        if op == "retreat":
            if name not in active:
                flag("unknown_retreat", "review", f"未能核对撤退对象 {name} 的在场记录", "核实坐标、预置单位或前序退场。")
            free(name)
            continue
        if op in ("setunitlocation", "设置单位坐标") and pos is not None:
            if name in active:
                cells.pop(active[name]["cell"], None)
                active[name]["cell"] = pos
            cells[pos] = name
            continue
        if op == "skill":
            if name in active:
                row["instance"] = active[name]["instance"]
                dep = str(active[name]["step"])
                if (dep in starts and str(i) in deadlines and "warmup_s" in spec):
                    ready = starts[dep] + spec["warmup_s"]
                    if ready > deadlines[str(i)]:
                        flag("late_skill", "high", f"{name} 预计最早 {ready} 游戏秒就绪，晚于期限 {deadlines[str(i)]}",
                             "提前部署或用另一名干员接防。", deploy_step=int(dep))
            elif pos is None:
                flag("missing_skill_target", "review", f"没有 {name} 的在场记录", "核实是否已退场、预置或由分组替代。")
            continue
        if op != "deploy":
            continue
        if name == "?" or pos is None:
            flag("missing_deploy", "high", "部署缺少名称或有效格子", "核对 name 和 location。")
            uncertain = True
            continue
        for target in ctx.get("targets",{}).get(str(i),[]):
            hit=covers(pos,a.get("direction"),spec.get("range_right"),target)
            if hit is False:
                flag("coverage_gap","review",f"{name} 的配置范围未覆盖 {target}",
                     "核实实际技能、朝向和敌人停留位置。")
            elif hit is None:
                flag("coverage_unknown","info",f"无法确认 {name} 能否覆盖 {target}",
                     "补全朝向和相应技能的射程。")
        if board:
            x, y = pos
            tiles = board["tiles"]
            terrain = (tiles[y][x]["buildableType"] if 0 <= y < len(tiles)
                       and 0 <= x < len(tiles[y]) else None)
            if terrain is None or terrain == 0 or (terrain != 3 and spec.get("terrain", terrain) != terrain):
                flag("terrain", "high", f"{name} 的 {pos} 与基础地图不匹配", "检查坐标、部署类型和动态地形。")
        if spec.get("cost",0)>ctx.get("max_dp",float("inf")):
            flag("unit_cost","high",f"{name} 配置费用超过关卡费用上限","核对实际干员费用与减费能力。")
        if name in active:
            flag("still_active", "review", f"{name} 上次部署后未见对应撤退", "检查是否依赖自然退场，核实冷却。")
            uncertain = True
        if name in last_exit and "redeploy_s" in spec:
            prev = str(last_exit[name])
            if prev in starts and str(i) in deadlines:
                ready = starts[prev] + spec["redeploy_s"]
                if ready > deadlines[str(i)]:
                    flag("late_redeploy", "high", f"{name} 预计最早 {ready} 游戏秒可再部署，晚于接防期限",
                         "调整撤退时机或另选后备。")
        # If a prior occupant must have left to permit this step, model only that
        # minimal departure for the subsequent path, without asserting it happened.
        if pos in cells and cells[pos] != name:
            uncertain = True
        for who in {name, cells.get(pos)}:
            if who in active:
                free(who)
        needed = sum(v["slots"] for v in active.values()) + weight
        if limit is not None and needed > limit and weight:
            release = None
            for j, b in enumerate(actions[i:], i+1):
                if kind(b) == "skilldaemon":
                    break
                if kind(b) == "retreat":
                    target = cells.get(location(b)) if location(b) is not None else b.get("name")
                    if target in active and active[target]["slots"]:
                        release = j
                        break
            note = f"第 {release} 步才安排释放" if release else "后面未见可确认的释放步骤"
            flag("capacity", "high" if not uncertain else "review",
                 f"{name} 计划占用达 {needed}/{limit} 位，{note}，依赖额外退场或占位例外",
                 "核对是否能提前撤人，保留原防线所需阻挡。", release_step=release,
                 required=needed, conditional=uncertain)
            uncertain = True
        seq[name] += 1
        row["instance"] = f"{name}#{seq[name]}"
        active[name] = dict(cell=pos, slots=weight, step=i, instance=row["instance"])
        cells[pos] = name

    for issue in check(plan):
        if issue["step"] > len(trace) and issue["code"] != "after_daemon":
            continue
        code = issue["code"]
        fix = {"skill_wait":"核对就绪时间和后备顺序，确认超时后仍可接防。",
               "cost_gate":"比较实际所需费用和前置费用条件。",
               "kill_gate":"对照首个漏怪时刻，检查后续部署是否赶得上。",
               "cell_overlap":"确认原格何时空出，排除依赖阵亡的部署。",
               "redeploy_wait":"核对本次退场和再部署冷却。"}.get(code, "核对作业顺序及现场证据。")
        issues.append(dict(**issue, severity="review" if code != "kill_gate" else "info", fix=fix))
    order = {"high":0, "review":1, "info":2}
    issues.sort(key=lambda x:(order[x["severity"]], x["code"] not in ("capacity","gate_order","skill_wait"), x["step"]))
    return dict(stage=plan.get("stage_name"), slots=limit, issues=issues, trace=trace,
                assumptions=["按顺序执行，未配置的部署按占用一位估计，意外退场和超时可能改变路径。"]
                + (["未指定部署上限，未判定超员。"] if limit is None else []))
