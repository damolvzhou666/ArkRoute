"""Local 1280x720 CN screenshots. Numeric HUD only, no operator inference."""
from pathlib import Path
import json
import numpy as np
from .vision import Vision, fields, hud, load, parts


def main_counter(a, width):
    glyphs = parts(a[18:42, 521:622].min(2) > 145)
    if width + 2 <= len(glyphs) <= width*2 + 1:
        return glyphs[:-width-1], glyphs[-width:]
    return [], []


def calibrate(config, source, target):
    """Compile local reference digits. No raw frames copied into a report."""
    cfg = json.loads(config.read_text(encoding="utf-8-sig"))
    if "calibration" in cfg:
        numbers = cfg["calibration"]["numbers"]
        paths = {n:sorted((source/f"run{n}1").glob("*.jpg")) for n in numbers}
        model = Vision(dict(numbers=numbers, portraits=[]), paths)
        banks, ref = model.digits, model.reference
    else:
        samples = [[], [], []]
        ref = None
        for file, dp, slots, count in cfg["samples"]:
            a = load(source/file)
            if ref is None:
                ref = hud(a)
            digits = main_counter(a, len(str(cfg["total"])))[0]
            for bank, glyphs, value in zip(samples, (*fields(a)[:2], digits), (dp, slots, count)):
                if value is None:
                    continue
                if len(glyphs) != len(str(value)):
                    raise ValueError(f"校准标签与画面不符 {file} {value}")
                bank.extend((int(d), g, w) for d,(g,w) in zip(str(value), glyphs))
        banks = [tuple(np.array(col) for col in zip(*bank)) for bank in samples]
    for name, bank in zip(("费用","空位","进度"),banks):
        if not bank or len(set(bank[0])) < 2:
            raise ValueError(f"{name} 缺少可区分的数字样本")
        if name != "空位" and set(bank[0]) != set(range(10)):
            raise ValueError(f"{name} 需要覆盖 0 至 9")
    data = {f"b{i}_{k}":v for i,b in enumerate(banks) for k,v in enumerate(b)}
    for label in ("failure","victory"):
        if cfg.get(label):
            data[label] = banner(load(source/cfg[label]), label)
            if data[label].sum() < 1000:
                raise ValueError(f"请核实结算样本 {label}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as out:
        np.savez_compressed(out, ref=ref, **data)


def banner(a, label):
    crop = a[297:422,25:475] if label=="failure" else a[176:282,50:354]
    return crop.min(2) > 178


class Reader:
    read = Vision.read

    def __init__(self, profile, total):
        if not 1 <= total <= 999:
            raise ValueError("请指定关卡目标总数 1–999")
        self.total = total
        with np.load(profile, allow_pickle=False) as data:
            self.reference = data["ref"]
            self.digits = [tuple(data[f"b{i}_{k}"] for k in range(3)) for i in range(3)]
            self.banners = {k:data[k] for k in ("failure","victory") if k in data}

    def scan(self, a):
        if (hud(a) != self.reference).mean() > .105:
            for label, mask in self.banners.items():
                candidate = banner(a, label)
                if (candidate & mask).sum()/max(1,(candidate | mask).sum()) > .80:
                    if label=="victory":
                        # The title also appears after a failure. Require a lit medal.
                        star = a[292:350,71:129].astype(int)
                        lit = (star[:,:,2]>165)&(star[:,:,1]>125)&(star[:,:,2]-star[:,:,0]>85)
                        if lit.sum()<500:
                            continue
                    return dict(status="result", result=label)
            return dict(status="no_hud")
        money, slots, _ = fields(a)
        dp, free = self.read(money,0), self.read(slots,1)
        number, denominator = main_counter(a, len(str(self.total)))
        count = self.read(number,2)
        if self.read(denominator,2) != self.total or count is None or count > self.total:
            count = None
        red = a[18:43,735:791].astype(int)
        life = self.read(parts((red[:,:,0]-red[:,:,1]>40)&(red[:,:,0]>145)),2)
        if life is not None and life > 10:
            life = None
        panel = (a[250:460,15:116].min(2)>170).sum() > 450
        row = dict(status="overlay" if panel else "ok", hud_visible=True,
                   life=life, progress=count, dp=dp if dp is not None and dp <= 999 else None,
                   slots=free if free is not None and free <= 10 else None)
        if panel:
            glyphs = parts(a[453:478,794:879].min(2)>145)
            if len(glyphs) in (4,5):
                current, limit = self.read(glyphs[:-3],2), self.read(glyphs[-2:],2)
                if current is not None and limit and current <= limit:
                    row["sp"] = [current, limit]
        return row


def scan_directory(folder, profile, total):
    reader = Reader(profile, total)
    files = sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in (".jpg",".jpeg",".png"))
    if not files:
        raise ValueError("没有可分析的截图")
    for index, file in enumerate(files):
        try:
            row = reader.scan(load(file))
        except OSError:
            row = dict(status="bad_image")
        yield dict(index=index, file=file.name, **row)
