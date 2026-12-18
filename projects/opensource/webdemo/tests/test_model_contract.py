"""Does the web demo still match the AMPL model? Fails when a name the interface relies on no longer exists in the model
(renamed or removed), or when the lists built from the data are out of date: the interface then needs an update.
No model is solved. Run: python -m unittest discover -s projects/opensource/webdemo/tests -p "test_model_contract.py" """

import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "backend"))

import _isolate  # first: importing the server must not touch the user's real results folder

import fingerprint
import schema
import server

_isolate.check(server)

SIG = json.loads((HERE.parent / "EnergyScopeQC" / "data" / "ampl_signature.json").read_text(encoding="utf8"))
COLLECTOR = (ROOT / "projects" / "pathway" / "pylib" / "ampl_collector.py").read_text(encoding="utf8")

# Names written by scenario_text.py in my_changes.dat, and tables read by worker.py: (name, kind in the signature)
TEXT_NAMES = [
    ("gwp_limit", "parameters"),
    ("end_uses_demand_year", "parameters"),
    ("TotalGWP", "variables"),
    ("Annual_Res", "variables"),
    ("YEARS", "sets"),
    ("PERIODS", "sets"),
]
RESULT_TABLES = ["F_Mult", "C_inv_phase_tech", "Annual_Prod", "TotalCost", "TotalGwp", "Transition_cost", "GwpTransition", "Resources"]


def known(name, kind=None):
    return any(name in SIG[k] for k in ([kind] if kind else SIG))


class ModelContract(unittest.TestCase):
    def test_parameters_of_the_form_exist(self):
        miss = [k for k in schema.let_params() if not known(k, "parameters")]
        self.assertEqual(miss, [], f"schema.PARAMS: not parameters of the model any more: update schema.py ({miss})")

    def test_transition_settings_exist(self):
        miss = [k for k in schema.TRANSITION if not known(k, "parameters")]
        self.assertEqual(miss, [], f"schema.TRANSITION: not parameters of the model any more: update schema.py ({miss})")

    def test_names_written_in_my_changes_exist(self):
        src = (HERE / "backend" / "scenario_text.py").read_text(encoding="utf8")
        for name, kind in TEXT_NAMES:
            self.assertIn(name, src, f"{name} is no longer used by scenario_text.py: update this test")
            self.assertTrue(known(name, kind), f"scenario_text.py writes {name}, which is no longer a {kind[:-1]} of the model")

    def test_result_tables_read_by_the_worker_exist(self):
        src = (HERE / "backend" / "worker.py").read_text(encoding="utf8")
        for t in RESULT_TABLES:
            self.assertIn(t, src, f"{t} is no longer read by worker.py: update this test")
            lower = {n.lower() for k in SIG for n in SIG[k]}
            self.assertTrue(
                t.lower() in lower or re.search(r"['\"]%s['\"]" % t, COLLECTOR),
                f"worker.py reads the table {t}, which the model and the results collector no longer provide",
            )

    def test_tornado_presets_find_items(self):
        cat = json.loads((HERE / "data" / "catalog.json").read_text(encoding="utf8"))
        pool = {"tech": cat["technologies"], "res": cat["resources"]}
        for k, (label, param, kind, group, sub) in server.TORNADO.items():
            n = [x for x in pool[kind] if x["group"] == group and (sub is None or x.get("sub") == sub)]
            self.assertTrue(n, f"tornado preset {k}: no item in group {group!r} / {sub!r}: the catalogue changed, update TORNADO")

    def test_built_lists_match_the_data(self):
        self.assertEqual(
            fingerprint.stale_built(),
            [],
            "the data changed: run tools/build_all.py, then check schema.py (new technologies, parameters)",
        )


if __name__ == "__main__":
    unittest.main()
