"""Automatic checks of the web interface that need neither Julia nor a browser (standard library only).
Run from this folder (webdemo) with the project's Python:   python -m unittest discover -s tests -v
They check: the parameter schema, how a scenario is written as my_changes.dat, what the server accepts and refuses, the local-only guard,
the Excel export, the fingerprints that keep cached references honest, and that the page files agree with the schema."""

import http.client
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from xml.dom import minidom

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "backend"))
import _isolate  # first: nothing is written to the user's real results folder

TMP = _isolate.TMP
import fingerprint
import layers
import scenario_text
import schema
import server
import xlsx  # noqa: E402

_isolate.check(server)

CAT = server.catalog()[0]
TECH, RES = "WIND_ONSHORE", CAT["resources"][0]["id"]  # a technology whose maximum capacity is not zero


def good(**kw):
    d = {
        "mode": "snapshot",
        "year": 2030,
        "limit_min": 5,
        "changes": [{"param": "c_inv", "scope": "item", "target": TECH, "op": "mult", "value": 0.7, "years": None}],
        "carbon": {"caps": []},
        "transition": [],
        "demand": [],
    }
    d.update(kw)
    return d


class PresetTests(unittest.TestCase):
    def test_every_quick_start_preset_exists_in_the_model(self):
        """The "Quick start" chips of the page name technologies and parameters by hand: a renamed one would break silently."""
        import re

        js = (Path(__file__).resolve().parents[1] / "static" / "js" / "run-form.js").read_text(encoding="utf8")
        found = re.findall(r'param: "(\w+)", scope: "item", target: "(\w+)"', js[js.index("const PRESETS") : js.index("const YEARS")])
        self.assertGreaterEqual(len(found), 4)
        ids = {x["id"] for x in CAT["technologies"] + CAT["resources"]}
        for param, target in found:
            self.assertIn(param, schema.PARAMS, param)
            self.assertIn(target, ids, f"the preset on {target} names an item that is not in the catalogue")


class SchemaTests(unittest.TestCase):
    def test_every_parameter_is_complete(self):
        for k, p in schema.PARAMS.items():
            self.assertIn(p["applies"], ("tech", "res", "system"), k)
            self.assertIn(p["tab"], ("costs", "limits", "carbon", "demand", "shares", "flows"), k)
            self.assertIn(p["op"], ("mult", "set"), k)
            self.assertIn(p["kind"], ("let", "use"), k)
            if p["kind"] == "use":
                self.assertIn(p["sign"], ("<=", ">="), k)
            for f in ("title", "label", "unit", "hint"):
                self.assertTrue(p[f], f"{k}.{f}")

    def test_transition_entries(self):
        for k, t in schema.TRANSITION.items():
            self.assertLessEqual(t["min"], t["max"], k)
            for f in ("title", "label", "help", "unit", "sens_label", "sens_unit"):
                self.assertTrue(t[f], f"{k}.{f}")

    def test_public_is_json_and_matches(self):
        pub = json.loads(json.dumps(schema.public()))
        self.assertEqual([p["name"] for p in pub["params"]], list(schema.PARAMS))
        self.assertEqual([t["name"] for t in pub["transition"]], list(schema.TRANSITION))

    def test_server_uses_the_schema(self):
        self.assertEqual(set(server.PARAMS), set(schema.PARAMS))
        self.assertEqual(set(server.TRANSITION), set(schema.TRANSITION))
        self.assertEqual(server.LAYER_NAMES, schema.LAYERS)

    def test_every_parameter_is_accepted_by_the_server(self):
        for k, p in schema.PARAMS.items():
            if p["applies"] == "system":
                continue  # checked in TestSystemParameters
            target = TECH if p["applies"] == "tech" else RES
            c = server.validate_change(
                {"param": k, "scope": "item", "target": target, "op": p["op"], "value": 1.0, "years": None, **({"flow": "ELECTRICITY_LV"} if p.get("flow") else {})},
                False,
            )
            self.assertEqual(c["items"], [target])

    def test_refvalues_only_hold_schema_parameters(self):
        ref = json.loads((HERE / "data" / "refvalues.json").read_text(encoding="utf8"))
        for year, params in ref.items():
            self.assertLessEqual(
                set(params) - {"monthly"},
                set(schema.let_params()) | set(schema.system_params()),
                f"refvalues.json {year} has a parameter the schema does not know: rebuild it",
            )


