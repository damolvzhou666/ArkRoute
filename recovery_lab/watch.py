"""Advisory screenshot adapter. Inferred vacancies are never verified inputs."""
from pathlib import Path
from datetime import datetime
import time
import numpy as np
from .screen import Reader
from .vision import load, portrait, parts
from .tactics import cell


def crop(a, rect):
    x,y,w,h=rect
    if any(type(v)!=int or v<0 for v in rect) or not w or not h or x+w>1280 or y+h>720:
        raise ValueError(f"识别区域越界 {rect}")
    return a[y:y+h,x:x+w].astype("int16")


def matches(a, sensor):
    patch=crop(a,sensor["rect"])
    r,g,b=patch.transpose(2,0,1)
    if sensor["color"]=="red":
        mask=(r>110)&(r-g>72)&(r-b>55)
    elif sensor["color"]=="warning":
        mask=(r>53)&(r-g>29)&(r-b>25)
    elif sensor["color"]=="yellow":
        mask=(r>190)&(g>145)&(b<95)
    else:
        raise ValueError("只支持 red、warning 或 yellow 区域")
    if not 0<sensor["fraction"]<=1:
        raise ValueError("颜色占比须在 (0,1] 内")
    return float(mask.mean())>=sensor["fraction"]


class Observer:
    def __init__(self,field,profile,root):
        self.field=field
        self.sensors=field.cfg["sensors"]
        self.reader=Reader(profile,field.cfg["total"])
        self.refs=[]
        self.icons=[]
        self.empty=[]
        self.root=Path(root)
        for ref in self.sensors.get("cards",[]):
            if ref["name"] not in field.units or not 0<=ref["slot"]<10:
                raise ValueError("请检查卡片样本")
            self.refs.append((ref,*portrait(load(self.root/ref["image"]),ref["slot"])[:2]))
        for ref in self.sensors.get("operators",[]):
            self.icons.append((ref,crop(load(self.root/ref["image"]),ref["rect"])))
        for ref in self.sensors.get("empty",[]):
            self.empty.append((ref,crop(load(self.root/ref["image"]),ref["rect"])))

    def read_cards(self,a):
        found={}
        for slot in range(10):
            full,rim,red,x=portrait(a,slot)
            cooling=red>.60
            ranked={}
            for ref,fr,rr in self.refs:
                if cooling!=bool(ref.get("cooling")):
                    continue
                name=ref["name"]
                score=float(rim@rr if cooling else full@fr)
                ranked[name]=max(score,ranked.get(name,-1))
            if not ranked:
                continue
            best=sorted(ranked,key=ranked.get,reverse=True)
            name=best[0]
            score=ranked[name]
            if score<(.78 if cooling else .93) or (len(best)>1 and score-ranked[best[1]]<.05):
                continue
            price=None if cooling else self.reader.read(parts(a[604:622,x+1:x+30].min(2)>149),2)
            state="cooling" if cooling else "ready" if price else "dim"
            if name in found:
                found[name]=dict(state="unknown")
            else:
                found[name]=dict(state=state,score=round(score,4),slot=slot,price=price)
        return found

    def scan(self,file,t):
        try:
            a=load(file)
        except OSError:
            return dict(stage=self.field.stage,t=t,status="bad_image")
        row=self.reader.scan(a)
        row.update(t=t,file=file.name,stage=self.field.stage,source="screen",verified=False)
        if row["status"]!="ok":
            return row
        zones=[s["zone"] for s in self.sensors.get("danger",[]) if matches(a,s)]
        enemies=[dict(route=s["route"],cell=s["cell"],air=s.get("air",False))
                 for s in self.sensors.get("threat",[]) if matches(a,s)]
        active={}
        for ref,icon in self.icons:
            if np.abs(crop(a,ref["rect"])-icon).mean()<=ref.get("max_error",12):
                active[ref["name"]]=dict(cell=ref["cell"],face=ref["face"],
                                         ready=bool(ref.get("ready") and matches(a,ref["ready"])))
        cards=self.read_cards(a)
        vacant=[s["cell"] for s,patch in self.empty
                if np.abs(crop(a,s["rect"])-patch).mean()<=s.get("max_error",10)]
        for rule in self.sensors.get("vacated_by",[]):
            # A cooldown cannot rule out a subsequent replacement. Shadow advice only.
            if cards.get(rule["name"],{}).get("state")=="cooling":
                vacant.append(list(cell(rule["cell"])))
        row.update(active=active,cards=cards,zones=zones,enemies=enemies,vacant=vacant)
        return row


def images(folder,follow=False,idle=30):
    """Listen for completed files. Never replay a backlog as live state."""
    if not folder.is_dir():
        raise ValueError("截图目录不存在")
    def files():
        return [f for f in folder.iterdir() if f.suffix.lower() in (".jpg",".png",".jpeg")]
    if not follow:
        frames=sorted(files())
        if not frames:
            raise ValueError("截图目录为空")
        timed=[]
        for f in frames:
            try:
                dt=datetime.strptime(f.stem,"%H%M%S_%f")
                timed.append(((dt-datetime(1900,1,1)).total_seconds(),f))
            except ValueError:
                raise ValueError("回放文件名须为 HHMMSS_微秒.jpg") from None
        cut=next((i+1 for i in range(len(timed)-1) if timed[i+1][0]-timed[i][0]>43200),0)
        for t,f in timed[cut:]+timed[:cut]:
            yield f,t+(86400 if cut and t<timed[cut][0] else 0)
        return
    seen=set(files())
    last=time.monotonic()
    while time.monotonic()-last<idle:
        fresh=set(files())-seen
        if not fresh:
            time.sleep(.05)
            continue
        seen.update(fresh)
        try:
            f=max(fresh,key=lambda p:p.stat().st_mtime_ns)
            stat=f.stat()
            time.sleep(.04)
            if not stat.st_size or f.stat().st_size!=stat.st_size:
                seen.discard(f)
                continue
            if time.time()-stat.st_mtime>1:
                continue
        except OSError:
            continue
        last=time.monotonic()
        yield f,last
