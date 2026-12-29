"""Local stage metadata. Keep recorded waypoints separate from estimated cells."""
from collections import Counter, deque
import re


def shortest(start, end, walkable):
    if start not in walkable or end not in walkable:
        return []
    queue = deque([start])
    parents = {start: None}
    while queue:
        x, y = here = queue.popleft()
        if here == end:
            path = []
            while here is not None:
                path.append(here)
                here = parents[here]
            return path[::-1]
        for pos in ((x-1,y), (x+1,y), (x,y-1), (x,y+1)):
            if pos in walkable and pos not in parents:
                parents[pos] = here
                queue.append(pos)
    return []


def straight(a, b):
    n = max(abs(x-y) for x,y in zip(a,b)) or 1
    return [tuple(round(x+(y-x)*i/n) for x,y in zip(a,b)) for i in range(n+1)]


def suffix(route, height, ground, cells, exits):
    def point(p):
        return p["col"], height-1-p["row"]
    start, end = point(route["startPosition"]), point(route["endPosition"])
    mode = route["motionMode"]
    path = [start]
    events = []
    reasons = set()
    for event in route.get("checkpoints") or []:
        typ = event["type"]
        if typ in ("MOVE", "APPEAR_AT_POS"):
            pos = point(event["position"])
            events.append(dict(type=typ, cell=pos))
            if typ == "APPEAR_AT_POS":
                path = [pos]
                reasons.add("传送后末段")
            else:
                path.append(pos)
        else:
            events.append(dict(type=typ, time=event.get("time")))
            if typ == "DISAPPEAR":
                path = []
            elif not typ.startswith("WAIT"):
                path = []
                reasons.add("未解析的途经点")
    info = dict(start=start, end=end, mode=mode, events=events)
    if not path or end not in exits or mode not in ("WALK","FLY"):
        return [], dict(info, notes=["终点或移动方式不可核实"])
    result = [path[0]]
    for dest in path[1:] + [end]:
        origin = result[-1]
        if origin == dest:
            continue
        segment = straight(origin,dest) if mode == "FLY" else shortest(origin,dest,ground)
        if not segment or any(p not in cells for p in segment):
            result = [dest]
            reasons.add("断点后末段")
            continue
        if len(segment) > 2:
            reasons.add("格间插值")
        for p in segment[1:]:
            if p in result:
                result = []
                reasons.add("折返后末段")
            result.append(p)
    return result if len(result)>1 else [], dict(info, notes=sorted(reasons))


