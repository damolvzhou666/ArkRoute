"""Single-run, stateful tactical decisions. This module has no device access."""
from math import isfinite
from .preflight import covers
from .tactics import cell


def valid_number(n):
    return type(n) in (float,int) and isfinite(n) and n>=0


def key(cmd):
    return cmd["type"],cmd["name"],tuple(cmd.get("location",[])),cmd.get("direction")


def candidates(field, frame):
    cfg=field.cfg
    blocked=field.hazards(frame["zones"])
    active=frame["active"]
    taken={cell(u["cell"]) for u in active.values()}
    vacant={cell(p) for p in frame["vacant"]}-blocked-taken
    targets=[]
    for e in frame["enemies"]:
        path=field.routes[e["route"]]
        pos=cell(e["cell"])
        index=path.index(pos)
        remaining=len(path)-index-1
        if any(type(e.get(k,1)) is not int or e.get(k,1)<1 for k in ("count","weight")):
            raise ValueError("敌人数量与阻挡需求须为正整数")
        if remaining<=0 or not .88<=e.get("confidence",1)<=1:
            continue
        targets.append(dict(e,pos=pos,idx=index,left=remaining,
                            air=bool(e.get("air") or e["route"] in field.air_routes)))
    out=[]
    def choice(score, action, why, **details):
        out.append(dict(priority=score,action=action,reason=why,**details))
    for lane,path in field.routes.items():
        ground=[e for e in targets if e["route"]==lane and not e.get("air") and not e.get("unblockable")]
        if not ground:
            continue
        first=min(ground,key=lambda e:e["left"])
        if first["left"]>cfg.get("alert_steps",4):
            continue
        forward=path[first["idx"]:-1]
        demand=sum(e.get("count",1)*e.get("weight",1) for e in ground
                   if e["left"]<=cfg.get("alert_steps",4))
        blockers=[u.get("block",field.units.get(n,{}).get("block",0))
                  for n,u in active.items() if cell(u["cell"]) in forward and
                  cell(u["cell"]) not in blocked and not u.get("disabled")]
        capacity=sum(blockers)
        if capacity>=demand and max(blockers,default=0)>=first.get("weight",1):
            continue
        urgent=first["left"]<=cfg.get("critical_steps",2)
        for name,card in frame["cards"].items():
            spec=field.units.get(name)
            if not spec or name in active or not spec.get("backup") or not spec["block"]:
                continue
            cost=card.get("price")
            if (card.get("state")!="ready" or not valid_number(card.get("score"))
                    or not .88<=card["score"]<=1 or type(cost)!=int or cost<0
                    or frame["dp"]<cost+(0 if urgent else cfg.get("reserve_dp",0))
                    or spec.get("slots",1)>frame["slots"]):
                continue
            if frame.get("lock_block") is not None and spec["block"]>=frame["lock_block"]:
                continue
            for m in field.placements(name,lane,first["idx"],blocked):
                p=tuple(m["cell"])
                if p not in vacant or not m["block"] or m["block"]<first.get("weight",1):
                    continue
                # Prefer a reachable catch with existing ranged support.
                support=sum(bool(covers(cell(u["cell"]),u.get("face"),
                                        field.units.get(n,{}).get("range_right"),p))
                            for n,u in active.items() if not u.get("disabled") and cell(u["cell"]) not in blocked)
                score=(1000 if urgent else 500)-first["left"]*20+min(max(0,demand-capacity),m["block"])*8
                score+=min(support,4)*3+min(3,len(m["covered"]))-cost*.03
                why=f"{lane} 前锋距出口 {first['left']} 格，估计需挡 {demand}、可挡 {capacity}，{name} 需 {cost} 费，可挡 {m['block']}。"
                choice(round(score,2),dict(type="Deploy",name=name,location=m["cell"],direction=m["face"]),
                       why,route=lane,urgent=urgent,price=cost,card_slot=card.get("slot"),support=support)
    for name,unit in active.items():
        spec=field.units.get(name,{})
        skill=spec.get("skill",{})
        typ=skill.get("kind")
        if not typ or unit.get("ready") is not True or unit.get("disabled") or unit.get("casting"):
            continue
        pos=cell(unit["cell"])
        if pos in blocked and typ!="defense":
            continue
        hits=[e for e in targets if (not e.get("air") or skill.get("air",spec.get("air",False)))
              and covers(pos,unit.get("face"),skill.get("range_right",spec.get("range_right")),e["pos"])]
        count=sum(e.get("count",1) for e in hits)
        close=any(e["left"]<=cfg.get("critical_steps",2) for e in hits)
        if typ in ("burst","ammo"):
            if not hits or (count<skill.get("min_targets",2 if typ=="burst" else 1) and not close):
                continue
            wave=unit.get("next_wave_in_s")
            would_miss=(typ=="burst" and valid_number(wave) and "duration_s" in skill
                        and "cycle_s" in skill and skill["duration_s"]<wave<skill["cycle_s"])
            if not close and (unit.get("reserve") or would_miss):
                continue
            if typ=="ammo" and unit.get("ammo")==0:
                continue
            score=(850 if close else 400)+min(count,10)
            why=f"{name} 射程内有 {count} 个有效目标" + ("，已接近出口。" if close else "，满足开技门槛。")
        elif typ=="defense":
            if not (unit.get("under_attack") and unit.get("hp_ratio",1)<=skill.get("hp",.4)
                    or pos in blocked and skill.get("survives_zone") is True):
                continue
            score=890
            why=f"{name} 受击且血量偏低或面临可抵御的区域伤害。"
        elif typ=="dp":
            if frame["dp"]>=skill.get("below",30) or (skill.get("drops_block") and unit.get("holding",True)):
                continue
            score=180
            why=f"当前 {frame['dp']} 费，低于回费门槛。"
        elif typ=="warmup" and not unit.get("activated",False):
            score=200
            why=f"{name} 暖机技能已就绪。"
        else:
            continue
        choice(score,dict(type="Skill",name=name),why,cell=list(pos),targets=count,urgent=close)
    return sorted(out,key=lambda x:-x["priority"])


