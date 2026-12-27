"""Pure tests use synthetic operators and never touch the game."""
from copy import deepcopy
import unittest

from recovery_lab.lint import check
from recovery_lab.recovery import Tracker, propose, validate


def card(price=24,state="ready"):
    return dict(state=state,price=price if state=="ready" else None,score=.97)


def frame(i,dp=68,slots=4):
    return dict(index=i,status="ok",life=10,progress=i,slots=slots,dp=dp,
                cards={"a":card(24),"b":card(27),"c":card(48)})


def rule(name,cell):
    return dict(use=name,loss=name,face="Up",cell=[cell,0],terrain=1,
                why="test",priority=9-cell)


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.rules=[rule(name,i) for i,name in enumerate("abc")]
        self.plan={"stage_name":"demo","actions":[
            dict(type="Deploy",location=r["cell"],name=r["use"],direction="Up") for r in self.rules]}
        self.board={"stageId":"demo","tiles":[[{"buildableType":1} for _ in self.rules]]}

    def moves(self,now,previous=None):
        return propose(now,previous or now,set("abc"),set(),self.rules)

    def test_sum(self):
        moves=self.moves(frame(1))
        self.assertEqual([m["name"] for m in moves],["a","b"])
        self.assertEqual(sum(m["price"] for m in moves),51)

    def test_dp_and_capacity(self):
        self.assertFalse(self.moves(frame(1,23)))
        self.assertFalse(self.moves(frame(1,slots=0)))
        self.assertEqual(len(self.moves(frame(1,slots=1))),1)
        self.assertEqual(len(self.moves(frame(1),frame(0,25))),1)

    def test_dark_cooldown_and_unknown(self):
        f=frame(1)
        f["cards"]={"a":card(state="dim"),"b":card(state="cooling"),"c":card(state="unknown")}
        self.assertFalse(self.moves(f))

    def test_uncertain(self):
        for key,value in [("life",0),("life",None),("status","overlay"),("unidentified_cooldowns",1)]:
            f=frame(1)
            f[key]=value
            self.assertFalse(self.moves(f))

    def test_confidence_and_price(self):
        f=frame(1)
        f["cards"]["a"]["score"]=.42
        f["cards"]["b"]["price"]=8
        del f["cards"]["c"]
        self.assertFalse(self.moves(f,frame(0)))

    def test_position_and_duplicate(self):
        self.rules[1]["cell"]=self.rules[0]["cell"]
        self.rules[2]["use"]="a"
        self.assertEqual(len(self.moves(frame(1,99))),1)

    def test_terrain_and_map(self):
        case=dict(id="demo",rules=self.rules)
        validate(case,self.plan,self.board)
        for bad in [dict(stageId="other"), dict(tiles=[[{"buildableType":2}]]),dict(tiles=[])]:
            with self.assertRaises(ValueError):
                validate(case,self.plan,{**self.board,**bad})

    def test_occupied(self):
        self.rules[0]["cell"]=[1,0]
        with self.assertRaises(ValueError):
            validate(dict(id="demo",rules=self.rules),self.plan,self.board)

    def test_wait_for_two_frames(self):
        t=Tracker(self.plan,self.rules)
        for i in range(2):
            f=frame(i)
            f["cards"]["a"]=card(state="cooling")
            self.assertFalse(t.step(f))
        self.assertFalse(t.step(frame(2)))
        self.assertEqual(t.step(frame(3))[0]["name"],"a")
        self.assertEqual(len(t.returns),1)
        self.assertFalse(t.step(frame(0)))

    def test_planned_retreat(self):
        self.plan["actions"].append(dict(type="Retreat",name="a"))
        t=Tracker(self.plan,self.rules)
        for i in range(2):
            f=frame(i)
            f["cards"]["a"]=card(state="cooling")
            t.step(f)
        self.assertTrue(t.returns[0]["planned"])
        t.step(frame(2))
        self.assertFalse(t.step(frame(3)))

    def test_overlay_breaks_confirmation(self):
        t=Tracker(self.plan,self.rules)
        f=frame(1)
        f["cards"]["a"]=card(state="cooling")
        t.step(f)
        t.step(dict(status="no_hud"))
        t.step(deepcopy(f))
        self.assertFalse(t.lost)

    def test_stale_loss(self):
        t=Tracker(self.plan,self.rules)
        t.lost.add("a")
        for i in range(3):
            f=frame(i)
            del f["cards"]["a"]
            t.step(f)
        self.assertFalse(t.lost)

    def test_lint(self):
        self.plan["actions"].insert(0,dict(type="撤退",name="x",costs=90))
        self.plan["actions"] += [dict(type="SkillUsage",kills=250,name="b"),
                                  dict(type="摆完挂机"),dict(type="部署",name="d",location=[0,0])]
        warnings={w["code"] for w in check(self.plan,229)}
        self.assertTrue({"cost_gate","after_daemon","cell_overlap","not_reached","no_recovery"} <= warnings)

    def test_release_cell(self):
        self.plan["actions"].extend([dict(type="Retreat",location=[0,0]),dict(name="d",location=[0,0])])
        self.assertFalse(check(self.plan))

    def test_substitute(self):
        self.rules[0]["use"]="b"
        f=frame(1)
        f["cards"]["a"]=card(state="cooling")
        self.assertEqual(propose(f,f,{"a"},set(),self.rules)[0]["name"],"b")
        self.assertFalse(propose(f,f,set(),set(),self.rules))
