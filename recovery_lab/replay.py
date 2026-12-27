"""Deterministic offline replay with a separate annotation audit."""
from collections import Counter
import json
import re
from pathlib import Path
from time import perf_counter
from .vision import Vision, load
from .lint import check
from .recovery import Tracker, validate


def read(path):
    return Path(path).read_text(encoding="utf-8-sig")


def data(path):
    return json.loads(read(path))


def inspect_labels(s,label):
    idx,*fields,cards=label
    missed=[]
    for k,value in zip(("dp","slots","progress","kills","life"),fields):
        if s.get(k)!=value:
            missed.append(f"{k} {s.get(k)} / {value}")
    for name,expected in cards.items():
        item=s.get("cards",{}).get(name,{})
        actual=item.get("price") or item.get("state")
        if actual!=expected:
            missed.append(f"{name} {actual} / {expected}")
    return dict(frame=idx,errors=missed,card_count=len(cards))


def windows(rows):
    """Only adjacent frames form a window. A window is not an independent rescue."""
    spans=[]
    for row in rows:
        moves=row["moves"]
        if not moves:
            continue
        if spans and spans[-1]["end"]+1==row["index"] and moves==spans[-1]["moves"]:
            spans[-1]["end"]=row["index"]
            spans[-1]["end_progress"]=row["progress"]
            continue
        first={k:row[k] for k in ["index","file","progress","kills","dp","slots","moves","life"]}
        first.update(end=row["index"],end_progress=row["progress"])
        spans.append(first)
    return spans


def run(source,maps,config,annotations,output):
    from .report import render
    cfg=data(config)
    labels=data(annotations) if annotations else {}
    if not cfg["cases"] or any(not re.fullmatch(r"[a-zA-Z0-9_-]+",name) for name in set(cfg["cases"])|set(labels)):
        raise ValueError("录像名只允许英文字母、数字、横线和下划线")
    if any(not re.fullmatch(r"[a-zA-Z0-9_-]+",case["id"]) for case in cfg["cases"].values()):
        raise ValueError("请检查地图标识")
    frames={n:sorted((source/f"run{n}1").glob("*.jpg")) for n in set(cfg["cases"])|set(labels)}
    for n,seq in labels.items():
        if any(not 0<=item[0]<len(frames[n]) for item in seq):
            raise ValueError(f"缺少核验截图 {n}，请核对素材或去掉 --audit")
    cal=cfg["calibration"]
    training={(n,row[0]) for n,rows in cal["numbers"].items() for row in rows}
    training.update((n,i) for n,i,_ in cal["portraits"])
    if any(not frames.get(n) or not 0<=i<len(frames[n]) for n,i in training):
        raise ValueError("校准录像不全，请检查 --source 和镜头序号")
    if any((n,row[0]) in training for n,rows in labels.items() for row in rows):
        raise ValueError("校准与核验帧不得重复")
    v=Vision(cal,frames)
    results={}
    audit={}
    decision_times=[]
    output.mkdir(parents=True,exist_ok=True)
    for name,case in cfg["cases"].items():
        plan=data(source/f"{name}.json")
        matches=list(maps.glob(case["id"]+"-*.json"))
        if len(matches)!=1 or not frames[name]:
            raise ValueError(f"{name} 需要唯一地图和非空录像")
        rules=validate(case,plan,data(matches[0]))
        tracker=Tracker(plan,rules)
        roster={op["name"] for op in plan["opers"]}
        rows=[]
        for i,path in enumerate(frames[name]):
            try:
                s=v.frame(load(path),roster)
            except (OSError,ValueError):
                s={"status":"bad_image"}
            s.update(index=i,file=path.name)
            start=perf_counter()
            s["moves"]=tracker.step(s)
            decision_times.append((perf_counter()-start)*1000)
            rows.append(s)
        audit[name]=[inspect_labels(rows[row[0]],row) for row in labels.get(name,[])]
        (output/f"{name}.jsonl").write_text("".join(json.dumps(row,ensure_ascii=False)+"\n" for row in rows),encoding="utf-8")
        observed=max((s["kills"] for s in rows if s.get("kills") is not None and s["status"]=="ok"),default=None)
        results[name]={"title":case["title"],"size":len(rows),"status":dict(Counter(s["status"] for s in rows)),
                       "uncertain":sum(bool(s.get("unidentified_cooldowns")) for s in rows),
                       "events":tracker.returns,"windows":windows(rows),"lint":check(plan,observed),
                       "note":case.get("note","")}
    for n,seq in labels.items():
        if n not in results and frames[n]:
            audit[n]=[inspect_labels(v.frame(load(frames[n][row[0]]),set()),row) for row in seq]
    summary={"cases":results,"audit":audit,"calibration_frames":len(training),
             "decision_p95_ms":round(sorted(decision_times)[int(len(decision_times)*.95)],4)}
    (output/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    (output/"report.html").write_text(render(summary,source,output),encoding="utf-8")
    return summary
