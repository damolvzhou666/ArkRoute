"""Replay only. Each decision is a standalone counterfactual, never fed back as a deployment."""
from .lint import kind


def validate(case,plan,board):
    if case["id"]!=plan["stage_name"] or board["stageId"]!=case["id"]:
        raise ValueError("录像配置、地图和作业关卡不匹配")
    deploy = {}
    for a in plan["actions"]:
        if kind(a)=="deploy":
            if a["name"] in deploy:
                raise ValueError("本版动态模拟仅接受每名干员一个计划位置，重复部署请先单独复核")
            deploy[a["name"]]=a
    rules=[]
    for r in case["rules"]:
        if r["use"] not in deploy or r["terrain"] not in (1,2):
            raise ValueError("候选干员或地形无效")
        original = deploy[r["use"]]
        cell = r.get("cell",original["location"])
        x,y=cell
        if not (0<=y<len(board["tiles"]) and 0<=x<len(board["tiles"][y])):
            raise ValueError(f"地图范围外 {cell}")
        tile = board["tiles"][y][x]
        if tile["buildableType"] not in (r["terrain"],3):
            raise ValueError(f"基础地形不匹配 {cell}")
        if r["loss"] not in deploy or any(name not in deploy for name in r.get("requires",[])):
            raise ValueError("引用了作业外的角色")
        owners = [n for n,a in deploy.items() if a["location"]==cell and n!=r["use"]]
        if owners:
            raise ValueError(f"建议格与计划中的 {owners} 冲突")
        rules.append(dict(r,cell=cell,face=r.get("face",original.get("direction","None"))))
    return sorted(rules,key=lambda rule:-rule["priority"])


def propose(frame,previous,lost,planned,rules):
    # Require two independent readings of the ready card, price and free capacity.
    if not previous or frame.get("status")!="ok" or previous.get("status")!="ok":
        return []
    if any(f.get("unidentified_cooldowns") or not f.get("life") for f in (frame,previous)):
        return []
    money = min(frame["dp"],previous["dp"])
    slots = min(frame["slots"],previous["slots"])
    bundle=[]
    used=set()
    cells=set()
    for r in rules:
        name=r["use"]
        if r["loss"] not in lost or r["loss"] in planned or name in planned:
            continue
        if any(f["cards"].get(r["loss"],{}).get("state") not in ("ready","cooling","dim")
               for f in (frame,previous)):
            continue
        if any(other in lost for other in r.get("requires",[])):
            continue
        c=frame["cards"].get(name,{})
        p=previous["cards"].get(name,{})
        if c.get("state")!="ready" or p.get("state")!="ready":
            continue
        if c.get("price")!=p.get("price") or type(c.get("price")) is not int or c["price"]<=0:
            continue
        if min(c["score"],p["score"])<.88 or c["price"]>money or slots<=0:
            continue
        if tuple(r["cell"]) in cells or name in used:
            continue
        cells.add(tuple(r["cell"]))
        used.add(name)
        money-=c["price"]
        slots-=1
        bundle.append(dict(name=name,price=c["price"],cell=r["cell"],face=r["face"],
                           loss=r["loss"],why=r["why"]))
    return bundle


class Tracker:
    def __init__(self,plan,rules):
        self.rules=rules
        self.planned={a["name"] for a in plan["actions"]
                      if kind(a)=="retreat" and a.get("name")}
        self.last=None
        self.lost=set()
        self.returns=[]
        self.highwater=-1
        self.missing={}

    def step(self,s):
        if s["status"]!="ok":
            self.last=None
            return []
        if s["progress"]<self.highwater:
            s["status"]="nonmonotone"
            self.last=None
            return []
        self.highwater=s["progress"]
        # A bar disappearance may be a redeployment or an occlusion.
        # Retire old evidence rather than treating it as a permanent loss.
        for name in tuple(self.lost):
            self.missing[name]=0 if name in s["cards"] else self.missing.get(name,0)+1
            if self.missing[name]>=3:
                self.lost.remove(name)
        if self.last:
            for name,c in s["cards"].items():
                if c["state"]!="cooling" or self.last["cards"].get(name,{}).get("state")!="cooling":
                    continue
                if name not in self.lost:
                    self.lost.add(name)
                    self.missing[name]=0
                    self.returns.append(dict(name=name,frame=s["index"],progress=s["progress"],
                                             planned=name in self.planned))
        moves=propose(s,self.last,self.lost,self.planned,self.rules)
        self.last=s
        return moves
