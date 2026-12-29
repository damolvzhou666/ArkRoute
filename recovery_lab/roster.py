"""Summarize a local roster without assuming skill mastery, trust or modules."""
from .lint import kind


def stats(phase, level):
    frames = phase["attributesKeyFrames"]
    a,b = frames[0],frames[-1]
    if not a["level"] <= level <= b["level"]:
        raise ValueError("快照等级超出该精英阶段")
    ratio = (level-a["level"])/max(1,b["level"]-a["level"])
    return {k:round(v+(b["data"][k]-v)*ratio) for k,v in a["data"].items()
            if k in ("cost","blockCnt","atk","def","maxHp","respawnTime")}


def skill_info(char, index, rank, skills):
    if not index:
        return dict(status="unspecified")
    if type(index)!=int or not 1<=index<=len(char["skills"]):
        return dict(status="invalid")
    entry = char["skills"][index-1]
    req = entry["unlockCond"]
    minimum = (int(str(req["phase"]).split("_")[-1]),req["level"])
    levels = skills.get(entry["skillId"],{}).get("levels",[])
    info = dict(status="locked" if rank<minimum else "available", index=index, minimum=minimum)
    if not levels:
        return dict(info, data_missing=True)
    info.update(name=levels[0]["name"], trigger=levels[0]["skillType"],
                ranges=sorted({s["rangeId"] for s in levels if s.get("rangeId")}))
    # Only time regeneration can be expressed as nominal game seconds.
    times = []
    for level in levels:
        sp = level["spData"]
        if sp["spType"]!="INCREASE_WITH_TIME":
            break
        times.append(max(0,sp["spCost"]-sp["initSp"]))
    else:
        info["base_sp_wait_s"] = [min(times),max(times)]
    return info


def inspect_roster(plan, box, chars, skills, ranges, level=None):
    inventory = box["operators"]
    by_name = {c["name"]:c for k,c in chars.items() if k.startswith("char_")}
    requested = {o["name"]:o.get("skill") for o in plan.get("opers",[])}
    groups = {g["name"] for g in plan.get("groups") or []}
    for action in plan["actions"]:
        if kind(action)=="deploy" and action.get("name"):
            requested.setdefault(action["name"],None)
    units, rows, warnings = {}, [], []
    predefined = (level or {}).get("predefines") or {}
    devices = {x["inst"]["characterKey"] for key in ("tokenInsts","tokenCards")
               for x in predefined.get(key) or []}
    device_names = {key:chars[key]["name"] for key in sorted(devices) if key in chars}
    for name,idx in requested.items():
        own = inventory.get(name)
        char = chars.get(own["id"]) if own else by_name.get(name)
        row = dict(name=name, candidates=[])
        rows.append(row)
        if name in device_names.values() and name not in groups and not own:
            row["status"] = "device"
            warnings.append(f"{name} 为关卡装置，单独核对占位和可用次数。")
            continue
        if name in groups or not char or char.get("name")!=name or char.get("position") not in ("MELEE","RANGED"):
            row["status"] = "group" if name in groups else "unverified"
            warnings.append(f"{name} 可能是分组、特殊单位或缺少资料，不推断属性与替代。")
            continue
        row.update(branch=char["subProfessionId"], profession=char["profession"])
        if not own:
            row["status"] = "absent_from_snapshot"
        else:
            elite,level = own["elite"],own["level"]
            if type(elite)!=int or not 0<=elite<len(char["phases"]):
                raise ValueError(f"{name} 精英阶段无效")
            phase = char["phases"][elite]
            base = stats(phase,level)
            terrain = 1 if char["position"]=="MELEE" else 2
            block = base["blockCnt"] if terrain==1 and row["branch"] not in ("librator","liberator") else 0
            spec = dict(terrain=terrain,phase=elite,block=block,backup=False)
            rid = phase.get("rangeId")
            if rid in ranges:
                spec["range_right"] = ranges[rid]
            units[name] = spec
            skill = skill_info(char,idx,(elite,level),skills)
            row.update(elite=elite,level=level,base=base,block=block,skill=skill,status="keep")
            if skill["status"] in ("invalid","locked"):
                row["status"] = "skill_review"
                warnings.append(f"{name} 快照不满足技能 {idx}，先核对最新练度和作业。")
            elif skill.get("trigger")=="MANUAL" and any(
                    o["name"]==name and o.get("skill_usage")==1 for o in plan.get("opers",[])):
                row["review_timing"] = True
            if row["status"]=="keep" or skill["status"]=="invalid":
                continue
        # Subclass is only a shortlist. Never substitute mechanically or edit the plan.
        for other,entry in inventory.items():
            c = chars.get(entry["id"])
            if (not c or c.get("name")!=other or other in requested or
                any(c.get(k)!=char.get(k) for k in ("position","profession","subProfessionId"))):
                continue
            if entry["elite"]==0 and entry["level"]==1:
                continue
            row["candidates"].append(dict(name=other,elite=entry["elite"],level=entry["level"]))
        row["candidates"].sort(key=lambda x:(-x["elite"],-x["level"],x["name"]))
        del row["candidates"][3:]
        if not own:
            warnings.append(f"快照未见 {name}，请优先核实助战和最新编队。")
    return dict(at=box.get("at"),size=len(inventory),rows=rows,units=units,warnings=warnings,
                device_names=device_names)
