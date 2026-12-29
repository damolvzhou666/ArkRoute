import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from recovery_lab.atlas import atlas
from recovery_lab.director import candidates
from recovery_lab.experience import summarize
from recovery_lab.prepare import approaches, build, resolve_board
from recovery_lab.prepare_report import render
from recovery_lab.roster import inspect_roster
from recovery_lab.tactics import Field


def stage():
    keys = ["tile_start","tile_road","tile_end","tile_wall"]
    ids = [[3,3,3,3],[0,1,1,2]]
    board = dict(stageId="s",code="A-1",levelId="a/level_s",
                 tiles=[[dict(tileKey=keys[k],buildableType=int(k==1)) for k in row] for row in ids])
    route = dict(motionMode="WALK",startPosition=dict(row=0,col=0),endPosition=dict(row=0,col=3),
                 checkpoints=None)
    action = dict(actionType="SPAWN",key="enemy_test",count=3,routeIndex=0)
    level = dict(options=dict(characterLimit=2,initialCost=10,maxCost=99),
                 mapData=dict(map=ids,tiles=[dict(tileKey=k,passableMask="FLY_ONLY" if i==3 else "ALL")
                                            for i,k in enumerate(keys)]),
                 waves=[dict(fragments=[dict(actions=[action])])],routes=[route])
    return board,level


def army():
    attrs = dict(blockCnt=3,cost=12,atk=10,maxHp=500)
    phase = dict(attributesKeyFrames=[dict(level=1,data=attrs),dict(level=50,data=dict(attrs,atk=108))],
                 rangeId="a")
    skill = dict(unlockCond=dict(phase="PHASE_1",level=1),skillId="s")
    c = dict(name="甲",profession="TANK",position="MELEE",subProfessionId="protector",
             phases=[phase,phase],skills=[skill])
    chars = {"char_a":c,"char_b":dict(c,name="乙"),"trap_1":dict(name="装置")}
    box = dict(operators={"甲":dict(id="char_a",elite=1,level=10),"乙":dict(id="char_b",elite=1,level=30)})
    level = dict(name="技能",skillType="MANUAL",spData=dict(spType="INCREASE_WITH_TIME",initSp=5,spCost=20))
    plan = dict(stage_name="s",opers=[dict(name="甲",skill=1,skill_usage=1)],
                actions=[dict(name="甲",location=[2,1],direction="Left")])
    return plan,box,chars,{"s":dict(levels=[level])},{"a":[[0,0]]}


