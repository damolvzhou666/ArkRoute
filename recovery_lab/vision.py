"""Calibrate from local reference frames, then identify the fixed 720p CN HUD."""
from pathlib import Path
import numpy as np
from PIL import Image


def load(path: Path):
    with Image.open(path) as image:
        if image.size != (1280, 720):
            raise ValueError("当前只适配 1280×720 战斗画面")
        return np.asarray(image.convert("RGB"))


def parts(mask):
    """Connected x-runs of text, rejecting isolated edge noise."""
    cols = np.flatnonzero(mask.any(axis=0))
    out = []
    for run in np.split(cols, np.flatnonzero(np.diff(cols) > 1)+1):
        if len(run) < 2:
            continue
        piece = mask[:, run[0]:run[-1]+1]
        rows = np.flatnonzero(piece.any(axis=1))
        if rows[-1] - rows[0] < 9:
            continue
        piece = piece[rows[0]:rows[-1]+1]
        glyph = Image.fromarray(piece.astype("uint8") * 255).resize((14, 20), Image.Resampling.BILINEAR)
        out.append((np.asarray(glyph, dtype="f")/255, piece.shape[1]/piece.shape[0]))
    return out


def fields(a):
    dp = parts(a[496:537,1198:1280].min(2)>155)
    slots = parts(a[553:572,1237:1270].min(2)>145)
    count = parts(a[20:40,615:724].min(2)>145)
    return dp, slots, count[:-4] if len(count) in (5,6,7) else []


def portrait(a, slot):
    x = round(1220.8 - 118.55*slot)
    crop = a[628:708,x-52:x+52]
    # Use Y features on the edges even through the red cooldown overlay.
    small = np.asarray(Image.fromarray(crop).convert('L').resize((20,16)),dtype="f")
    outside = np.ones((16,20), bool)
    outside[0:15,3:17] = False
    def unit(p):
        p = p.ravel() - p.mean()
        return p / max(np.linalg.norm(p),1)
    red = float((crop[:,:,0].astype('i')-crop[:,:,1]>42).mean())
    return unit(small), unit(small[outside]), red, x


def hud(a):
    return a[552:573,1080:1233].min(2)>165


class Vision:
    def __init__(self, config, paths):
        self.digits = [[] for _ in range(3)]
        self.refs = []
        self.reference = None
        for case, rows in config["numbers"].items():
            for index, *labels in rows:
                a = load(paths[case][index])
                if self.reference is None:
                    self.reference = hud(a)
                for bank, glyphs, value in zip(self.digits, fields(a), labels):
                    if len(glyphs) != len(str(value)):
                        raise ValueError(f"校准不匹配 {case} {index} {value}")
                    bank.extend((int(d),g,w) for d,(g,w) in zip(str(value),glyphs))
        for case,index,names in config["portraits"]:
            a = load(paths[case][index])
            for slot, name in enumerate(names):
                if name:
                    self.refs.append((name,*portrait(a,slot)[:2]))
        self.digits = [tuple(np.array([r[i] for r in bank]) for i in range(3))
                       for bank in self.digits]

    def read(self, glyphs, bank, limit=.185):
        if not glyphs:
            return None
        labels, shapes, ratios = self.digits[bank]
        value = 0
        for img, width in glyphs:
            err = ((shapes-img)**2).mean((1,2)) + .38*(ratios-width)**2
            best = int(err.argmin())
            if err[best] > limit or np.min(err[labels != labels[best]]) - err[best] < .009:
                return None
            value = value*10 + int(labels[best])
        return value

    def cards(self,a,roster):
        cards = {}
        uncertain = 0
        for slot in range(10):
            image, edge, red, x = portrait(a,slot)
            cooling = red > .60
            ranked = {}
            for name, full, rim in self.refs:
                if name in roster:
                    score = float(edge@rim if cooling else image@full)
                    ranked[name] = max(ranked.get(name,-1),score)
            best = sorted(ranked,key=ranked.get,reverse=True)
            if not best:
                break
            name = best[0]
            threshold = .48 if cooling else .79
            if ranked[name] < threshold or (len(best)>1 and ranked[name]-ranked[best[1]] < .05):
                if cooling:
                    uncertain += 1
                continue
            # A bright, readable cost is required to recommend a deployment.
            money = a[604:622,x+1:x+30].min(2)
            price = None if cooling else self.read(parts(money>149),2)
            state = "cooling" if cooling else "ready" if price else "dim"
            if name in cards:
                cards[name] = {"state":"unknown","price":None}
                continue
            cards[name] = {"state":state, "price":price, "slot":slot, "score":round(ranked[name],3)}
        return cards, uncertain

    def frame(self,a,roster):
        if (hud(a) != self.reference).mean() > .105:
            return {"status":"no_hud"}
        dp, slots, progress = [self.read(seq,i) for i,seq in enumerate(fields(a))]
        if (dp is None or dp>999 or slots is None or slots>10 or progress is None or progress>400):
            return {"status":"unreadable","dp":dp,"slots":slots,"progress":progress}
        # Pause control dims when a skill or a deployment is selected.
        if ((a[36:71,1180:1234].min(2)>194).sum() < 300
                or (a[250:460,15:116].min(2)>170).sum() > 450):
            return {"status":"overlay","dp":dp,"slots":slots,"progress":progress}
        kills = self.read(parts(a[20:41,450:521].min(2)>145),2)
        red = a[20:42,833:871].astype('i')
        life = self.read(parts((red[:,:,0]-red[:,:,1]>35)&(red[:,:,0]>152)),2)
        if kills is not None and kills > progress:
            kills = None
        if life is not None and life > 10:
            life = None
        cards, uncertain = self.cards(a,roster)
        return {"status":"ok","dp":dp,"slots":slots,"progress":progress,"kills":kills,"life":life,
                "cards":cards,"unidentified_cooldowns":uncertain}
