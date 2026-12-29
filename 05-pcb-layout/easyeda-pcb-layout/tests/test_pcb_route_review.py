from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from route_review import check_spacing, requests_from, run_report, write_json
from board_model import fingerprint
from verify_route_copper import verify_copper


def request(net, start, end):
    return {"schemaVersion": 1, "units": "mil", "net": net, "layer": 1, "widthMil": 10,
            "from": start, "to": end, "stepMil": 5, "maxDetourMil": 80, "maxStates": 30000}


class SpacingTests(unittest.TestCase):
    def setUp(self):
        self.board = {"rules": {"source": "live", "clearanceTrackTrackMil": 5},
                      "availability": {"rules": "available"}}
        self.first = {"net": "A", "layer": 1, "status": "pass", "widthMil": 8, "pointsMil": [[0, 0], [100, 0]]}
        self.second = {**self.first, "net": "B", "widthMil": 12, "pointsMil": [[20, 15], [80, 15]]}

    def test_copper_edges_parallel_crossing_and_collinear(self):
        for ends, gap, status in [([[20, 15], [80, 15]], 5, "pass"), ([[50, 14], [80, 14]], 4, "fail"),
                                  ([[20, -20], [40, 20]], 0, "fail"), ([[10, 0], [80, 0]], 0, "fail"),
                                  ([[115, 0], [125, 0]], 5, "pass"), ([[109, 12], [119, 12]], 5, "pass")]:
            with self.subTest(ends=ends):
                second = {**self.second, "pointsMil": ends}
                row, = check_spacing([self.first, second], self.board)
                self.assertEqual((row["gapMil"], row["status"]), (gap, status))

    def test_known_board_rule_per_layer_and_net(self):
        for changes in [{"layer": 2}, {"net": "A"}, {"status": "incomplete"}]:
            self.assertEqual(check_spacing([self.first, {**self.second, **changes}], self.board), [])
        for board in [{}, {"rules": {"source": "live", "clearanceMil": 5}}, {"rules": self.board["rules"]}]:
            row, = check_spacing([self.first, self.second], board)
            self.assertEqual(row["status"], "incomplete")
            self.assertNotIn("requiredMil", row)

    def test_reversed_duplicate_requests_and_non_numeric_width(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "requests.json"
            a = request("A", "J1.1", "R1.1")
            for bad in [[a, {**a, "to": a["from"], "from": a["to"]}], [{**a, "widthMil": True}],
                        [{**a, "units": "mm"}], [{**a, "clearanceMm": 4}], []]:
                write_json(path, bad)
                with self.assertRaises(ValueError):
                    requests_from(path)

    def test_stale_reports_or_contradictory_exit_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / "out.json", {"schemaVersion": 1, "status": "pass", "boardSha256": "old"})
            for rc, expected in [(0, "new"), (1, "old")]:
                with patch("route_review.subprocess.run", return_value=subprocess.CompletedProcess([], rc, "", "")):
                    with self.assertRaises(ValueError):
                        run_report(["solve"], root, "out.json", {"boardSha256": expected})


class SavedCopperTests(unittest.TestCase):
    def setUp(self):
        self.board = json.loads((SKILL / "examples/synthetic-board.json").read_bytes())
        self.fresh = deepcopy(self.board)
        self.fresh["routedLines"] += 1
        self.fresh["copper"]["lines"].append({"primitiveId": "new", "layer": 1, "net": "SDA", "lineWidth": 10,
                                             "startX": 10, "startY": 20, "endX": 0, "endY": 20})
        self.review = {"format": "easyeda-route-review-v1", "source": fingerprint(self.board), "status": "pass",
                       "routes": [{"status": "pass", "net": "SDA", "layer": 1, "widthMil": 10,
                                   "pointsMil": [[0, 20], [10, 20]]}]}

    def test_complete_copper_allows_reversed_storage_but_rejects_wrong_geometry(self):
        self.assertEqual(verify_copper(self.board, self.fresh, self.review, ["new"])["segments"], 1)
        for key, value in [("net", "GND"), ("layer", 2), ("lineWidth", 11), ("endY", 19)]:
            with self.subTest(key=key):
                fresh = deepcopy(self.fresh)
                fresh["copper"]["lines"][0][key] = value
                with self.assertRaises(ValueError):
                    verify_copper(self.board, fresh, self.review, ["new"])

    def test_matching_incomplete_captures_do_not_establish_copper_preservation(self):
        for case in ("identity", "vias", "arc-list"):
            with self.subTest(case=case):
                original, fresh = deepcopy(self.board), deepcopy(self.fresh)
                for board in (original, fresh):
                    if case == "identity":
                        board["capture"]["documentUuid"] = ""
                    elif case == "vias":
                        board["copper"]["availability"]["vias"] = "unavailable"
                    else:
                        del board["copper"]["arcs"]
                review = {**self.review, "source": fingerprint(original)}
                with self.assertRaises(ValueError):
                    verify_copper(original, fresh, review, ["new"])

    def test_unrelated_changes_extra_copper_and_stale_context_are_refused(self):
        for case in ("pad", "extra-line", "document", "source", "missing-id"):
            with self.subTest(case=case):
                fresh, review, ids = deepcopy(self.fresh), deepcopy(self.review), ["new"]
                if case == "pad":
                    fresh["components"][0]["pads"][0]["net"] = "unexpected"
                elif case == "extra-line":
                    fresh["copper"]["lines"].append({**fresh["copper"]["lines"][0], "primitiveId": "extra"})
                elif case == "document":
                    fresh["capture"]["documentUuid"] = "another"
                elif case == "source":
                    review["source"] = "another"
                else:
                    ids = []
                with self.assertRaises(ValueError):
                    verify_copper(self.board, fresh, review, ids)


