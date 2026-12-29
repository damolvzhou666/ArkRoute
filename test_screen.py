"""Small generated bitmaps test the HUD reader without any game assets."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from recovery_lab.screen import calibrate, Reader, scan_directory
except ImportError:
    np=None


@unittest.skipIf(np is None,"install the optional screenshot dependencies")
class ScreenTest(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.path=self.folder/"profile.npz"
        self.blank=Image.new("RGB",(1280,720))
        self.font=ImageFont.load_default()

    def paint(self, label, x, y, image, color="white"):
        for i,ch in enumerate(str(label)):
            if ch=="/":
                ImageDraw.Draw(image).line((x+i*12+6,y,x+i*12+2,y+13),fill="white",width=3)
                continue
            symbol=Image.new("L",(22,22))
            ImageDraw.Draw(symbol).text((0,0),ch,font=self.font,fill=255)
            symbol=symbol.crop(symbol.getbbox()).resize((9,14))
            image.paste(color,(x+i*12,y,x+i*12+9,y+14),symbol)

    def sample(self,dp,free,num):
        im=self.blank.copy()
        self.paint(dp,1200,506,im)
        self.paint(free,1240,554,im)
        self.paint(str(num)+"/32",535,21,im)
        self.paint(3,750,21,im,"red")
        ImageDraw.Draw(im).rectangle((1081,553,1210,570),fill="white")
        return im

    def test_local_calibration(self):
        frames=self.folder/"frames"
        frames.mkdir()
        labels=[]
        for i in range(10):
            name=f"frame{i}.png"
            self.sample(i,i,i).save(frames/name)
            labels.append([name,i,i,i])
        for name,rect in (("failure",(30,300,200,370)),("victory",(55,182,205,255))):
            im=self.blank.copy()
            ImageDraw.Draw(im).rectangle(rect,fill="white")
            im.save(frames/f"{name}.png")
        config=self.folder/"annotations.json"
        config.write_text(json.dumps(dict(samples=labels,total=32,failure="failure.png",victory="victory.png")))
        calibrate(config,frames,self.path)
        reader=Reader(self.path,32)
        row=reader.scan(np.asarray(self.sample(52,4,21)))
        self.assertEqual([row[k] for k in ("progress","dp","slots","life")],[21,52,4,3])
        self.assertEqual(reader.scan(np.asarray(im))["status"],"no_hud")
        ImageDraw.Draw(im).rectangle((76,300,125,340),fill="cyan")
        self.assertEqual(reader.scan(np.asarray(im))["result"],"victory")
        rows=list(scan_directory(frames,self.path,32))
        self.assertEqual(sum(r.get("result")=="failure" for r in rows),1)

    def test_realtime_observer_and_midnight(self):
        from recovery_lab.watch import images, matches
        from unittest.mock import patch
        im=self.blank.copy()
        ImageDraw.Draw(im).rectangle((10,10,29,29),fill="yellow")
        s=dict(color="yellow",rect=[10,10,20,20],fraction=.8)
        self.assertTrue(matches(np.asarray(im),s))
        self.assertFalse(matches(np.asarray(im),dict(s,color="red")))
        for name in ("235959_500000.jpg","000000_500000.jpg"):
            im.save(self.folder/name)
        seq=list(images(self.folder))
        self.assertEqual(seq[1][1]-seq[0][1],1)
        fresh=self.folder/"000001_500000.jpg"
        def new_image(_):
            if not fresh.exists():
                im.save(fresh)
        with patch("recovery_lab.watch.time.sleep",side_effect=new_image):
            generator=images(self.folder,follow=True,idle=1)
            self.assertEqual(next(generator)[0],fresh)
            generator.close()
