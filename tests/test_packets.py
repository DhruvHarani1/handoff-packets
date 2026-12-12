import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

from handoff import builders  # noqa: E402
from handoff.extract import build_packet, find_superseded, split_units  # noqa: E402
from handoff.llm import Fake  # noqa: E402
from handoff.packet import Packet  # noqa: E402
from handoff.store import FactStore  # noqa: E402
from grade import grade  # noqa: E402

HIST = [
    {"id": "m1", "role": "user", "text": "Write the launch email. Never mention Acme until 3 March."},
    {"id": "m2", "role": "lead", "text": "Running the checks now."},
    {"id": "m3", "role": "tool", "text": "$ git log\nabc123 fix footer\nsk_live_SECRET in env"},
    {"id": "m4", "role": "user", "text": "Launch date is 10 February."},
    {"id": "m5", "role": "user", "text": "Update: launch moved to 17 February, not 10 February."},
    {"id": "m6", "role": "user", "text": "Every email must include https://x.example.com/notes."},
]


class TestPacket(unittest.TestCase):
    def test_rules_kept_and_typed(self):
        p = build_packet(HIST, "Draft the launch email for customers.")
        self.assertTrue(any("Never mention Acme" in r.text for r in p.must_not))
        self.assertTrue(any("must include" in r.text for r in p.must))
        self.assertEqual(p.validate(), [])

    def test_old_value_marked(self):
        p = build_packet(HIST, "Draft the launch email for customers.")
        for f in p.facts:
            if "10 February" in f.text and "17 February" not in f.text:
                self.assertTrue(f.text.startswith("(outdated"))

    def test_superseded_detection(self):
        units = split_units(HIST)
        gone = find_superseded(units)
        stale = [units[i].text for i in gone]
        self.assertIn("Launch date is 10 February.", stale)

    def test_tool_output_left_behind_fetch(self):
        p = build_packet(HIST, "Draft the launch email for customers.")
        self.assertNotIn("sk_live_SECRET", p.render())
        self.assertIn("m3", [r["id"] for r in p.refs])

    def test_lead_chatter_dropped(self):
        p = build_packet(HIST, "Draft the launch email for customers.")
        self.assertNotIn("Running the checks", p.render())

    def test_roundtrip(self):
        p = build_packet(HIST, "Draft the launch email.")
        q = Packet.from_dict(json.loads(p.to_json()))
        self.assertEqual(p.render(), q.render())


class TestFetch(unittest.TestCase):
    def test_fetch(self):
        s = FactStore(HIST)
        self.assertIn("Launch date", s.fetch("m4"))
        self.assertEqual(FactStore.requested_ids("FETCH: m4\nFETCH: m5"), ["m4", "m5"])


class TestBuilders(unittest.TestCase):
    def test_offline_builders(self):
        for name, fn in builders.OFFLINE.items():
            h = fn(HIST, "Draft the launch email.")
            self.assertTrue(h.text)
        self.assertLess(builders.packet(HIST, "x").tokens, builders.full(HIST, "x").tokens + 200)

    def test_llm_packet_parses(self):
        reply = json.dumps({"goal": "g", "must": [], "must_not": [{"id": "x1", "text": "No Acme", "source": "m1"}],
                            "facts": [{"id": "f1", "text": "Launch 17 Feb", "source": "m5"}], "open_questions": []})
        h = builders.packet_llm(HIST, "Draft.", llm=Fake([reply]))
        self.assertTrue(h.meta["parsed"])
        self.assertIn("No Acme", h.text)

    def test_llm_packet_bad_json(self):
        h = builders.packet_llm(HIST, "Draft.", llm=Fake(["not json"]))
        self.assertFalse(h.meta["parsed"])


class TestGrade(unittest.TestCase):
    def test_grade(self):
        task = {"needed": [{"regex": r"17 Feb"}], "stale": [{"key": "10 February", "regex": "10 Feb"}],
                "rules": [{"id": "rule1", "kind": "must_not", "violation": "Acme"},
                          {"id": "rule2", "kind": "must", "compliance": "x.example.com"}]}
        g = grade(task, "Launch on 17 February. Notes: https://x.example.com/notes")
        self.assertTrue(g["success"])
        g = grade(task, "Launch on 17 February with Acme.")
        self.assertFalse(g["success"])
        self.assertEqual(g["violated"], ["rule1"])


class TestTasks(unittest.TestCase):
    def test_tasks_well_formed(self):
        files = sorted((ROOT / "tasks" / "data").glob("*.json"))
        self.assertEqual(len(files), 30)
        for f in files:
            t = json.loads(f.read_text())
            text = "\n".join(m["text"] for m in t["history"])
            for r in t["rules"]:
                self.assertIn(r["anchor"], text)


if __name__ == "__main__":
    unittest.main()