class TextTests(unittest.TestCase):
    def ch(self, **kw):
        c = {"param": "c_inv", "items": ["X"], "op": "mult", "value": 0.7, "years": None}
        c.update(kw)
        return {"changes": [c]}

    def test_snapshot_multiplier_covers_all_years_of_the_table(self):
        self.assertEqual(
            scenario_text.changes_text(self.ch(), mode="snapshot", year=2030),
            "for {y in YEARS} { let c_inv[y,'X'] := c_inv[y,'X'] * 0.7; }" + chr(10),
        )

    def test_pathway_years(self):
        t = scenario_text.changes_text(self.ch(years=[2040, 2050]), mode="pathway")
        self.assertEqual(
            t.splitlines(),
            [
                "let c_inv['YEAR_2040','X'] := c_inv['YEAR_2040','X'] * 0.7;",
                "let c_inv['YEAR_2050','X'] := c_inv['YEAR_2050','X'] * 0.7;",
            ],
        )

    def test_some_months_of_a_monthly_parameter(self):
        t = scenario_text.changes_text(self.ch(param="c_op", op="set", value=0.05, years=[2040], months=[3, 7]), mode="pathway")
        self.assertEqual(t.splitlines(), ["let c_op['YEAR_2040','X',3] := 0.05;", "let c_op['YEAR_2040','X',7] := 0.05;"])
        t = scenario_text.changes_text(self.ch(param="c_op", months=[3]), mode="snapshot", year=2030)
        self.assertEqual(t.strip(), "for {y in YEARS} { let c_op[y,'X',3] := c_op[y,'X',3] * 0.7; }")

    def test_monthly_parameter(self):
        t = scenario_text.changes_text(self.ch(param="c_op", years=[2040]), mode="pathway")
        self.assertEqual(
            t.strip(), "for {m in PERIODS} { let c_op['YEAR_2040','X',m] := c_op['YEAR_2040','X',m] * 0.7; }"
        )

    def test_set_value(self):
        t = scenario_text.changes_text(self.ch(param="f_max", op="set", value=0.0, years=[2030]), mode="pathway")
        self.assertEqual(t.strip(), "let f_max['YEAR_2030','X'] := 0.0;")

    def test_use_limits(self):
        t = scenario_text.changes_text(self.ch(param="use_max", op="set", value=5.0, years=[2030]), mode="pathway")
        self.assertEqual(t.strip(), "subject to web_use_1: Annual_Res['YEAR_2030','X'] <= 5.0;")
        t = scenario_text.changes_text(
            self.ch(param="use_min", op="mult", value=0.5, years=[2030]), {"X": 10.0}, "snapshot", 2030
        )
        self.assertEqual(t.strip(), "subject to web_use_1: Annual_Res['YEAR_2030','X'] >= 5.0;")

    def test_new_parameter_needs_only_a_schema_entry(self):
        schema.PARAMS["co2_prod"] = dict(
            applies="res", tab="costs", title="t", label="l", unit="u", op="mult", kind="let", ref_default=0, hint="h"
        )
        try:
            t = scenario_text.changes_text(self.ch(param="co2_prod", years=[2030]), mode="pathway")
            self.assertEqual(t.strip(), "let co2_prod['YEAR_2030','X'] := co2_prod['YEAR_2030','X'] * 0.7;")
            self.assertIn("co2_prod", schema.let_params("res"))
            self.assertIn("co2_prod", [p["name"] for p in schema.public()["params"]])
        finally:
            del schema.PARAMS["co2_prod"]

    def test_transition(self):
        self.assertEqual(
            scenario_text.transition_text({"transition": [{"param": "limit_LT_renovation", "value": 0.2}]}).strip(),
            "let limit_LT_renovation := 0.2;",
        )
        t = scenario_text.transition_text({"transition": [{"param": "max_inv_phase", "value": 5.0}]}).splitlines()
        self.assertEqual(len(t), 5)
        self.assertTrue(all(x.startswith("let max_inv_phase[") for x in t))

    def test_carbon(self):
        base = {"gwp": 1000.0, "gwp_y": {2050: 10.0}}
        cap = lambda op, v: {"carbon": {"caps": [{"op": op, "value": v, "years": [2050]}]}}
        self.assertEqual(
            scenario_text.carbon_text(cap("set", 5.0), base, "pathway", None).strip(),
            "let gwp_limit['YEAR_2050'] := 5.0;",
        )
        self.assertEqual(
            scenario_text.carbon_text(cap("mult", 0.5), base, "pathway", None).strip(),
            "let gwp_limit['YEAR_2050'] := 5.0;",
        )
        self.assertEqual(
            scenario_text.carbon_text(cap("none", 0), base, "pathway", None).strip(),
            "let gwp_limit['YEAR_2050'] := Infinity;",
        )
        s = {"carbon": {"caps": [{"op": "mult", "value": 0.5, "years": None}]}}
        self.assertEqual(
            scenario_text.carbon_text(s, base, "snapshot", 2030).strip(),
            "subject to web_gwp_1: TotalGWP['YEAR_2030'] <= 500.0;",
        )

    def test_demand_only_writes_existing_pairs(self):
        d = {
            "demand": [{"layer": "LIGHTING", "sectors": ["HOUSEHOLDS", "NO_SUCH_SECTOR"], "value": 0.8, "years": None}]
        }
        t = scenario_text.demand_text(d, "snapshot", 2030).strip()
        self.assertEqual(
            t,
            "let end_uses_demand_year['YEAR_2030','LIGHTING','HOUSEHOLDS'] := end_uses_demand_year['YEAR_2030','LIGHTING','HOUSEHOLDS'] * 0.8;",
        )


class ValidateTests(unittest.TestCase):
    def refused(self, d):
        self.assertRaises(Exception, server.validate, d)

    def test_accepts_good_requests(self):
        mode, year, p = server.validate(good())
        self.assertEqual((mode, year, p["limit"]), ("snapshot", 2030, 300))
        self.assertIn("Investment cost", p["changes"][0]["desc"])
        server.validate(good(mode="pathway", changes=[dict(good()["changes"][0], years=[2040])]))

    def test_refuses_what_it_should(self):
        c = good()["changes"][0]
        self.refused(good(changes=[dict(c, param="not_a_parameter")]))
        self.refused(good(changes=[dict(c, target="NOT_AN_ITEM")]))
        self.refused(good(changes=[dict(c, value=11)]))  # a multiplier above 10
        self.refused(good(changes=[dict(c, value=-1)]))
        self.refused(good(changes=[dict(c, years=[2040])]))  # years only exist in a pathway
        self.refused(good(mode="pathway", changes=[dict(c, years=[2025])]))  # 2025 is historical
        self.refused(good(changes=[c] * 26))
        self.refused(good(year=1999))
        self.refused(good(mode="weekly"))
        self.refused(good(limit_min=1))
        self.refused(good(transition=[{"param": "limit_LT_renovation", "value": 0.2}]))  # transition: pathway only
        self.refused(good(mode="pathway", transition=[{"param": "limit_LT_renovation", "value": 99}]))
        self.refused(good(mode="pathway", carbon={"budget": "12", "caps": []}))
        self.refused(good(demand=[{"layer": "NOT_A_LAYER", "sector": None, "value": 1}]))
        self.refused(good(demand=[{"layer": "LIGHTING", "sector": None, "value": 50}]))

    def test_demand_and_transition(self):
        _, _, p = server.validate(
            good(
                mode="pathway",
                demand=[{"layer": "LIGHTING", "sector": None, "value": 0.8, "years": [2040]}],
                transition=[{"param": "max_inv_phase", "value": 5000}],
                carbon={"budget": "67", "caps": []},
            )
        )
        self.assertEqual(p["demand"][0]["years"], [2040])
        self.assertIn("5,000", p["transition"][0]["desc"])
        self.assertEqual(p["carbon"]["budget_kt"], 883428)
        _, _, q = server.validate(
            good(mode="pathway", carbon={"budget_kt": 700000, "caps": []})
        )  # any value, from the slider
        self.assertEqual((q["carbon"]["budget"], q["carbon"]["budget_kt"]), ("custom", 700000))
        _, _, q = server.validate(
            good(mode="pathway", carbon={"budget_kt": 883428, "caps": []})
        )  # the value of a preset is recognised
        self.assertEqual(q["carbon"]["budget"], "67")
        self.refused(good(mode="pathway", carbon={"budget_kt": 5, "caps": []}))
        self.refused(good(mode="snapshot", carbon={"budget_kt": 700000, "caps": []}))


