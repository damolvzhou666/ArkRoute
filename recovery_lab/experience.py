"""Aggregate existing P1 reports locally. Count battles, not repeated findings."""
from collections import Counter, defaultdict
from datetime import datetime
import json


FAMILIES = {
    "部署位": ({"capacity"}, {"full_slots"}),
    "费用等待": ({"cost_gate","impossible_cost"}, {"cost_pending","later_cost"}),
    "技能等待": ({"skill_wait","late_skill"}, {"skill_pending","skill_not_ready"}),
    "击杀门槛": ({"gate_order","kill_gate","impossible_kills"}, {"gate_missed"}),
    "退场与冷却": ({"still_active","redeploy_wait","late_redeploy"}, {"cooldown_before_loss"}),
}


def summarize(files, pre):
    unique, excluded, conflicts = {}, Counter(), set()
    for path in sorted(files):
        try:
            d = json.loads(path.read_text(encoding="utf-8-sig"))
            stage = d["stage"]
            at = datetime.fromisoformat(d["timeline"][0]["at"])
            if not isinstance(stage,str) or not stage:
                raise ValueError
            key = stage,at
            codes = frozenset(f["code"] for f in d["findings"])
            if "capture_fault" in codes:
                excluded["capture_fault"] += 1
                continue
            if d["result"] not in ("failure","victory") or d["mode"] not in ("live","practice"):
                excluded["unknown"] += 1
                continue
            record = (d["mode"],d["result"],codes)
            if key in unique:
                if record!=unique[key]:
                    conflicts.add(key)
                else:
                    excluded["duplicate"] += 1
            else:
                unique[key] = record
        except (KeyError,ValueError,IndexError,TypeError,OSError):
            excluded["invalid"] += 1
    for key in conflicts:
        del unique[key]
        excluded["conflict"] += 1
    patterns = []
    for name,(static,observed) in FAMILIES.items():
        steps = sorted({i["step"] for i in pre["issues"] if i["code"] in static})
        counts = defaultdict(Counter)
        failures = defaultdict(set)
        for (stage,at),(mode,result,codes) in unique.items():
            if not observed.intersection(codes):
                continue
            counts[mode][result] += 1
            if result=="failure":
                failures[mode].add(stage)
        for mode,stats in sorted(counts.items()):
            stages = sorted(failures[mode])
            patterns.append(dict(name=name,mode=mode,failures=stats["failure"],wins=stats["victory"],
                failure_stages=stages,steps=steps,cross_stage=len(stages)>=2,
                relevant=bool(steps and (pre["stage"] in stages or len(stages)>=2))))
    patterns.sort(key=lambda r:(not r["relevant"],-r["failures"],r["name"]))
    return dict(included=len(unique),excluded=dict(excluded),patterns=patterns,
                stages=sorted({k[0] for k in unique}))
