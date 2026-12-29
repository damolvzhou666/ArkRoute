"""Tests for route choices, frame continuity and the host boundary."""
from pathlib import Path
import json
import unittest

from recovery_lab.tactics import Field, advise
from recovery_lab.director import Director, SingleWriter, candidates

BASE=Path(__file__).parent/"examples"


def config():
    return json.loads((BASE/"strategy.json").read_text(encoding="utf8"))


def sample():
    return [json.loads(s) for s in (BASE/"strategy-stream.ndjson").read_text(encoding="utf8").splitlines()]


def scene(t=1,**kw):
    f=sample()[-1]
    f.update(source="controller",verified=True,t=t)
    f.update(kw)
    return f


class TacticalTest(unittest.TestCase):
    def setUp(self):
        self.field=Field(config())

    def test_map(self):
        with self.assertRaises(ValueError):
            Field(config(),dict(stageId="other"))
        with self.assertRaises(ValueError):
            Field(config(),dict(stageId="demo_02",tiles=[[{"buildableType":2}]*5]))
        with self.assertRaises(ValueError):
            self.field.hazards(["unknown"])

    def test_position(self):
        pos=self.field.best("术师丁","下路")
        self.assertEqual(pos["face"],"Up")
        self.assertEqual(len(pos["covered"]),3)
        self.assertIsNone(self.field.best("术师丁","下路",{(2,1)}))

    def test_preflight_link(self):
        p=json.loads((BASE/"diagnostic-plan.json").read_text(encoding="utf8"))
        notes=advise(self.field,p)["notes"]
        self.assertIn("sequence",[n["code"] for n in notes])
        self.assertTrue(all(m["cell"]==[1,0] for n in notes for m in n.get("options",[])))
        with self.assertRaises(ValueError):
            advise(self.field,p,{"stage":"wrong"})

    def test_prior_occupant(self):
        c=config()
        c["spots"].append(dict(cell=[3,1],terrain=2))
        c["objectives"]=[dict(route="下路",role="damage",units=["术师丁"],zones=["炮击"])]
        p=dict(stage_name=c["stage"],actions=[dict(name="医疗丙",location=[3,1]),
                                              dict(name="术师丁",location=[2,1],direction="Up")])
        a=advise(Field(c),p)
        self.assertIsNone(a["notes"][0]["option"])
        p["actions"].insert(1,dict(type="Retreat",location=[3,1]))
        self.assertEqual(advise(Field(c),p)["notes"][0]["option"]["cell"],[3,1])

    def test_compare_midnight(self):
        p=json.loads((BASE/"diagnostic-plan.json").read_text(encoding="utf8"))
        report=dict(stage="demo_02",timeline=[dict(at="2025-12-01T23:59:44",end="2025-12-02T00:01:04")],
                    first_loss=dict(code="life_loss",at="2025-12-02T00:00:02"))
        d=dict(source="screen",stage="demo_02",observation="235959_500000.jpg",reason="test",
               action=dict(type="Skill",name="术师丁"))
        self.assertEqual(advise(self.field,p,report,[d])["notes"][0]["lead_wall_s"],2.5)
        d["observation"]="000003_000000.jpg"
        self.assertEqual(advise(self.field,p,report,[d])["notes"][0]["code"],"late_signal")
        d["observation"]="010000_000000.jpg"
        with self.assertRaises(ValueError):
            advise(self.field,p,report,[d])

    def test_data_range(self):
        cfg=config()
        cfg["units"]["术师丁"].pop("range_right")
        cfg["units"]["术师丁"]["phase"]=0
        db={"chars":{"x":{"name":"术师丁","rangeId":["n"]}},"ranges":{"n":[[1,0]]}}
        self.assertEqual(Field(cfg,battle_data=db).best("术师丁","下路")["covered"],[[2,0]])


