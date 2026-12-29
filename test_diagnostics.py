"""Synthetic regression cases. Never connect to a device or open real logs."""
from pathlib import Path
import unittest

from recovery_lab.audit_cli import brief, render
from recovery_lab.diagnosis import diagnose
from recovery_lab.preflight import preflight
from recovery_lab.timeline import align, parse_log


def dep(name,x=0,**kw):
    return dict(type="Deploy",name=name,location=[x,0],**kw)


def plan(*actions):
    return dict(stage_name="test",actions=list(actions))


def check(actions,**ctx):
    return preflight(plan(*actions),ctx)["issues"]


def codes(actions,**ctx):
    return {x["code"] for x in check(actions,**ctx)}


def log(*steps):
    return "\n".join(f"[2026-01-01 01:02:{t:02d} INFO ] {msg}" for t,msg in steps)


def frame(t,life=3,**kw):
    return dict(dict(file=f"0102{t:02d}_000000.jpg",status="ok",life=life,
                     dp=99,slots=1,progress=9),**kw)


class PreflightTests(unittest.TestCase):
    def test_r01_release(self):
        a,b,r=dep("a"),dep("b",1),dict(type="撤退",location=[0,0])
        w=check([a,b,r],slots=1)
        self.assertEqual((w[0]["code"],w[0]["release_step"]),("capacity",3))
        self.assertNotIn("capacity",codes([a,r,b],slots=1))
        self.assertNotIn("capacity",codes([a,b],slots=1,units={"b":{"slots":0}}))
        self.assertNotIn("capacity",codes([a,b]))

    def test_r03_identity(self):
        a=dep("a")
        self.assertIn("still_active",codes([a,a]))
        actions=[a,dict(type="Retreat",location=[0,0]),dep("a",1)]
        p=preflight(plan(*actions),dict(slots=1))
        self.assertNotIn("still_active",{i["code"] for i in p["issues"]})
        self.assertEqual(p["trace"][-1]["instance"],"a#2")
        self.assertIn("late_redeploy",codes(actions,units={"a":{"redeploy_s":20}},
                                            game_seconds={"2":25},deadlines={"3":30}))

    def test_r09_serial_and_camera(self):
        s=dict(type="Skill",name="a",kills=21)
        b=dep("b",1,kills=18)
        w=check([dep("a"),s,b])
        self.assertEqual(next(x for x in w if x["code"]=="gate_order")["earliest_kills"],21)
        self.assertNotIn("gate_order",codes([s,dict(type="MoveCamera"),b]))
        self.assertIn("gate_order",codes([s,dict(type="MoveCamera",keep_kills=True),b]))

    def test_hard_limits_and_clock(self):
        self.assertTrue({"impossible_cost","impossible_kills"}<=codes([dep("a",kills=40,costs=100)],max_kills=32,max_dp=99))
        a=[dep("a"),dict(type="Skill",name="a"),dep("b",1)]
        self.assertNotIn("late_skill",codes(a))
        self.assertIn("late_skill",codes(a,game_seconds={"1":10},deadlines={"2":25},units={"a":{"warmup_s":18}}))
        a[1]["timeout"]=0
        self.assertNotIn("skill_wait",codes(a))

    def test_board(self):
        p=plan(dep("a"))
        board=dict(stageId="test",tiles=[[dict(buildableType=2)]])
        self.assertIn("terrain",{x["code"] for x in preflight(p,{"units":{"a":{"terrain":1}}},board)["issues"]})
        with self.assertRaises(ValueError):
            preflight(p,{},dict(board,stageId="other"))

    def test_r06_coverage(self):
        ctx=dict(units={"a":{"range_right":[[1,0],[2,0]]}},targets={"1":[[0,1]]})
        self.assertIn("coverage_gap",codes([dep("a",direction="Right")],**ctx))
        self.assertNotIn("coverage_gap",codes([dep("a",direction="Down")],**ctx))
        self.assertIn("coverage_unknown",codes([dep("a")],**ctx))

    def test_unsupported_location(self):
        with self.assertRaises(ValueError):
            preflight(plan(dict(name="a",location=[[]])))


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.p=plan(dep("a"),dep("b",1,kills=10),dict(type="Retreat",name="a"),
                    dict(type="Skill",name="b"),dep("c",2))
        self.text=log((0,"Copilot Start"),(1,"CurrentSteps Deploy a"),(3,"CurrentSteps Deploy b"),
                      (12,"CurrentSteps Retreat a"),(13,"CurrentSteps UseSkill b"),(30,"Copilot Completed"))

    def review(self,rows,**kwargs):
        return diagnose(self.p,self.text,rows,dict(slots=1),**kwargs)

    def test_r02_threshold(self):
        rows=[frame(2),frame(5),frame(6,status="result",result="failure"),frame(7,status="no_hud",progress=12)]
        r=self.review(rows)
        self.assertEqual(r["findings"][0]["code"],"gate_missed")
        self.assertFalse(self.review(rows[2:])["findings"])

    def test_r04_skill(self):
        rows=[frame(14),frame(16,2,sp=[35,45]),frame(18,2,sp=[36,45])]
        r=self.review(rows)
        self.assertEqual(r["first_loss"]["frame"],1)
        self.assertEqual(r["findings"][0]["code"],"skill_not_ready")
        self.assertIn("35/45",r["findings"][0]["detail"])
        for row in rows:
            row.pop("sp",None)
        self.assertEqual(self.review(rows)["findings"][0]["code"],"skill_pending")

    def test_r05_intervals(self):
        rows=[frame(t,slots=0,progress=11) for t in (4,6,8,10)]
        r=self.review(rows)
        self.assertEqual(r["timeline"][1]["wall_s"],9)
        self.assertEqual([i["code"] for i in r["findings"]],["full_slots"])
        self.assertEqual(r["result"],"unknown")
        self.assertTrue(r["script_completed"])

    def test_r07_independent_results(self):
        for mode,res in [("practice","victory"),("live","failure")]:
            r=self.review([frame(25,status="result",result=res)],mode=mode)
            self.assertEqual((r["mode"],r["result"]),(mode,res))
        self.assertEqual(self.review([frame(25)])["result"],"unknown")

    def test_r08_gaps(self):
        for mid in ["overlay","no_hud","unreadable"]:
            rows=[frame(4,slots=0,progress=11),frame(6,status=mid),frame(8,slots=0,progress=11)]
            self.assertFalse(self.review(rows)["findings"])
        self.assertFalse(self.review([frame(3,slots=0,progress=11),frame(11,slots=0,progress=11)])["findings"])
        self.assertIsNone(self.review([frame(3),frame(4,1),frame(5)])["first_loss"])

    def test_disconnect(self):
        r=diagnose(self.p,log((1,"Disconnected"),(4,"Copilot Completed")),[frame(3)])
        self.assertEqual(r["findings"][0]["code"],"capture_fault")
        self.assertEqual(r["result"],"unknown")

    def test_invalid_pair(self):
        with self.assertRaises(ValueError):
            self.review([dict(file="020305_222222.jpg")])
        with self.assertRaises(ValueError):
            self.review([dict(file="../foo.jpg")])
        with self.assertRaises(ValueError):
            parse_log(log((0,"Copilot Start"),(4,"Copilot Start")),self.p)

    def test_midnight_and_same_second(self):
        text=("[2026-01-01 23:59:59 INFO ] CurrentSteps Deploy a\n"
              "[2026-01-01 23:59:59 INFO ] CurrentSteps Deploy b\n"
              "[2026-01-02 00:00:04 INFO ] Copilot Completed")
        rows=align([dict(file="000001_000000.jpg"),dict(file="235959_111111.jpg")],parse_log(text,self.p))
        self.assertEqual([r["step"] for r in rows],[2,2])
        self.assertEqual(rows[-1]["at"].day,2)

    def test_escape(self):
        self.p["stage_name"]="<script>alert(1)</script>"
        r=self.review([frame(3)])
        out=render(r,Path("."),None)
        self.assertNotIn("<script>",out)
        self.assertIn("&lt;script&gt;",out)
        self.assertTrue(brief(r))

    def test_legacy_cooldown(self):
        cards={"a":{"state":"cooling"}}
        rows=[frame(2,cards=cards),frame(4,cards=cards),frame(5,2,cards=cards),frame(6,2,cards=cards)]
        self.assertEqual(sum(e["code"]=="cooldown" for e in self.review(rows)["events"]),1)

    def test_later_cost(self):
        self.p["actions"][2]["costs"]=90
        rows=[frame(2),frame(4,2),frame(6,2),frame(12,dp=10),frame(12,dp=12,file="010212_800000.jpg")]
        self.assertIn("later_cost",{x["code"] for x in self.review(rows)["findings"]})
