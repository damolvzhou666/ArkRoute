"""Conservative, location-aware static checks for MAA Copilot files."""

ALIASES = {"部署":"deploy","撤退":"retreat","技能":"skill","技能用法":"skillusage","摆完挂机":"skilldaemon"}


def kind(action):
    name = action.get("type","Deploy").lower()
    return ALIASES.get(name,name)


def check(plan, observed_kills=None):
    actions = plan["actions"]
    warnings = []
    def warn(idx,code,detail):
        warnings.append({"step":idx+1, "code":code,"detail":detail})
    occupied = {}
    deployed = set()
    first = {}
    for i,a in enumerate(actions):
        typ = kind(a)
        name = a.get("name","?")
        loc = tuple(a.get("location",[]))
        if observed_kills is not None and a.get("kills",0)>observed_kills:
            warn(i,"not_reached",f"{name} 需要 {a['kills']} 杀，本段录像最高识别 {observed_kills} 杀，未见达到条件")
        if a.get("elapsed_time",0) and not any(kind(d) in ("resetstopwatch","重置全局计时器") for d in actions[:i]):
            warn(i,"clock_missing","使用全局时间前未见计时器重置")
        next_deploy = next((j for j in range(i+1,len(actions)) if kind(actions[j])=="deploy"),None)
        if next_deploy is not None:
            dst = actions[next_deploy].get("name","?")
            if a.get("costs",0)>=50:
                warn(i,"cost_gate",f"{name} 等待 {a['costs']} 费，后面的 {dst} 可能被延迟")
            if a.get("kills",0) and a.get("timeout",-1)<0:
                warn(i,"kill_gate",f"等待 {a['kills']} 杀可能推迟 {dst}，核实波次")
            if typ=="skill" and a.get("timeout",-1)<0:
                warn(i,"skill_wait",f"{name} 等待技能就绪可能推迟 {dst}")
        if typ=="deploy":
            if loc in occupied and name!=occupied[loc]:
                warn(i,"cell_overlap",f"{loc} 原计划有 {occupied[loc]}，核实是否已离场")
            if name in deployed and a.get("timeout",-1)<0:
                warn(i,"redeploy_wait",f"{name} 重复部署，核实冷却和等待时限")
            if loc:
                occupied[loc]=name
                first.setdefault(name,a)
            deployed.add(name)
        elif typ=="retreat":
            occupied={p:n for p,n in occupied.items() if (p!=loc if loc else n!=name)}
        elif typ=="skilldaemon":
            if i+1<len(actions):
                warn(i,"after_daemon","挂机后的动作在正常战斗中不可达")
            if not any(sum(kind(d)=="deploy" and d.get("name")==op for d in actions[:i])>1 for op in first):
                warn(i,"no_recovery","进入挂机前未见同名再部署，检查是否需要备用方案")
    return warnings