def atlas(board, level=None, meta=None):
    tiles = board["tiles"]
    grid = {(x,y):t for y,row in enumerate(tiles) for x,t in enumerate(row)}
    exits = {p for p,t in grid.items() if t.get("isEnd") or t["tileKey"]=="tile_end"}
    starts = {p for p,t in grid.items() if t.get("isStart") or t["tileKey"]=="tile_start"}
    spots = [dict(cell=list(p),terrain=t["buildableType"]) for p,t in grid.items()
             if t["buildableType"] in (1,2,3)]
    description = re.sub(r"<[@$][^>]+>|</>", "", (meta or {}).get("description") or "")
    routes, air, details, schedule, warnings = {}, [], {}, [], []
    limits, devices, weights = {}, [], Counter()
    if level is None:
        warnings.append("仅有地形。入口到最近可达出口为推测，不含传送、波次或敌人信息。")
        floor = {p for p,t in grid.items() if t["tileKey"] in ("tile_road","tile_floor")} | starts | exits
        for i,start in enumerate(sorted(starts)):
            options = [shortest(start,end,floor) for end in sorted(exits)]
            path = min(filter(None,options), key=len, default=[])
            if len(path)>1:
                routes[f"guess{i}"] = path
    else:
        data = level["mapData"]
        if (len(data["map"])!=len(tiles) or any(len(row)!=len(tiles[y]) for y,row in enumerate(data["map"]))):
            raise ValueError("关卡与地图尺寸不同")
        ground = set()
        for y,row in enumerate(data["map"]):
            for x,i in enumerate(row):
                if type(i)!=int or not 0<=i<len(data["tiles"]):
                    raise ValueError("无效地形索引")
                t = data["tiles"][i]
                if grid[x,y]["tileKey"]!=t["tileKey"]:
                    raise ValueError(f"关卡与地图地形不同 {(x,y)}")
                if t["passableMask"]=="ALL":
                    ground.add((x,y))
        for k,v in (("characterLimit","slots"),("maxCost","max_dp"),("initialCost","initial_dp")):
            n = level["options"].get(k)
            if type(n)==int and n>=0:
                limits[v] = n
        predefined = level.get("predefines") or {}
        for inst in predefined.get("tokenInsts") or []:
            pos = inst["position"]
            devices.append(dict(id=inst["inst"]["characterKey"],cell=[pos["col"],len(tiles)-1-pos["row"]]))
        for card in predefined.get("tokenCards") or []:
            devices.append(dict(id=card["inst"]["characterKey"],initial_count=card.get("initialCnt"),
                                hidden=card.get("hidden",False)))
        if level.get("tilesDisallowToLocate"):
            warnings.append("存在额外禁放限制，须现场核实候选格。")
            denied = {(p["col"],len(tiles)-1-p["row"]) for p in level["tilesDisallowToLocate"]}
            spots = [s for s in spots if tuple(s["cell"]) not in denied]
        for wi,wave in enumerate(level["waves"],1):
            for fi,fragment in enumerate(wave["fragments"],1):
                for a in fragment["actions"]:
                    if a["actionType"]!="SPAWN":
                        continue
                    index = a["routeIndex"]
                    if type(index)!=int or not 0<=index<len(level["routes"]):
                        raise ValueError("敌人路线索引越界")
                    key = f"r{index}"
                    conditional = bool(a.get("hiddenGroup") or a.get("randomSpawnGroupKey")
                                       or a.get("randomSpawnGroupPackKey") or
                                       a.get("randomType") not in (None,"ALWAYS") or
                                       a.get("refreshType") not in (None,"ALWAYS"))
                    schedule.append(dict(wave=wi,fragment=fi,route=key,enemy=a["key"],count=a["count"],
                        wave_delay=wave.get("preDelay"),fragment_delay=fragment.get("preDelay"),
                        delay=a.get("preDelay"),interval=a.get("interval"),conditional=conditional))
                    if not conditional:
                        weights[key] += a["count"]
                    if key in details:
                        continue
                    path,details[key] = suffix(level["routes"][index],len(tiles),ground,grid,exits)
                    if path:
                        routes[key] = path
                        if details[key]["mode"]=="FLY":
                            air.append(key)
        if level.get("branches"):
            warnings.append("存在分支，统计仅含主波次。")
        if len(details)>len(routes):
            warnings.append(f"{len(details)-len(routes)} 条出敌路线无法核实末段，已排除。")
        warnings.append("波次延迟相对于各自片段。仅统计主波次非条件出敌配置，不等于击杀数或到达时间。")
    if not routes:
        warnings.append("没有可核实的出口路线，不生成战术配置。")
    # Rank individual intercept cells by scheduled ground traffic, once per route.
    traffic = Counter()
    legal = {tuple(s["cell"]) for s in spots if s["terrain"] in (1,3)}
    for key,path in routes.items():
        if key not in air and weights[key]>0:
            for p in path[:-1]:
                if p in legal:
                    traffic[p] += weights[key]
    return dict(stage=board["stageId"],code=board.get("code"),description=description,
                source="level" if level is not None else "terrain_only", limits=limits,devices=devices,
                exits=sorted(exits),starts=sorted(starts),routes=routes,air_routes=air,spots=spots,
                route_details=details,schedule=schedule,warnings=warnings,
                intercepts=[dict(cell=p,scheduled=n) for p,n in traffic.most_common()])
