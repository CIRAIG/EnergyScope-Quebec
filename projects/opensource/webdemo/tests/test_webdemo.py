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
TMP = tempfile.mkdtemp(prefix="esqc_test_")
os.environ["ESQC_WEBDEMO_DATA"] = TMP  # before importing the server: nothing is written to the real results folder
import fingerprint
import scenario_text
import schema
import server
import xlsx  # noqa: E402

CAT = server.catalog()[0]
TECH, RES = CAT["technologies"][0]["id"], CAT["resources"][0]["id"]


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


class SchemaTests(unittest.TestCase):
    def test_every_parameter_is_complete(self):
        for k, p in schema.PARAMS.items():
            self.assertIn(p["applies"], ("tech", "res"), k)
            self.assertIn(p["tab"], ("costs", "limits"), k)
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
            target = TECH if p["applies"] == "tech" else RES
            c = server.validate_change(
                {"param": k, "scope": "item", "target": target, "op": p["op"], "value": 1.0, "years": None}, False
            )
            self.assertEqual(c["items"], [target])

    def test_refvalues_only_hold_schema_parameters(self):
        ref = json.loads((HERE / "refvalues.json").read_text(encoding="utf8"))
        for year, params in ref.items():
            self.assertLessEqual(
                set(params),
                set(schema.let_params()),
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
            "catalog.json / refvalues.json do not match the data: run build_catalog.py / build_refvalues.py",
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


if __name__ == "__main__":
    unittest.main()