class DirectorTests(unittest.TestCase):
    def setUp(self):
        self.field=Field(config())
        self.engine=Director(self.field)

    def test_demo(self):
        out=[i for f in sample() if (i:=self.engine.step(f))]
        self.assertEqual([i["action"]["type"] for i in out],["Skill","Deploy"])
        self.assertAlmostEqual(out[0]["t"],2)
        self.assertEqual(out[1]["action"]["location"],[1,0])

    def test_first_frame_only_warns(self):
        self.assertIsNone(self.engine.step(scene()))
        self.assertNotIn("action",self.engine.warning)
        self.assertIsNone(self.engine.step(scene(1.2,slots=0)))
        self.assertIsNone(self.engine.warning)
        self.assertIsNone(self.engine.step(scene(2)))
        result=self.engine.step(scene(2.3))
        self.assertEqual(result["confirmation_s"],.3)
        self.assertEqual(result["first_seen"],2)

    def test_skill_rearm(self):
        f=sample()[4]
        out=[]
        for i,state in enumerate([True,True,True,True,False,False,True,True]):
            f=sample()[4]
            f["t"]=i
            f["active"]["术师丁"]["ready"]=state
            if self.engine.step(f):
                out.append(i)
        self.assertEqual(out,[1,7])

    def test_no_blind_skill(self):
        for f in sample()[:4]:
            self.assertFalse(candidates(self.field,f))
        f=sample()[4]
        f["active"]["术师丁"]["face"]="Down"
        self.assertFalse(candidates(self.field,f))
        f=sample()[4]
        f["active"]["术师丁"]["ready"]=False
        self.assertFalse(candidates(self.field,f))

    def test_ammo_and_warmup(self):
        f=sample()[0]
        u=self.field.units["术师丁"]
        u["skill"]={"kind":"ammo"}
        self.assertFalse(candidates(self.field,f))
        u["skill"]={"kind":"warmup"}
        self.assertTrue(candidates(self.field,f))
        f["active"]["术师丁"]["activated"]=True
        self.assertFalse(candidates(self.field,f))

    def test_defense_and_dp(self):
        f=scene(enemies=[],active={"重装乙":dict(ready=True,cell=[1,0],hp_ratio=.25,under_attack=True)})
        self.assertEqual(candidates(self.field,f)[0]["action"]["name"],"重装乙")
        f=scene(enemies=[],active={"先锋甲":dict(ready=True,cell=[1,0])})
        self.assertFalse(candidates(self.field,f))
        f["dp"]=12
        self.assertTrue(candidates(self.field,f))

    def test_no_slot_dp_or_cell(self):
        for kw in (dict(slots=0),dict(dp=9),dict(vacant=[]),dict(lock_block=1),
                   dict(vacant=[[2,0]]),dict(active={"其他":dict(cell=[1,0])})):
            self.assertFalse(candidates(self.field,scene(**kw)))

    def test_avoid_passed_enemy_and_air(self):
        for e in [dict(cell=[1,0]),dict(air=True),dict(unblockable=True),dict(weight=2)]:
            f=scene(zones=[],vacant=[[2,0]])
            f["enemies"][0].update(e)
            self.assertFalse(candidates(self.field,f))

    def test_prefer_emergency(self):
        f=scene(zones=[],vacant=[[1,0]],active={"术师丁":dict(cell=[2,1],face="Up",ready=True)})
        self.assertEqual([a["action"]["type"] for a in candidates(self.field,f)],["Deploy","Skill"])
        f["active"]["重装乙"]=dict(cell=[1,0],block=3)
        self.assertEqual([a["action"]["type"] for a in candidates(self.field,f)],["Skill"])

    def test_unknown_and_cooldown(self):
        for kw in (dict(state="cooling"),dict(score=.64),dict(price=None),dict(score=float("nan"))):
            f=scene()
            f["cards"]["先锋甲"].update(kw)
            self.assertFalse(candidates(self.field,f))

    def test_resource_reserve(self):
        f=scene(dp=11,zones=[])
        f["enemies"][0]["cell"]=[3,0]
        self.assertFalse(candidates(self.field,f))
        f["enemies"][0]["cell"]=[2,0]
        self.assertTrue(candidates(self.field,f))

    def test_discontinuities(self):
        for mid in (scene(1.1,status="overlay"),scene(1.1,paused=True),scene(1.1,progress=0),
                    scene(.8),scene(1.1,dp=None),scene(1.1,unidentified_cooldowns=1)):
            d=Director(self.field)
            self.assertIsNone(d.step(scene()))
            self.assertIsNone(d.step(mid))
            self.assertIsNone(d.step(scene(1.2)))
        self.engine.step(scene(1))
        self.assertIsNone(self.engine.step(scene(4)))
        self.assertIsNotNone(self.engine.step(scene(4.1)))

    def test_repeat_and_rearm(self):
        self.assertIsNone(self.engine.step(scene()))
        self.assertIsNotNone(self.engine.step(scene(2)))
        for i in (3,4,5):
            self.assertIsNone(self.engine.step(scene(i)))
        for i in (6,7):
            self.engine.step(scene(i,cards={"先锋甲":{"state":"cooling"}}))
        self.assertIsNone(self.engine.step(scene(8)))
        self.assertIsNotNone(self.engine.step(scene(9)))
        self.engine.step(scene(10,status="result"))
        self.assertTrue(self.engine.ended)

    def test_card_changes(self):
        self.engine.step(scene(1))
        f=scene(2)
        f["cards"]["先锋甲"]["price"]=15
        self.assertIsNone(self.engine.step(f))
        with self.assertRaises(ValueError):
            self.engine.step(scene(3,stage="other"))

    def test_writer(self):
        sent=[]
        w=SingleWriter(self.field,sent.append)
        for t in [1,1.2,1.4,1.6]:
            w.observe(scene(t),t,exclusive=True)
        self.assertEqual(len(sent),1)
        self.assertTrue(w.confirm(1,True,1.7))
        self.assertFalse(w.confirm(1,True,1.8))
        self.assertTrue(w.stopped)

    def test_writer_reject(self):
        sent=[]
        for kw in (dict(source="screen"),dict(verified=False),dict(t=0)):
            w=SingleWriter(self.field,sent.append)
            for i in (2,3):
                w.observe(scene(**kw),i,exclusive=True)
        self.assertFalse(sent)
        w=SingleWriter(self.field,sent.append)
        w.observe(scene(),1)
        self.assertTrue(w.stopped)

    def test_ack_timeout(self):
        w=SingleWriter(self.field,lambda d:None)
        w.observe(scene(),1,exclusive=True)
        w.observe(scene(2),2,exclusive=True)
        w.observe(scene(5),5,exclusive=True)
        self.assertTrue(w.stopped)
        self.assertFalse(w.confirm(1,True,5))

    def test_device_exception(self):
        def fail(action):
            raise RuntimeError("unavailable")
        w=SingleWriter(self.field,fail)
        w.observe(scene(),1,exclusive=True)
        with self.assertRaises(RuntimeError):
            w.observe(scene(2),2,exclusive=True)
        self.assertTrue(w.stopped)
