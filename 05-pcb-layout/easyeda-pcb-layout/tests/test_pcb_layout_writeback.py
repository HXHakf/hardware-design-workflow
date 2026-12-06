import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import board_model
import desktop_online
import online_copper
import writeback as wb


def by_ref(rows, ref, key="ref"):
    return next(r for r in rows if r[key] == ref)


class PlacementWriteback(unittest.TestCase):
    def setUp(self):
        self.board = json.loads((ROOT / "examples/synthetic-board.json").read_text())
        self.config = json.loads((ROOT / "examples/synthetic-constraints.json").read_text())
        self.select()

    def select(self):
        self.project = board_model.project_from_dump(self.board, self.config)
        self.candidate = dict(format="easyeda-placement-v1", source=self.project["source"],
                              constraintsFingerprint=self.project["easyeda"]["constraintsFingerprint"],
                              placements=[dict(ref=p["ref"], **p["placed"]) for p in self.project["parts"]])
        self.target = {k: self.board["capture"][k] for k in ("projectUuid", "documentUuid", "windowId", "documentType")}

    def coords(self, ref, mx, my, rot):
        origin = self.project["easyeda"]["originMil"]
        by_ref(self.candidate["placements"], ref).update(x=(mx-origin["x"])*0.0254, y=(my-origin["y"])*0.0254, rot=rot)

    def plan(self):
        return wb.plan(self.board, self.project, self.candidate)

    def verify(self, observed):
        return wb.verify(self.board, self.project, self.candidate, observed)

    def test_original_and_fresh_capture(self):
        self.assertEqual(self.plan()["moves"], [])
        fresh = copy.deepcopy(self.board)
        fresh["capture"]["tabId"] = "new-tab"
        fresh["capturedAt"] = "later"
        self.assertEqual(self.verify(fresh)["pads"], 14)
        fresh["capture"]["documentUuid"] = "other"
        with self.assertRaisesRegex(ValueError, "target"):
            self.verify(fresh)

    def test_off_center_top_quarter_turn(self):
        # J1 source centre (-85,192), native anchor (-75,170).
        self.coords("J1", 30, 220, 180)
        move, = self.plan()["moves"]
        self.assertAlmostEqual(move["patch"]["x"], 52)
        self.assertAlmostEqual(move["patch"]["y"], 230)
        observed = copy.deepcopy(self.board)
        j = by_ref(observed["components"], "J1", "designator")
        j.update(x=52, y=230, rotation=180, bbox=dict(minX=-57,maxX=117,minY=169,maxY=271))
        for pad, (x, y) in zip(j["pads"], [(-16,241),(47,241),(92,241)]):
            pad.update(x=x, y=y, rotation=180, width=pad["height"], height=pad["width"])
        self.assertTrue(self.verify(observed)["verified"])
        j["pads"][0]["x"] += 1
        with self.assertRaisesRegex(ValueError, "xy"):
            self.verify(observed)

    def test_quantized_moved_pad_roundtrip_preserves_strict_anchor_and_baseline(self):
        j = by_ref(self.board["components"], "J1", "designator")
        self.coords("J1", -85 + 19.68503937007874, 192, 90)
        fresh = copy.deepcopy(self.board)
        moved = by_ref(fresh["components"], "J1", "designator")
        shift = 19.68503937007874
        moved["x"] += shift
        for k in ("minX", "maxX"):
            moved["bbox"][k] += shift
        for pad in moved["pads"]:
            pad["x"] += 19.6  # each SDK pad read lands on a 0.1 mil grid
        self.assertTrue(self.verify(fresh)["verified"])
        moved["pads"][0]["x"] -= 0.1  # > one quantum for two observations
        with self.assertRaisesRegex(ValueError, "xy"):
            self.verify(fresh)
        moved["pads"][0]["x"] += 0.1
        moved["x"] += 0.08
        with self.assertRaisesRegex(ValueError, "anchor"):
            self.verify(fresh)
        moved["x"] = j["x"] + shift
        fresh["components"][0]["pads"][0]["y"] += 0.08
        with self.assertRaisesRegex(ValueError, "xy"):
            self.verify(fresh)

    def test_bottom_asymmetric_pad_mirror_and_angles(self):
        # A bottom-side part is already mirrored in the native dump. The
        # 270→0 degree move rotates those measured points exactly once.
        self.coords("U2", 700, 220, 0)
        move, = self.plan()["moves"]
        self.assertEqual(move["patch"], dict(x=716, y=225.5, rotation=0))
        observed = copy.deepcopy(self.board)
        u = by_ref(observed["components"], "U2", "designator")
        u.update(x=716, y=225.5, rotation=0, bbox=dict(minX=639,maxX=761,minY=167.5,maxY=272.5))
        for pad, (x, y) in zip(u["pads"], [(663,185.5),(676,248.5),(744,200.5),(731,255.5)]):
            pad.update(x=x,y=y,rotation=0,width=pad["height"],height=pad["width"])
        self.assertTrue(self.verify(observed)["verified"])
        u["pads"][0]["x"] = 1400-u["pads"][0]["x"]
        with self.assertRaisesRegex(ValueError, "xy"):
            self.verify(observed)
        u["pads"][0]["x"] = 663
        u["pads"][0]["rotation"] = 180
        with self.assertRaisesRegex(ValueError, "rotation"):
            self.verify(observed)
        u["pads"][0]["rotation"] = 0
        u["layer"] = 1
        with self.assertRaisesRegex(ValueError, "layer"):
            self.verify(observed)

    def test_guardrails(self):
        for mode in ("lock", "flip", "rotation", "unknown", "duplicate", "source", "id", "constraints", "nan"):
            with self.subTest(mode=mode):
                self.select()
                row = by_ref(self.candidate["placements"], "U1")
                if mode == "lock":
                    by_ref(self.candidate["placements"], "H1")["x"] += 1
                if mode == "flip":
                    row["side"] = "bottom"
                if mode == "rotation":
                    row["rot"] += 45
                if mode == "unknown":
                    row["ref"] = "U?"
                if mode == "duplicate":
                    self.candidate["placements"].append(row)
                if mode == "source":
                    self.candidate["source"] = "stale"
                if mode == "id":
                    self.project["parts"][0]["easyeda"]["primitiveId"] = "stale"
                if mode == "constraints":
                    self.candidate["constraintsFingerprint"] = "other"
                if mode == "nan":
                    row["x"] = float("nan")
                with self.assertRaises(ValueError):
                    self.plan()

    def test_bounds_include_concave_notch_and_stroked_border(self):
        self.coords("J1", -155, 330, 90)  # centre inside; bbox crosses x=-200 edge
        with self.assertRaisesRegex(ValueError, "outside"):
            self.plan()
        # A slot reaches inside the target bbox with all four corners on-board.
        notch = [[-200,-120], [1060,-120], [1060,680], [350,680],
                 [350,210], [330,210], [330,680], [-200,680]]
        self.board["outline"]["points"] = notch
        self.select()
        self.coords("J1", 340, 200, 90)
        with self.assertRaisesRegex(ValueError, "outside"):
            self.plan()
        self.coords("J1", 280, 200, 90)
        with self.assertRaisesRegex(ValueError, "outside"):
            self.plan()
        self.coords("J1", 279, 200, 90)  # bbox touches the measured edge of the slot
        self.assertEqual(self.plan()["count"], 1)

    def test_unchanged_protruding_locked_connector_is_preserved(self):
        conn = by_ref(self.board["components"], "J1", "designator")
        conn["locked"] = True
        conn["bbox"]["minX"] -= 100
        self.select()
        self.coords("U2", 700, 220, 0)
        self.assertEqual([m["ref"] for m in self.plan()["moves"]], ["U2"])

    def test_regenerate_projection_from_source(self):
        self.config["locks"] = ["U2"]
        self.select()
        by_ref(self.project["parts"], "U2")["locked"] = False
        self.coords("U2", 700, 220, 0)
        with self.assertRaisesRegex(ValueError, "normalized project"):
            self.plan()
        self.select()
        del self.candidate["constraintsFingerprint"]
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            self.plan()

    def test_routed_target_and_unknown_arc_capture(self):
        self.board["copper"]["lines"].append(dict(net="SDA", layer=1, primitiveId="test-route"))
        self.select()
        self.coords("J1", 0, 200, 90)
        with self.assertRaisesRegex(ValueError, "existing copper"):
            self.plan()
        self.board["copper"]["lines"].clear()
        self.board["copper"]["arcsAvailable"] = False
        self.select()
        self.coords("J1", 0, 200, 90)
        with self.assertRaisesRegex(ValueError, "arc inventory"):
            self.plan()

    def test_unmeasured_or_stale_readback(self):
        for change in ("identity", "patch", "lock", "net", "shape", "copper"):
            with self.subTest(change=change):
                fresh = copy.deepcopy(self.board)
                c = fresh["components"][0]
                if change == "identity":
                    fresh["capture"]["identityVerified"] = False
                if change == "patch":
                    c["primitiveId"] += "stale"
                if change == "lock":
                    c["locked"] = not c.get("locked", False)
                if change == "net":
                    c["pads"][0]["net"] = "wrong"
                if change == "shape":
                    c["pads"][0]["shape"][1] += 1
                if change == "copper":
                    fresh["copper"]["vias"].append(dict(net="VDD"))
                with self.assertRaises(ValueError):
                    self.verify(fresh)

    def test_stop_on_stale_baseline_or_after_a_partial_move(self):
        self.coords("J1", 30, 220, 180)
        self.coords("U2", 700, 220, 0)
        live = Mock()
        live.capture.return_value = copy.deepcopy(self.board)
        live.capture.return_value["components"][0]["x"] += 4
        with self.assertRaises(ValueError):
            wb.apply_live(self.board, self.project, self.candidate, self.target, live)
        live.modify.assert_not_called()
        live.capture.return_value = self.board  # host dropped first write
        with self.assertRaises(ValueError):
            wb.apply_live(self.board, self.project, self.candidate, self.target, live)
        live.modify.assert_called_once()
        live.save_reload.assert_not_called()

    def test_live_refuses_false_save_and_unverified_modify(self):
        client = wb.Live(self.target, Path("."), "easyeda")
        client.action_result = Mock(return_value={"saved": "true"})
        client.command = Mock()
        with self.assertRaisesRegex(ValueError, "saved:true"):
            client.save_reload()
        client.command.assert_not_called()
        self.coords("J1", 30, 220, 180)
        client.action_result.return_value = {"verified": True, "applied": ["x"], "notApplied": ["y"]}
        with self.assertRaisesRegex(ValueError, "partial"):
            client.modify(self.plan()["moves"][0])

    def rejected_without_mutation(self, message):
        live = Mock()
        with self.assertRaisesRegex(ValueError, message):
            wb.apply_live(self.board, self.project, self.candidate, self.target, live)
        self.assertEqual(live.mock_calls, [])

    def test_body_layer_through_hole_and_keepouts(self):
        self.coords("C1", 510, 340, 0)
        self.rejected_without_mutation("封装重叠")
        self.coords("C1", 655, 530, 0)
        self.rejected_without_mutation("Enclosure rib")
        self.coords("C1", 771.5, 176, 0)
        self.assertEqual(self.plan()["count"], 1)  # opposite side U2
        bottom = by_ref(self.board["components"], "U2", "designator")
        bottom["pads"][0]["layer"] = 12
        self.select()
        self.coords("C1", 771.5, 176, 0)
        self.rejected_without_mutation("封装重叠")
        self.board["copper"]["regions"][0].update(layer=2)
        self.select()
        self.coords("C1", 655, 530, 0)
        self.assertEqual(self.plan()["count"], 1)
        self.config["keepouts"] = [dict(x=18, y=15, w=5, h=4, side="top", reason="bracket")]
        self.select()
        self.coords("C1", 620, 526, 0)
        self.rejected_without_mutation("bracket")

    def test_concave_keepout_uses_actual_contour(self):
        self.board["copper"]["regions"][0]["source"] = [
            600, 410, "L", 850, 410, 850, 435, 625, 435, 625, 640, 600, 640, 600, 410]
        self.select()
        self.coords("C1", 700, 525, 0)
        self.assertEqual(self.plan()["count"], 1)
        self.coords("C1", 624, 525, 0)
        self.rejected_without_mutation("Enclosure rib")

    def test_silk_rejects_manual_text_but_accepts_touch_and_opposite_face(self):
        # Translate the native 365..404 x 388..414 box to the fixed REV A label.
        self.coords("C1", 248, 436, 90)
        self.rejected_without_mutation("顶面丝印重叠.*C1.*REV A")
        self.coords("C1", 243, 410, 90)  # y=454..480 touches only
        self.assertEqual(self.plan()["count"], 1)
        self.board["silk"][-1]["Layer"] = 4
        self.select()
        self.coords("C1", 248, 436, 90)
        self.assertEqual(self.plan()["count"], 1)
        self.board["silk"][-1].update(Layer=3, visible=False, BBox=None)
        self.select()
        self.coords("C1", 248, 436, 90)
        self.assertEqual(self.plan()["count"], 1)

    def test_silk_key_only_missing_measurements_and_unrelated_source_conflict(self):
        label = self.board["silk"][0]
        label.update(visible=False, keyVisible=True)
        self.select()
        self.coords("C1", 248, 436, 90)
        self.rejected_without_mutation("丝印重叠")
        label["BBox"] = None
        self.select()
        self.coords("C1", 248, 436, 90)
        self.rejected_without_mutation("丝印文字边界缺测")
        label["CompID"] = "missing-owner"
        self.select()
        self.coords("J1", 30, 220, 180)
        self.rejected_without_mutation("所属封装")
        self.board["silk"] = [dict(self.board["silk"][-1], ID=k) for k in ("mark1","mark2")]
        self.select()
        self.coords("J1", 30, 220, 180)
        self.assertEqual(self.plan()["count"], 1)
        report = wb.check_readback(self.board, self.board, {})["silkText"]
        self.assertEqual((report["status"], len(report["overlaps"])), ("overlap", 1))
        self.board["availability"]["silk"] = "not-requested"
        self.select()
        self.coords("J1", 30, 220, 180)
        self.rejected_without_mutation("丝印文字清单缺测")

    def test_empty_text_inventory_is_proven_by_bound_native_receipt(self):
        cap = self.board["capture"]
        del self.board["silk"]
        req = dict(action="pcb.silk.list", status="available", resultSha256=board_model.fingerprint({"count":0,"texts":[]}),
                   windowId=cap["windowId"], context={k:cap[k] for k in ("projectUuid","documentUuid","documentType","tabId")})
        cap["requests"] = [req]
        self.select()
        self.coords("J1", 30, 220, 180)
        self.assertEqual(self.plan()["count"], 1)
        req["resultSha256"] = "lost-data"
        self.select()
        self.coords("J1", 30, 220, 180)
        self.rejected_without_mutation("丝印文字清单缺测")

    def test_track_and_recovery_receipts_require_exact_ids_and_geometry(self):
        cap = self.board["capture"]
        receipt = dict(windowId=cap["windowId"],context=cap,mutationContextAvailable=True,mutationContext=cap,ok=True)
        opt = SimpleNamespace(action="track",easyeda="test-cli",client_config=None,net="CC1", layer=1, width=10,
                              x1=10,y1=20,x2=40,y2=60, ids="test-a,test-b")
        track = dict(primitiveId="new", net="CC1",layer=1,lineWidth=10,start={"x":10,"y":20},end={"x":40,"y":60})
        removed = dict(count=2,removed=[dict(primitiveId=k,kind="track") for k in ("test-a","test-b")])
        for action, result, ok in (("track",track,True), ("track",{**track,"net":"CC2"},False),
                ("track-delete",removed,True), ("track-delete",{**removed,"notDeleted":["test-b"]},False)):
            opt.action = action
            payload = json.dumps({**receipt,"result":result}).encode()
            with patch("online_copper.desktop_target"), patch("subprocess.run", return_value=Mock(stdout=payload)) as run, patch("builtins.print"):
                if ok:
                    online_copper.execute(self.board,opt)
                else:
                    with self.assertRaises(ValueError):
                        online_copper.execute(self.board,opt)
                self.assertEqual(run.call_args.args[0][-6:], ["--project",cap["projectUuid"],"--doc",cap["documentUuid"],"--window",cap["windowId"]])

    def test_measured_silk_position_rechecked_after_placement(self):
        self.coords("C1", 398, 344, 90)  # 10 mil translation
        fresh = copy.deepcopy(self.board)
        comp = by_ref(fresh["components"], "C1", "designator")
        comp["x"] += 10
        for pad in comp["pads"]:
            pad["x"] += 10
        for k in ("minX","maxX"):
            comp["bbox"][k] += 10
        with self.assertRaisesRegex(ValueError, "丝印位置"):
            self.verify(fresh)
        for k in ("MinX", "MaxX"):
            fresh["silk"][0]["BBox"][k] += 10
        self.assertEqual(self.verify(fresh)["silkText"]["measured"], 3)
        fresh["silk"][0]["BBox"] = fresh["silk"][-1]["BBox"]
        with self.assertRaisesRegex(ValueError, "丝印重叠"):
            self.verify(fresh)

    def test_batch_vacates_occupied_slot_before_writing(self):
        self.coords("U1", 388, 344, 180)
        self.coords("C1", 215, 344, 90)
        self.assertEqual([m["ref"] for m in self.plan()["moves"]], ["C1", "U1"])
        self.coords("C1", 510, 340, 90)
        self.rejected_without_mutation("中途冲突")

    def test_online_guard_for_every_copper_action(self):
        cap = self.board["capture"]
        window = dict(windowId=cap["windowId"], host={"kind":"electron"}, easyedaVersion="fixture", context=cap)
        with tempfile.TemporaryDirectory() as d:
            config = Path(d)/"config.json"
            config.write_text('{"type":"ONLINE"}')
            for why in ("offline", "browser", "project", "doc", "tab", "window", "duplicate-window"):
                with self.subTest(why=why):
                    w = copy.deepcopy(window)
                    config.write_text(json.dumps(dict(type="OFFLINE" if why=="offline" else "ONLINE")))
                    if why=="browser":
                        w["host"]["kind"] = "browser"
                    for case, field in (("project","projectUuid"), ("doc","documentUuid"), ("tab","tabId")):
                        if why==case:
                            w["context"][field]="wrong"
                    if why=="window":
                        w["windowId"]="wrong"
                    rows = [w,w] if why=="duplicate-window" else [w]
                    for action in ("track", "track-delete", "save", "reload"):
                        opt=SimpleNamespace(action=action, easyeda="test-cli", client_config=config, ids="known",
                                            net="fixture", layer=1, width=10, x1=0, y1=0, x2=10, y2=10)
                        with patch("subprocess.run", return_value=Mock(stdout=json.dumps(dict(found=dict(raw=dict(windows=rows)))).encode())) as run:
                            with self.assertRaises(ValueError):
                                online_copper.execute(self.board, opt)
                            self.assertEqual([c.args[0] for c in run.call_args_list], [["test-cli","health"]])
            config.write_text('{"type":"ONLINE"}')
            with patch("subprocess.run", return_value=Mock(stdout=json.dumps(dict(found=dict(raw=dict(windows=[window])))).encode())):
                self.assertEqual(desktop_online.desktop_target(self.board, config, "test-cli")["workMode"], "ONLINE")

    def test_placement_rechecks_mode_before_modify_save_and_reload(self):
        client = wb.Live(self.target, Path("."), "fixture-cli")
        client.board = self.board
        client.command = Mock()
        client.guard = Mock(side_effect=ValueError("mode changed"))
        with self.assertRaisesRegex(ValueError,"mode changed"):
            client.modify(dict(primitiveId="x",patch={}))
        with self.assertRaisesRegex(ValueError,"mode changed"):
            client.save_reload()
        client.command.assert_not_called()
        client.guard.side_effect = [None, ValueError("mode changed")]
        client.command.return_value = dict(ok=True,windowId=self.target["windowId"],context=self.board["capture"],result={"saved":True})
        with self.assertRaisesRegex(ValueError,"mode changed"):
            client.save_reload()
        self.assertEqual([c.args[0] for c in client.command.call_args_list], ["save"])

    def test_mutation_receipt_and_reopened_tab_must_match_health_and_readback(self):
        client = wb.Live(self.target, Path("."), "fixture-cli")
        client.board = self.board
        client.guard = Mock()
        cap = self.board["capture"]
        receipt = dict(ok=True,windowId=cap["windowId"],context=cap,mutationContextAvailable=True,mutationContext=cap,result={"saved":True})
        for key in ("context","mutationContext"):
            wrong = {**receipt, key: {**cap,"tabId":"other"}}
            client.command = Mock(return_value=wrong)
            with self.assertRaisesRegex(ValueError,"标签页"):
                client.action_result("save",["pcb","save"])
            with patch("online_copper.desktop_target"), patch("subprocess.run", return_value=Mock(stdout=json.dumps(wrong).encode())), patch("builtins.print"):
                with self.assertRaisesRegex(ValueError,"标签页"):
                    online_copper.execute(self.board,SimpleNamespace(action="save",client_config=None,easyeda="test-cli"))
        client.reloaded_tab = "fresh-tab"
        client.command = Mock(return_value=self.board)
        with self.assertRaisesRegex(ValueError,"重开回执"):
            client.capture(self.board,"after-reload")

    def test_cli_requires_same_selected_file_and_new_directory(self):
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            args = ["apply"]
            for name, obj in (("board", self.board), ("project", self.project), ("candidate", self.candidate)):
                path = directory / (name + ".json")
                path.write_text(json.dumps(obj))
                args.extend(["--" + name, str(path)])
            args.extend(["--selected-sha256", "other", "--doc-uuid", "doc", "--project-uuid", "project",
                         "--window", "test", "--evidence-dir", str(directory / "new")])
            self.assertEqual(wb.main(args), 1)
            self.assertFalse((directory / "new").exists())