@unittest.skipUnless(os.environ.get("EASYEDA_BIN"), "set EASYEDA_BIN to run the real offline routing CLI")
class RealSolverTests(unittest.TestCase):
    def test_individual_passes_do_not_certify_crossing_routes(self):
        # Four synthetic lands with two independently clear paths that cross in the middle.
        board = json.loads((SKILL / "examples/synthetic-board.json").read_bytes())
        template = board["components"][0]
        board["components"] = []
        board["rules"] = {"source": "live", "clearanceMil": 6, "clearanceTrackTrackMil": 5,
                          "copperToEdgeMil": 10, "trackWidthMinMil": 5, "trackWidthMil": 10}
        board["availability"]["rules"] = "available"
        board["copper"]["regions"] = []
        for ref, net, x, y in [("J1", "A", 100, 200), ("J2", "A", 600, 200),
                                ("J3", "B", 350, 100), ("J4", "B", 350, 300)]:
            part = deepcopy(template)
            part.update(designator=ref, primitiveId=ref, uniqueId=ref, x=x, y=y,
                        bbox={"minX": x-10, "minY": y-10, "maxX": x+10, "maxY": y+10})
            pad = part["pads"][0]
            pad.update(primitiveId=ref+"-1", padNumber="1", net=net, x=x, y=y)
            part["pads"] = [pad]
            board["components"].append(part)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            board_path, reqs = root / "source.json", root / "requests.json"
            write_json(board_path, board)
            from layout_review import record
            from preview import make_preview
            approved = root / "synthetic-preview"
            make_preview(board_path, None, approved)
            basis = json.loads((approved / "layout-review.json").read_bytes())["basis"]
            approval = record(approved, basis, "fixture:solver", "同意按这版自动布线，仅用于离线测试")
            a, b = request("A", "J1.1", "J2.1"), request("B", "J3.1", "J4.1")
            for name, rows, status in [("single", [a], "pass"), ("cross", [a,b], "fail"),
                                       ("wrong-net", [{**a, "to": "J3.1"}], "fail")]:
                with self.subTest(name=name):
                    write_json(reqs, rows)
                    out = root / name
                    proc = subprocess.run([sys.executable, str(SKILL / "scripts/preview.py"), "--board",
                                           str(board_path), "--routes", str(reqs), "--out", str(out),
                                           "--layout-approval", str(approval)],
                                          capture_output=True, text=True)
                    self.assertEqual(proc.returncode, int(status != "pass"), proc.stderr)
                    evidence = out / "routes"
                    review = json.loads((evidence / "review.json").read_bytes())
                    self.assertEqual(review["status"], status)
                    self.assertEqual(review["boardSha256"], sha256(board_path.read_bytes()).hexdigest())
                    self.assertEqual((evidence / "board.json").read_bytes(), board_path.read_bytes())
                    if name == "cross":
                        self.assertEqual([r["status"] for r in review["routes"]], ["pass", "pass"])
                        self.assertEqual(review["spacing"][0]["gapMil"], 0)
                    self.assertTrue((out / "layout.html").exists())
                    for row in review["routes"]:
                        self.assertTrue((evidence / row["evidence"]).is_file())
            board["copper"]["availability"]["routing"] = "unavailable"
            write_json(board_path, board)
            write_json(reqs, [a])
            out = root / "missing"
            proc = subprocess.run([sys.executable, str(SKILL / "scripts/preview.py"), "--board", str(board_path),
                                   "--routes", str(reqs), "--out", str(out), "--layout-approval", str(approval)],
                                  capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(json.loads((out / "routes/review.json").read_bytes())["status"], "incomplete")