class TestAtlas(unittest.TestCase):
    def test_bottom_origin_and_weight(self):
        b,l = stage()
        a = atlas(b,l)
        self.assertEqual(a["routes"]["r0"],[(0,1),(1,1),(2,1),(3,1)])
        self.assertEqual(a["intercepts"][0]["scheduled"],3)
        self.assertEqual(a["limits"]["slots"],2)
        self.assertIn("格间插值",a["route_details"]["r0"]["notes"])

    def test_no_phantom_teleport(self):
        b,l = stage()
        l["routes"][0]["checkpoints"] = [dict(type="DISAPPEAR"),dict(type="APPEAR_AT_POS",position=dict(col=2,row=0))]
        self.assertEqual(atlas(b,l)["routes"]["r0"],[(2,1),(3,1)])

    def test_fallback_and_no_exit(self):
        b,_ = stage()
        a = atlas(b)
        self.assertEqual(a["source"],"terrain_only")
        self.assertFalse(a["intercepts"] or a["schedule"] or a["limits"])
        b["tiles"][1][-1]["tileKey"] = "tile_wall"
        self.assertFalse(atlas(b)["routes"])

    def test_exclude_random_and_forbidden(self):
        b,l = stage()
        l["tilesDisallowToLocate"] = [dict(row=0,col=1)]
        l["waves"][0]["fragments"][0]["actions"][0]["hiddenGroup"] = "other"
        a = atlas(b,l)
        self.assertEqual(a["spots"],[dict(cell=[2,1],terrain=1)])
        self.assertTrue(a["schedule"][0]["conditional"])
        self.assertFalse(a["intercepts"])

    def test_mismatch(self):
        b,l = stage()
        l["mapData"]["tiles"][0]["tileKey"] = "tile_wall"
        with self.assertRaises(ValueError):
            atlas(b,l)

    def test_reject_negative_route(self):
        b,l = stage()
        l["waves"][0]["fragments"][0]["actions"][0]["routeIndex"] = -1
        with self.assertRaises(ValueError):
            atlas(b,l)

    def test_air_even_without_live_tag(self):
        b,l = stage()
        l["routes"][0]["motionMode"] = "FLY"
        a = atlas(b,l)
        self.assertFalse(a["intercepts"])
        field = Field(dict(a,units={"甲":dict(terrain=1,block=3,backup=True)}),b)
        self.assertIsNone(field.best("甲","r0",role="block"))
        frame = dict(active={},zones=[],vacant=[[2,1]],slots=1,dp=20,
                     enemies=[dict(route="r0",cell=[1,1])],cards={"甲":dict(score=1,state="ready",price=10)})
        self.assertEqual(candidates(field,frame),[])

    def test_separate_shared_exit(self):
        data = dict(source="level",routes={"a":[(1,1),(2,1),(3,1)],"b":[(3,0),(3,1)]},air_routes=[])
        results = approaches(data,army()[0],{"甲":{"block":1}})
        self.assertEqual([len(r["blocks"]) for r in results],[1,0])

    def test_untrusted_identifier(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                resolve_board(Path(tmp),"../*")


class TestRoster(unittest.TestCase):
    def test_keep_and_stats(self):
        args = army()
        r = inspect_roster(*args)
        row = r["rows"][0]
        self.assertEqual(row["status"],"keep")
        self.assertFalse(row["candidates"])
        self.assertTrue(row["review_timing"])
        self.assertEqual(row["base"]["atk"],28)
        self.assertEqual(row["skill"]["base_sp_wait_s"],[15,15])
        self.assertFalse(r["units"]["甲"]["backup"])
        self.assertNotIn("skill",r["units"]["甲"])

    def test_subclass_only_when_needed(self):
        args = army()
        del args[1]["operators"]["甲"]
        self.assertEqual(inspect_roster(*args)["rows"][0]["candidates"][0]["name"],"乙")
        args[2]["char_b"]["subProfessionId"] = "other"
        self.assertFalse(inspect_roster(*args)["rows"][0]["candidates"])

    def test_skill_and_passive_block(self):
        args = army()
        args[1]["operators"]["甲"]["elite"] = 0
        args[2]["char_a"]["subProfessionId"] = "librator"
        r = inspect_roster(*args)
        self.assertEqual(r["units"]["甲"]["block"],0)
        self.assertEqual(r["rows"][0]["status"],"skill_review")

    def test_device_and_report(self):
        b,l = stage()
        args = army()
        args[0]["actions"].append(dict(name="装置",location=[1,1]))
        l["predefines"] = dict(tokenCards=[dict(inst=dict(characterKey="trap_1"),initialCnt=3)])
        r = inspect_roster(*args,level=l)
        self.assertEqual(r["rows"][-1]["status"],"device")
        report,context,strategy = build(args[0],b,dict(stageId="s",levelId="A/level_s",
                                          description="<script>oops</script>"),l,r)
        self.assertEqual(context["slots"],2)
        self.assertEqual(report["atlas"]["devices"][0]["initial_count"],3)
        self.assertIn("装置",render(report,b))
        self.assertNotIn("<script>",render(report,b))
        Field(json.loads(json.dumps(strategy)),b)


class TestHistory(unittest.TestCase):
    def test_dedup_cross_stage_and_modes(self):
        with TemporaryDirectory() as tmp:
            base = dict(stage="A",timeline=[dict(at="2026-01-02T12:00:00")],mode="practice",
                        result="failure",findings=[dict(code="full_slots")]*2)
            reports = [base,base,dict(base,stage="B"),dict(base,stage="C",mode="live"),
                       dict(base,stage="D",result="unknown"),
                       dict(base,stage="E",findings=[dict(code="capture_fault")])]
            for i,r in enumerate(reports):
                (Path(tmp)/str(i)).write_text(json.dumps(r),encoding="utf-8")
            h = summarize(Path(tmp).iterdir(),dict(stage="Z",issues=[dict(code="capacity",step=7)]))
            self.assertEqual(h["included"],3)
            self.assertEqual(h["excluded"],dict(duplicate=1,unknown=1,capture_fault=1))
            self.assertEqual(h["patterns"][0]["failures"],2)
            self.assertTrue(h["patterns"][0]["cross_stage"])
            self.assertFalse(h["patterns"][1]["relevant"])

    def test_disputed_run(self):
        with TemporaryDirectory() as tmp:
            for result in ("failure","victory"):
                d = dict(stage="A",timeline=[dict(at="2026-01-02T12:00:00")],mode="live",result=result,findings=[])
                (Path(tmp)/result).write_text(json.dumps(d),encoding="utf-8")
            h = summarize(Path(tmp).iterdir(),dict(stage="A",issues=[]))
            self.assertEqual(h["included"],0)
            self.assertEqual(h["excluded"],{"conflict":1})