class BaseScenarioTests(unittest.TestCase):
    def test_base_scenario_of_an_analysis(self):
        sc = {"carbon": {"budget_kt": 500000, "caps": []}, "changes": [], "transition": [], "demand": []}
        b = server.validate_base({"scenario": sc}, "pathway", 2030)
        self.assertEqual(b["carbon"]["budget_kt"], 500000)
        self.assertTrue(b["descs"])
        self.assertIsNone(server.validate_base({}, "pathway", 2030))
        self.assertIsNone(server.validate_base({"scenario": {"carbon": {}}}, "snapshot", 2030))
        with self.assertRaises(AssertionError):  # a budget only exists in a pathway
            server.validate_base({"scenario": sc}, "snapshot", 2030)

    def test_constraint_names_do_not_collide(self):
        c = {"changes": [{"param": "use_max", "items": ["NG"], "op": "set", "value": 1.0, "years": None}]}
        if "use_max" in schema.PARAMS:
            a = scenario_text.changes_text(c, mode="snapshot", year=2030, tag="base")
            b = scenario_text.changes_text(c, mode="snapshot", year=2030)
            self.assertNotEqual(a, b)


class FingerprintTests(unittest.TestCase):
    def test_cache_states(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        self.assertEqual(fingerprint.cache_state(d), "empty")
        (d / "base_2030.json").write_text("{}")
        self.assertEqual(fingerprint.cache_state(d), "legacy")  # newer than every data file
        old = time.time() - 10**8
        os.utime(d / "base_2030.json", (old, old))
        self.assertEqual(fingerprint.cache_state(d), "stale")  # older than the data: not trusted
        fingerprint.stamp_cache(d)
        self.assertEqual(fingerprint.cache_state(d), "ok")
        (d / "fingerprint.json").write_text(json.dumps({"data": "x", "code": "y"}))
        self.assertEqual(fingerprint.cache_state(d), "stale")

    def test_line_endings_do_not_change_the_hash(self):
        a, b = Path(TMP) / "a.dat", Path(TMP) / "b.dat"
        a.write_bytes(b"let x := 1;\nlet y := 2;\n")
        b.write_bytes(b"let x := 1;\r\nlet y := 2;\r\n")
        self.assertEqual(fingerprint._digest(a), fingerprint._digest(b))
        b.write_bytes(b"let x := 1;\r\nlet y := 33;\r\n")
        self.assertNotEqual(fingerprint._digest(a), fingerprint._digest(b))

    def test_built_lists_are_current(self):
        self.assertEqual(
            fingerprint.stale_built(),
            [],
            "catalog.json / refvalues.json do not match the data: run tools/build_all.py",
        )


class XlsxTests(unittest.TestCase):
    def test_workbook_is_well_formed(self):
        b = xlsx.workbook(
            [
                ("Run: 1/2", [["H1", "H2"], ["x < & >", 1.5], [None, float("nan")], ["\x01bad", float("inf")]]),
                ("B", [["only header"]]),
            ]
        )
        z = zipfile.ZipFile(io.BytesIO(b))
        for n in z.namelist():
            minidom.parseString(z.read(n))
        self.assertIn("xl/worksheets/sheet2.xml", z.namelist())
        self.assertNotIn(":", re.search(r'<sheet name="([^"]+)"', z.read("xl/workbook.xml").decode()).group(1))


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def call(self, method, path, body=None, host=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict(headers or {})
        h["Host"] = host or f"localhost:{self.port}"
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def test_page_carries_the_schema(self):
        st, data = self.call("GET", "/")
        html = data.decode()
        self.assertEqual(st, 200)
        self.assertNotIn("__SCHEMA__", html)
        m = re.search(r"window\.SCHEMA = (\{.*?\});[ ]*//", html, re.S)
        self.assertEqual([p["name"] for p in json.loads(m.group(1))["params"]], list(schema.PARAMS))

    def test_every_script_of_the_page_exists_and_is_served(self):
        html = (HERE / "index.html").read_text(encoding="utf8")
        srcs = re.findall(r'(?:src|href)="(/static/[^"]+)"', html)
        self.assertTrue(srcs)
        for s in srcs:
            self.assertTrue((HERE / s.lstrip("/")).is_file(), s)
            self.assertEqual(self.call("GET", s)[0], 200, s)

    def test_static_cannot_leave_its_folder(self):
        self.assertEqual(self.call("GET", "/static/../server.py")[0], 404)
        self.assertEqual(self.call("GET", "/static/..%2fserver.py")[0], 404)

    def test_only_this_machine_is_served(self):
        self.assertEqual(self.call("GET", "/status", host="evil.example.com")[0], 403)
        self.assertEqual(
            self.call("GET", "/status", headers={"Origin": "http://evil.example.com"})[0], 403
        )  # a page of another site
        self.assertEqual(self.call("GET", "/status")[0], 200)

    def test_validate_and_run(self):
        self.assertEqual(self.call("POST", "/validate", good())[0], 200)
        self.assertEqual(self.call("POST", "/validate", good(year=1999))[0], 400)
        self.assertEqual(self.call("POST", "/run", good(year=1999))[0], 400)
        st, data = self.call("POST", "/run", good(name="<b>x</b>"))
        self.assertEqual(st, 200)
        jid = json.loads(data)["id"]
        job = server.JOBS[jid]
        self.assertEqual(job["status"], "queued")  # no worker here: it stays in the queue
        self.assertEqual(
            job["request"]["changes"][0]["param"], "c_inv"
        )  # the page's own request is kept: "edit as a new run"
        self.assertNotIn("<", job["name"])

    def test_export(self):
        base = {
            "cost": 100.0,
            "gwp": 50.0,
            "cap": {"A": 1.0},
            "cap_all": {"A": 1.0, "B": 2.0},
            "res": {"R": 3.0},
            "use": {"R": 3.0},
            "status": "optimal",
        }
        mine = dict(base, cost=110.0, cap_all={"A": 2.0}, seconds=3.0)
        server.JOBS["abcd1234"] = {
            "status": "done",
            "mode": "snapshot",
            "year": 2030,
            "created": time.time(),
            "name": "My run",
            "params": {"changes": [{"desc": "Investment cost of A: x0.7"}]},
            "result": {"mode": "snapshot", "base": base, "mine": mine},
        }
        st, data = self.call("GET", "/export/abcd1234.xlsx")
        self.assertEqual(st, 200)
        z = zipfile.ZipFile(io.BytesIO(data))
        names = re.findall(r'<sheet name="([^"]+)"', z.read("xl/workbook.xml").decode())
        self.assertEqual(names[:4], ["Run info", "Summary", "Scenario", "Capacities"])
        vals = [float(v) for v in re.findall(r"<v>([^<]+)</v>", z.read("xl/worksheets/sheet2.xml").decode())]
        self.assertEqual(vals[:2], [100.0, 110.0])
        self.assertAlmostEqual(vals[2], 10.0)  # reference, this run, +10 % cost
        self.assertEqual(self.call("GET", "/export/zzzzzzzz.xlsx")[0], 404)
        self.assertEqual(self.call("GET", "/export/..%2f..%2fx.xlsx")[0], 404)


class PageTests(unittest.TestCase):
    """The page must not keep its own copy of what the schema describes."""

    def test_no_hard_coded_parameter_lists(self):
        src = "".join(
            p.read_text(encoding="utf8") for p in [HERE / "index.html"] + list((HERE / "static").rglob("*.js"))
        )
        for pattern in (
            'tech:[["c_inv"',
            "const HINTS={",
            "const TR=[[",
            "const LAYER_NAMES={",
            'const BUDGET_DESC={"67"',
            '{id:"limit_LT_renovation"',
        ):
            self.assertNotIn(pattern, src, "a list the schema already provides is written again in the page")


class MacAppTests(unittest.TestCase):
    """The ES-QC.app written by `launch.py --shortcut` on macOS (the structure only: the icon needs the macOS tools)."""

    def test_bundle_structure(self):
        import plistlib

        import launch

        with tempfile.TemporaryDirectory() as d:
            app = launch.create_macos_app(Path(d))
            info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
            self.assertEqual(info["CFBundleExecutable"], "ES-QC")
            script = app / "Contents" / "MacOS" / "ES-QC"
            self.assertTrue(script.read_text().startswith("#!/bin/sh"))
            self.assertIn("launch.py", script.read_text())
            launch.create_macos_app(Path(d))  # running the command again replaces it without error
            self.assertTrue(script.is_file())

    def test_foreign_folder_is_not_deleted(self):
        from unittest import mock

        import launch

        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "ES-QC.app").mkdir()
            with mock.patch.object(launch, "fail", side_effect=SystemExit):  # the real one opens a dialog
                with self.assertRaises(SystemExit):
                    launch.create_macos_app(Path(d))
            self.assertTrue((Path(d) / "ES-QC.app").is_dir())



class TestProvenance(unittest.TestCase):
    def test_provenance_lists_changed_files(self):
        prov = fingerprint.provenance()
        self.assertEqual(fingerprint.changed_since(prov), [])
        self.assertIsNone(fingerprint.changed_since(None))
        old = dict(prov, data="x", files=dict(prov["files"]))
        k = sorted(old["files"])[0]
        old["files"][k] = "0" * 10
        self.assertEqual(fingerprint.changed_since(old), [k])

    def test_light_job_reports_version_not_files(self):
        j = {"status": "done", "mode": "snapshot", "provenance": fingerprint.provenance()}
        d = server.light(dict(j, id="t"))
        self.assertNotIn("provenance", d)
        self.assertEqual(d["version"]["changed"], [])
        self.assertIsNone(server.light({"status": "done", "mode": "snapshot", "id": "o"})["version"])


class TestNewParameters(unittest.TestCase):
    def change(self, **kw):
        c = {"param": "lifetime", "scope": "item", "target": TECH, "op": "mult", "value": 0.5, "years": None}
        return server.validate_change({**c, **kw}, False)

    def test_lifetime_and_hurdle_accept_both_ways(self):
        self.assertEqual(self.change()["items"], [TECH])
        self.assertEqual(self.change(op="set", value=30)["value"], 30)
        self.change(param="i_hurdle", op="set", value=0.08)

    def test_bounds_are_enforced(self):
        for kw in (dict(op="set", value=0), dict(param="i_hurdle", op="set", value=0), dict(param="c_p", op="set", value=1.5)):
            with self.assertRaises(AssertionError):
                self.change(**kw)

    def test_shares_can_only_be_set(self):
        self.change(param="fmax_perc", op="set", value=0.4)
        with self.assertRaises(AssertionError):
            self.change(param="fmax_perc", op="mult", value=2)

    def test_written_as_let(self):
        t = scenario_text.changes_text({"changes": [self.change(param="fmax_perc", op="set", value=0.4)]})
        self.assertIn("let fmax_perc[y,'" + TECH + "'] := 0.4;", t)


LIMIT_CASES = {  # (changes already in the scenario, the change being added): the page and the server must agree on each
    "capacity max below min": ([("f_min", 5)], ("f_max", 2), True),
    "capacity min above max": ([("f_max", 2)], ("f_min", 5), True),
    "production max below min": ([("out_min", 50)], ("out_max", 10), True),
    "production min above max": ([("out_max", 10)], ("out_min", 50), True),
    "consistent limits": ([("f_min", 1)], ("f_max", 20), False),
}


def limit_change(p, v):
    return {"param": p, "scope": "item", "target": TECH, "op": "set", "value": v, "years": None}


class TestPublicShareFixed(unittest.TestCase):
    """The model needs min == max for the public short-distance share (schoolbus quotient): refused before the model is built."""

    def req(self, *params_values):
        ch = [{"param": p, "scope": "system", "op": "set", "value": v, "years": None, "items": ["*"]} for p, v in params_values]
        return dict(good(mode="pathway", changes=[]), changes=ch)

    def test_a_maximum_alone_is_refused(self):
        with self.assertRaises(AssertionError) as e:
            server.validate(self.req(("share_mobility_public_max_sd", 0.4)))
        self.assertIn("must be fixed", str(e.exception))

    def test_a_minimum_alone_is_refused(self):
        with self.assertRaises(AssertionError):
            server.validate(self.req(("share_mobility_public_min_sd", 0.1)))

    def test_both_equal_is_accepted(self):
        server.validate(self.req(("share_mobility_public_max_sd", 0.4), ("share_mobility_public_min_sd", 0.4)))

    def test_other_shares_may_differ(self):
        server.validate(self.req(("share_private_suv_max_sd", 0.8)))


class TestLimitOrderMultiplied(unittest.TestCase):
    """Found by running scenarios for real: halving the maximum of HYDRO_DAM (its minimum is the existing stock) stops the model."""

    def run_with(self, *changes):
        return server.validate(good(year=2050, changes=list(changes)))

    def ch(self, param, op, value, **kw):
        return dict({"param": param, "scope": "item", "target": "HYDRO_DAM", "op": op, "value": value, "years": None}, **kw)

    def test_a_multiplied_maximum_below_the_minimum_is_refused(self):
        with self.assertRaises(AssertionError) as e:
            self.run_with(self.ch("f_max", "mult", 0.5))
        self.assertIn("below the minimum", str(e.exception))

    def test_a_multiplied_maximum_above_the_minimum_is_fine(self):
        self.run_with(self.ch("f_max", "mult", 1.5))

    def test_a_multiplied_minimum_above_the_maximum_is_refused(self):
        with self.assertRaises(AssertionError):
            self.run_with(self.ch("f_min", "mult", 2))

    def test_both_lowered_together_is_fine(self):
        self.run_with(self.ch("f_max", "mult", 0.5), self.ch("f_min", "mult", 0.5))

    def test_a_whole_category_is_checked_too(self):
        grp = next(t for t in server.catalog()[0]["technologies"] if t["id"] == "HYDRO_DAM")
        with self.assertRaises(AssertionError):
            self.run_with({"param": "f_max", "scope": "sub", "group": grp["group"], "sub": grp["sub"], "op": "mult", "value": 0.5, "years": None})


class TestUnits(unittest.TestCase):
    """The schema gives GW and GWh; carbon capture and vehicles have their own units."""

    def test_unit_follows_the_technology(self):
        u = server.unit_for
        self.assertEqual(u("GW", ["CARBON_CAPTURE_AMINES"]), "kt CO2/h")
        self.assertEqual(u("GWh", ["DEEP_SALINE"]), "kt CO2")
        self.assertEqual(u("M$/GW", ["DAC_LT"]), "M$/(kt CO2/h)")
        self.assertEqual(u("M$/GW/year", ["CARBON_CAPTURE_MOF"]), "M$/(kt CO2/h)/year")
        self.assertEqual(u("GW", ["CAR_EV"]), "Mpkm/h")
        self.assertEqual(u("GW", ["SEMI_LH_EV"]), "Mtkm/h")
        self.assertEqual(u("GW", ["WIND_ONSHORE"]), "GW")
        self.assertEqual(u("GW", ["WIND_ONSHORE", "DAC_LT"]), "GW")  # mixed families: the schema's unit

    def test_description_of_a_change_uses_it(self):
        c = {"param": "f_max", "scope": "item", "target": "CARBON_CAPTURE_AMINES", "op": "set", "value": 5, "years": None}
        p = server.validate(good(changes=[c]))[2]
        desc = p["changes"][0]["desc"]
        self.assertIn("kt CO2/h", desc)


class TestLimitOrder(unittest.TestCase):
    def test_a_minimum_above_its_maximum_is_refused(self):
        for name, (before, new, refused) in LIMIT_CASES.items():
            changes = [limit_change(*x) for x in before] + [limit_change(*new)]
            if refused:
                with self.assertRaises(AssertionError, msg=name):
                    server.validate(good(changes=changes))
            else:
                server.validate(good(changes=changes))


class TestSystemParameters(unittest.TestCase):
    def test_year_value_in_pathway_only(self):
        c = {"param": "ccs_limit", "scope": "system", "op": "set", "value": 600, "years": [2030, 2035]}
        out = server.validate_change(c, True)
        self.assertEqual(out["years"], [2030, 2035])
        with self.assertRaises(AssertionError):
            server.validate_change(c, False)
        with self.assertRaises(AssertionError):
            server.validate_change(dict(c, value=1e12), True)

    def test_profile_must_add_up_to_one(self):
        c = {"param": "heating_month", "scope": "system", "op": "set", "values": [1 / 12] * 12}
        self.assertAlmostEqual(sum(server.validate_change(c, False)["value"]), 1, places=5)
        with self.assertRaises(AssertionError):
            server.validate_change(dict(c, values=[0.2] * 12), False)

    def test_profile_as_the_page_sends_it(self):
        # the page sends the 12 values in "value" (no "values" key)
        c = {"param": "cooling_month", "scope": "system", "op": "set", "value": [0.0] * 4 + [0.058, 0.203, 0.484, 0.246, 0.009] + [0.0] * 3, "years": None}
        self.assertEqual(len(server.validate_change(c, False)["value"]), 12)
        server.validate(good(changes=[c]))

    def test_written_as_let(self):
        c = server.validate_change({"param": "ccs_limit", "scope": "system", "op": "set", "value": 600, "years": [2030]}, True)
        self.assertIn("let ccs_limit['YEAR_2030'] := 600", scenario_text.changes_text({"changes": [c]}, mode="pathway"))
        # the social discount rate is one value for all years, the historical ones included
        d = server.validate_change({"param": "SDR", "scope": "system", "op": "set", "value": 0.06, "years": [2030]}, True)
        self.assertIsNone(d["years"])
        self.assertIn("for {y in YEARS} { let SDR[y] := 0.06; }", scenario_text.changes_text({"changes": [d]}, mode="pathway"))
        m = server.validate_change({"param": "heating_month", "scope": "system", "op": "set", "values": [1 / 12] * 12}, False)
        t = scenario_text.changes_text({"changes": [m]})
        self.assertIn("let heating_month[1] := 0.083333;", t)
        self.assertEqual(t.count("let heating_month["), 12)


class TestConflicts(unittest.TestCase):
    def ch(self, param, **kw):
        return {"param": param, "scope": "item", "target": TECH, "op": "set", "value": 0.4 if "perc" in param else 100, "years": None, **kw}

    def test_max_production_and_max_share_exclude_each_other(self):
        d = good(changes=[self.ch("out_max"), self.ch("fmax_perc")])
        with self.assertRaises(AssertionError):
            server.validate(d)
        d = good(changes=[self.ch("out_min"), self.ch("fmin_perc")])
        with self.assertRaises(AssertionError):
            server.validate(d)

    def test_unrelated_or_different_year_is_fine(self):
        server.validate(good(changes=[self.ch("out_max"), self.ch("fmin_perc")]))
        server.validate(good(mode="pathway", changes=[self.ch("out_max", years=[2030]), self.ch("fmax_perc", years=[2040])]))
        with self.assertRaises(AssertionError):
            server.validate(good(mode="pathway", changes=[self.ch("out_max", years=[2030]), self.ch("fmax_perc", years=[2030, 2040])]))


class TestForcedZero(unittest.TestCase):
    def ch(self, param, item, value, **kw):
        return {"param": param, "scope": "item", "target": item, "op": "set", "value": value, "years": None, **kw}

    def test_minimum_share_on_a_technology_that_cannot_produce_is_refused(self):
        # WIND_ONSHORE has a maximum capacity of 0 in 2050 in the data: this was a real run that silently shut down a whole sector
        with self.assertRaises(AssertionError):
            server.validate(good(year=2050, changes=[self.ch("fmin_perc", "WIND_ONSHORE", 0.1)]))
        with self.assertRaises(AssertionError):
            server.validate(good(year=2050, changes=[self.ch("out_min", "WIND_ONSHORE", 100)]))

    def test_pathway_uses_the_pathway_values(self):
        # in the pathway data WIND_ONSHORE may produce in 2050 (it cannot in the snapshot data)
        server.validate(good(mode="pathway", changes=[self.ch("fmin_perc", "WIND_ONSHORE", 0.1, years=[2050])]))

    def test_allowed_when_the_capacity_is_raised_or_the_year_has_capacity(self):
        server.validate(good(year=2050, changes=[self.ch("f_max", "WIND_ONSHORE", 50), self.ch("fmin_perc", "WIND_ONSHORE", 0.1)]))
        server.validate(good(year=2030, changes=[self.ch("fmin_perc", "WIND_ONSHORE", 0.1)]))


class TestPathwayReferences(unittest.TestCase):
    def test_pathway_values_exist_and_only_hold_schema_parameters(self):
        pw = server.refvalues()["values_pathway"]
        self.assertTrue(pw, "refvalues_pathway.json is missing: run tools/build_all.py")
        known = set(schema.let_params()) | set(schema.system_params())
        for year, params in pw.items():
            self.assertLessEqual(set(params) - {"monthly"}, known, year)

    def test_by_year_values_come_from_the_pathway_model(self):
        r = server.refvalues()
        for k, p in schema.system_params().items():
            if p.get("pathway_only"):
                self.assertTrue(r["by_year"].get(k), k)


class TestMonthsAndInternal(unittest.TestCase):
    def one(self, **kw):
        return {"param": "c_op", "scope": "item", "target": "NG_EHP", "op": "set", "value": 0.05, "years": None, **kw}

    def test_a_month_is_validated_and_described(self):
        out = server.validate(good(mode="pathway", changes=[self.one(years=[2030], months=[3])]))
        txt = json.dumps(out, default=str)
        self.assertIn("Mar", txt)
        with self.assertRaises(AssertionError):
            server.validate(good(changes=[self.one(months=[13])]))
        with self.assertRaises(AssertionError):  # months only make sense for a monthly parameter
            server.validate(good(changes=[{**self.one(param="c_inv", op="mult", value=0.7), "months": [3]}]))

    def test_all_twelve_months_is_the_same_as_no_month(self):
        out = server.validate(good(changes=[self.one(months=list(range(1, 13)))]))
        self.assertNotIn(" in Jan", json.dumps(out, default=str))

    def test_parameters_page_data_hides_bookkeeping_and_edits_prices_by_month(self):
        body = json.loads(server.allparams_body())
        self.assertEqual(body["edit"]["c_op"]["shape"], "item_month")
        for name in ("years_active", "decom_allowed", "remaining_years", "trl", "diff_2015_phase", "k_security"):
            self.assertIn(name, body["internal"])
        self.assertNotIn("c_inv", body["internal"])


class TestLayers(unittest.TestCase):
    cell = {"p": "c_inv", "k": ["YEAR_2030", TECH], "v": 123.0}

    def tearDown(self):
        server.LAYERS.delete("Partner A")

    def test_cells_are_checked(self):
        self.assertEqual(server.validate_cells([self.cell])[0]["v"], 123.0)
        bad = [
            {**self.cell, "p": "layers_in_out"},  # not editable yet
            {**self.cell, "p": "nonsense"},
            {**self.cell, "k": ["YEAR_1999", TECH]},
            {**self.cell, "k": ["YEAR_2030", "NO_SUCH_TECH"]},
            {**self.cell, "k": ["YEAR_2030"]},
            {**self.cell, "v": -5},
            {**self.cell, "v": float("inf")},
            {"p": "c_op", "k": ["YEAR_2030", "ELECTRICITY_EHV", 13], "v": 0.1},
        ]
        for c in bad:
            with self.assertRaises((AssertionError, KeyError, ValueError), msg=str(c)):
                server.validate_cells([c])
        server.validate_cells([{"p": "c_op", "k": ["YEAR_2030", "ELECTRICITY_EHV", 3], "v": 0.1}])
        server.validate_cells([{"p": "SDR", "k": ["YEAR_2030"], "v": 0.03}])

    def test_a_layer_is_kept_and_used_by_a_run(self):
        server.LAYERS.save("Partner A", server.validate_cells([self.cell]))
        self.assertEqual([l["name"] for l in server.LAYERS.names()], ["Partner A"])
        mode, year, p = server.validate(good(layer="Partner A"))
        self.assertEqual(p["layer"]["n"], 1)
        self.assertEqual(p["layer"]["hash"], layers.digest(server.validate_cells([self.cell])))
        self.assertIsNone(server.validate(good())[2]["layer"])  # no layer: nothing changes
        with self.assertRaises(AssertionError):
            server.validate(good(layer="Nobody"))

    def test_the_list_says_which_references_are_computed_and_old_ones_are_dropped(self):
        cells = server.validate_cells([self.cell])
        server.LAYERS.save("Partner A", cells)
        h = layers.digest(cells)
        f = server.CACHE_DIR / f"base_2030_L{h}.json"
        f.write_text("{}")
        try:
            self.assertEqual([l["refs"] for l in server.layer_list() if l["name"] == "Partner A"], [["2030"]])
            server.LAYERS.save("Partner A", server.validate_cells([{**self.cell, "v": 5.0}]))  # edited: a new content, a new reference
            server.prune_layer_refs()
            self.assertFalse(f.exists())
            self.assertEqual([l["refs"] for l in server.layer_list() if l["name"] == "Partner A"], [[]])
        finally:
            f.unlink(missing_ok=True)

    def test_an_empty_layer_changes_nothing(self):
        server.LAYERS.save("Partner A", [])
        self.assertIsNone(server.validate(good(layer="Partner A"))[2]["layer"])

    def test_text_of_a_layer(self):
        cells = server.validate_cells([self.cell, {"p": "c_op", "k": ["YEAR_2040", "ELECTRICITY_EHV", 3], "v": 0.1}, {"p": "SDR", "k": ["YEAR_2030"], "v": 0.03}])
        t = layers.text(cells, "pathway")
        self.assertIn(f"let c_inv['YEAR_2030','{TECH}'] := 123.0;", t)
        self.assertIn("let c_op['YEAR_2040','ELECTRICITY_EHV',3] := 0.1;", t)
        self.assertIn("let SDR['YEAR_2030'] := 0.03;", t)
        snap = layers.text(cells, "snapshot", 2030)  # a snapshot only reads its own year
        self.assertIn("c_inv", snap)
        self.assertNotIn("c_op", snap)

    def test_the_hash_changes_with_the_content_not_the_order(self):
        a = {"p": "c_inv", "k": ["YEAR_2030", TECH], "v": 1.0}
        b = {"p": "c_inv", "k": ["YEAR_2035", TECH], "v": 2.0}
        self.assertEqual(layers.digest([a, b]), layers.digest([b, a]))
        self.assertNotEqual(layers.digest([a, b]), layers.digest([a, {**b, "v": 3.0}]))

    def test_the_lists_of_runs_do_not_carry_the_values(self):
        j = {"id": "x", "mode": "snapshot", "params": {"layer": {"name": "A", "n": 1, "hash": "h", "cells": [self.cell]}}}
        self.assertNotIn("cells", server.light(j)["params"]["layer"])


class TestShares(unittest.TestCase):
    def ch(self, param, value, **kw):
        return {"param": param, "scope": "system", "op": "set", "value": value, "years": None, **kw}

    def test_every_share_of_the_model_is_in_the_schema(self):
        model = {p["n"] for p in json.loads((HERE / "data" / "allparams.json").read_text(encoding="utf8"))["params"] if p["n"].startswith("share_")}
        mine = {k for k in schema.PARAMS if k.startswith("share_")}
        self.assertEqual(model, mine)

    def test_a_minimum_above_the_maximum_is_refused(self):
        with self.assertRaises(AssertionError):
            server.validate(good(year=2030, changes=[self.ch("share_public_rail_min_sd", 0.5)]))  # the reference maximum is 0.2687
        server.validate(good(year=2030, changes=[self.ch("share_public_rail_min_sd", 0.5), self.ch("share_public_rail_max_sd", 0.5)]))

    def test_a_layer_counts_when_the_shares_are_compared(self):
        server.LAYERS.save("Partner A", server.validate_cells([{"p": "share_public_rail_max_sd", "k": ["YEAR_2030"], "v": 0.6}]))
        try:
            server.validate(good(year=2030, layer="Partner A", changes=[self.ch("share_public_rail_min_sd", 0.5)]))
        finally:
            server.LAYERS.delete("Partner A")

    def test_shares_are_written_as_year_values(self):
        t = scenario_text.changes_text({"changes": [{"param": "share_public_schoolbus_min_sd", "items": ["*"], "op": "set", "value": 0.26, "years": [2030]}]}, mode="pathway")
        self.assertEqual(t.strip(), "let share_public_schoolbus_min_sd['YEAR_2030'] := 0.26;")


class TestFlows(unittest.TestCase):
    ch = {"param": "layers_in_out", "scope": "item", "target": "DEC_HP_ELEC", "flow": "ELECTRICITY_LV", "op": "mult", "value": 1.5, "years": None}

    def test_a_flow_change_is_checked_and_described(self):
        out = server.validate_change(self.ch, False)
        self.assertEqual(out["flow"], "ELECTRICITY_LV")
        self.assertIn("ELECTRICITY_LV", out["desc"])
        with self.assertRaises(AssertionError):
            server.validate_change({**self.ch, "flow": "NO_SUCH_LAYER"}, False)
        with self.assertRaises(AssertionError):
            server.validate_change({k: v for k, v in self.ch.items() if k != "flow"}, False)
        with self.assertRaises(AssertionError):
            server.validate_change({**self.ch, "scope": "group", "group": "Heat"}, False)

    def test_a_flow_can_be_negative_when_set(self):
        out = server.validate_change({**self.ch, "op": "set", "value": -0.25}, False)
        self.assertEqual(out["value"], -0.25)

    def test_a_flow_is_written_with_its_layer(self):
        t = scenario_text.changes_text({"changes": [{**server.validate_change({**self.ch, "years": None}, True)}]}, mode="pathway")
        self.assertIn("let layers_in_out['YEAR_2030','DEC_HP_ELEC','ELECTRICITY_LV'] := layers_in_out['YEAR_2030','DEC_HP_ELEC','ELECTRICITY_LV'] * 1.5;", t)

    def test_layers_hold_flows(self):
        c = {"p": "layers_in_out", "k": ["YEAR_2030", "DEC_HP_ELEC", "ELECTRICITY_LV"], "v": -0.25}
        self.assertEqual(server.validate_cells([c])[0]["v"], -0.25)
        for bad in ({**c, "k": ["YEAR_2030", "DEC_HP_ELEC", "NOPE"]}, {**c, "k": ["YEAR_2030", "NOT_A_TECH", "ELECTRICITY_LV"]}):
            with self.assertRaises(AssertionError):
                server.validate_cells([bad])
        self.assertIn("let layers_in_out['YEAR_2030','DEC_HP_ELEC','ELECTRICITY_LV'] := -0.25;", layers.text([c], "pathway"))


class TestVehicleVariants(unittest.TestCase):
    ch = {"scope": "item", "op": "mult", "value": 1.2, "years": None}

    def test_lifetime_and_hurdle_of_a_vehicle_apply_to_all_distances(self):
        for p in ("lifetime", "i_hurdle"):
            items = server.validate_change({**self.ch, "param": p, "target": "CAR_EV"}, False)["items"]
            self.assertEqual(set(items), {"CAR_EV", "CAR_EV_SD", "CAR_EV_MD", "CAR_EV_LD", "CAR_EV_ELD"})

    def test_a_flow_of_a_vehicle_applies_to_the_variants_that_have_it(self):
        out = server.validate_change({**self.ch, "param": "layers_in_out", "target": "CAR_EV", "flow": "ELECTRICITY_MV"}, False)
        self.assertEqual(set(out["items"]), {"CAR_EV_SD", "CAR_EV_MD", "CAR_EV_LD", "CAR_EV_ELD"})
        self.assertIn("all distances", out["desc"])

    def test_costs_are_defined_once_for_the_vehicle(self):
        self.assertEqual(server.validate_change({**self.ch, "param": "c_inv", "target": "CAR_EV"}, False)["items"], ["CAR_EV"])
        with self.assertRaises(AssertionError):
            server.validate_change({**self.ch, "param": "c_inv", "target": "CAR_EV_SD"}, False)

    def test_a_technology_without_variants_is_unchanged(self):
        self.assertEqual(server.validate_change({**self.ch, "param": "lifetime", "target": "WIND_ONSHORE"}, False)["items"], ["WIND_ONSHORE"])


class TestNonEnergyProducts(unittest.TestCase):
    def test_final_goods_are_not_offered(self):
        ids = {x["id"] for x in server.catalog()[0]["technologies"]}
        for gone in ("CUMENE_PROCESS", "FOOD_PROD_HP", "ETHYLENE_POLYMERIZATION", "STYRENE_POLYMERIZATION", "METHANOL_CARBONYLATION", "ETHANE_CRACKING"):
            self.assertNotIn(gone, ids)
        for kept in ("METHANOL_FT", "BIOMETHANOL_FT", "CO2_METHANOL", "DEC_HP_ELEC"):
            self.assertIn(kept, ids)

    def test_a_change_on_a_final_good_is_refused(self):
        with self.assertRaises(Exception):
            server.validate_change({"param": "c_inv", "scope": "item", "target": "FOOD_PROD_HP", "op": "mult", "value": 1.1, "years": None}, False)

if __name__ == "__main__":
    unittest.main()
