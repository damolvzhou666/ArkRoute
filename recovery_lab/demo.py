"""Run the real tracker against synthetic card observations, without game assets."""
from pathlib import Path
import json
from .recovery import Tracker, validate


def simulate():
    path = Path(__file__).resolve().parents[1] / "examples" / "plan.json"
    plan = json.loads(path.read_text(encoding="utf-8"))
    board = {"stageId": "demo_01", "tiles": [[{"buildableType": t} for t in (1, 1, 2)]]}
    case = {"id": "demo_01", "rules": [
        {"loss": "重装乙", "use": "重装乙", "terrain": 1, "priority": 100, "why": "补回阻挡"},
        {"loss": "医疗丙", "use": "医疗丙", "terrain": 2, "priority": 90, "why": "恢复治疗"}
    ]}
    tracker = Tracker(plan, validate(case, plan, board))
    for index, (progress, guard, healer) in enumerate([
        (178, None, None), (179, None, None), (180, 24, None),
        (181, 24, None), (182, 24, 27), (183, 24, 27)
    ]):
        cards = {name: {"state": "ready" if price else "cooling", "price": price, "score": .99}
                 for name, price in (("重装乙", guard), ("医疗丙", healer))}
        moves = tracker.step({"index": index, "status": "ok", "progress": progress,
                              "life": 10, "slots": 2, "dp": 68, "cards": cards})
        yield {"progress": progress, "candidates": [m["name"] for m in moves],
               "remaining_dp": 68 - sum(m["price"] for m in moves)}