class Director:
    """Two fresh observations per intent. Re-arm only after the visible state changes."""
    def __init__(self,field):
        self.field=field
        self.last=None
        self.previous={}
        self.warning=None
        self.sent=set()
        self.serial=0
        self.ended=False
        self.last_time=-1
        self.progress=-1

    def reset_evidence(self):
        self.last=None
        self.previous={}

    def step(self, frame):
        self.warning=None
        if self.ended:
            return None
        if frame.get("stage")!=self.field.stage:
            self.reset_evidence()
            raise ValueError("观测与策略的关卡不同")
        t=frame.get("t")
        if not valid_number(t) or t<=self.last_time:
            self.reset_evidence()
            return None
        if t-self.last_time>self.field.cfg.get("gap_s",3):
            self.reset_evidence()
        self.last_time=t
        if frame.get("status")=="result" or frame.get("life")==0:
            self.ended=True
            return None
        if (frame.get("status")!="ok" or frame.get("paused") or frame.get("unidentified_cooldowns")
                or any(type(frame.get(k))!=int or frame[k]<0 for k in ("life","dp","slots","progress"))
                or frame["progress"]<self.progress
                or any(not isinstance(frame.get(k),cls) for k,cls in (("active",dict),("cards",dict),
                       ("enemies",list),("vacant",list),("zones",list)))):
            self.reset_evidence()
            return None
        self.progress=frame["progress"]
        if self.last:
            for token in list(self.sent):
                typ,name=token
                if typ=="Deploy":
                    # An absent card alone may be an occlusion.
                    if all(name in f["active"] or f["cards"].get(name,{}).get("state")=="cooling"
                           for f in (self.last,frame)):
                        self.sent.remove(token)
                elif all(f["active"].get(name,{}).get("ready") is False
                         or f["cards"].get(name,{}).get("state")=="cooling" for f in (self.last,frame)):
                    self.sent.remove(token)
        choices=candidates(self.field,frame)
        prev=self.previous
        self.previous={key(m["action"]):m for m in choices}
        self.last=frame
        for item in choices:
            k=key(item["action"])
            if k[:2] in self.sent or k not in prev:
                continue
            before=prev[k]
            if any(before.get(x)!=item.get(x) for x in ("price","route","cell","card_slot")):
                continue
            self.sent.add(k[:2])
            self.serial+=1
            self.reset_evidence()
            return dict(id=self.serial,stage=self.field.stage,t=t,progress=frame["progress"],
                        observation=frame.get("file"),source=frame.get("source","events"),
                        first_seen=before["observed_at"],confirmation_s=round(t-before["observed_at"],4),
                        **{k:v for k,v in item.items() if k!="observed_at"})
        for item in choices:
            item["observed_at"]=t
            k=key(item["action"])
            if (k[0]=="Deploy" and k[:2] not in self.sent and
                    k not in prev and self.warning is None):
                self.warning=dict(type="warning",stage=self.field.stage,t=t,progress=frame["progress"],
                                  observation=frame.get("file"),route=item["route"],urgent=item["urgent"],
                                  reason="单帧接防信号，待确认。"+item["reason"])
        return None


class SingleWriter:
    """Optional host integration. The host owns the device and confirms execution."""
    def __init__(self, field, send, max_age=.75, ack_timeout=2):
        self.director=Director(field)
        self.send=send
        self.max_age=max_age
        self.pending=None
        self.expires=None
        self.ack_timeout=ack_timeout
        self.stopped=False

    def observe(self, frame, now, *, exclusive=False):
        if self.stopped:
            return None
        if (exclusive is not True or not valid_number(now) or frame.get("status")=="result"
                or frame.get("life")==0 or frame.get("stage")!=self.director.field.stage):
            self.stopped=True
            return None
        if self.pending is not None:
            if now>self.expires:
                self.stopped=True
            return None
        if (not valid_number(now) or not valid_number(frame.get("t")) or not 0<=now-frame["t"]<=self.max_age
                or frame.get("verified") is not True or frame.get("source")!="controller"):
            self.director.reset_evidence()
            return None
        intent=self.director.step(frame)
        if intent:
            self.pending=intent["id"]
            self.expires=now+self.ack_timeout
            try:
                self.send(intent)
            except Exception:
                self.stopped=True
                raise
        return intent

    def confirm(self, intent_id, success, now):
        if (self.stopped or self.pending is None or self.pending!=intent_id or success is not True
                or not valid_number(now) or not self.expires-self.ack_timeout<=now<=self.expires):
            self.stopped=True
            return False
        self.pending=None
        self.director.last_time=now
        self.director.reset_evidence()
        return True
