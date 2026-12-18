"""Browser checks of the page: every button that adds something to the scenario, every tab, the limits on the fields, saving and opening a scenario,
the capacity chart families. They start a server on a temporary data folder and drive a headless Edge through its debugging protocol,
so they need Edge and the `websocket-client` package (skipped when one is missing). Run with the others:   python -m unittest discover -s tests -v
Run them after EVERY change to the page or to the schema: each of these checks caught a real breakage."""

import _isolate  # first: nothing is written to the user's results folder

import base64  # noqa: F401
import json
import os
import socket
import subprocess
import sys
import time
import unittest
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
EDGES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/microsoft-edge",
    "/usr/bin/google-chrome",
]
EDGE = next((e for e in EDGES if Path(e).exists()), None)
try:
    import websocket
except ImportError:
    websocket = None


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def kill_tree(p):
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
    else:
        p.kill()


@unittest.skipUnless(EDGE and websocket, "needs Edge/Chrome and the websocket-client package")
class PageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port, cls.dbg = free_port(), free_port()
        env = dict(os.environ, PORT=str(cls.port), ESQC_WEBDEMO_DATA=_isolate.TMP)
        cls.srv = subprocess.Popen([sys.executable, str(HERE / "server.py")], env=env, cwd=HERE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/catalog", timeout=2).read()
                break
            except Exception:
                time.sleep(0.5)
        prof = Path(_isolate.TMP) / "edge"
        cls.edge = subprocess.Popen(
            [EDGE, "--headless=new", f"--remote-debugging-port={cls.dbg}", f"--user-data-dir={prof}", "--window-size=1300,1500", "about:blank"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        tabs = None
        for _ in range(60):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{cls.dbg}/json"))
                break
            except Exception:
                time.sleep(0.5)
        cls.ws = websocket.create_connection([t for t in tabs if t["type"] == "page"][0]["webSocketDebuggerUrl"], timeout=60)
        cls.n, cls.errors = 0, []
        cls.cmd("Runtime.enable")
        cls.cmd("Page.enable")
        cls.cmd("Page.navigate", url=f"http://127.0.0.1:{cls.port}/#/run")
        time.sleep(4)
        cls.js("1")

    @classmethod
    def tearDownClass(cls):
        for p in (cls.edge, cls.srv):
            kill_tree(p)

    @classmethod
    def cmd(cls, method, **params):
        cls.n += 1
        cls.ws.send(json.dumps({"id": cls.n, "method": method, "params": params}))
        while True:
            r = json.loads(cls.ws.recv())
            if r.get("method") == "Runtime.exceptionThrown":
                cls.errors.append(r["params"]["exceptionDetails"].get("exception", {}).get("description", "exception")[:300])
            if r.get("id") == cls.n:
                return r.get("result", {})

    @classmethod
    def js(cls, expr):
        r = cls.cmd("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            raise AssertionError("page error: " + json.dumps(r["exceptionDetails"])[:300])
        return r.get("result", {}).get("value")

    def setUp(self):
        self.js("location.hash='#/run'; scenarioReset(); setMode('snapshot'); renderChanges(); if (PARAMS[block]) document.querySelector('#kindseg [data-v=tech]').click(); 1")

    def count(self):
        return int(self.js("document.querySelector('#chn').textContent"))

    def pick(self, tab, param, item, value, add="#b-add"):
        return self.js(
            "showTab('%s'); var q=document.querySelector('#b-search'); q.value=''; q.dispatchEvent(new Event('input'));"
            "q.value='%s'; q.dispatchEvent(new Event('input')); var s=document.querySelector('#b-item'); s.value='%s'; s.dispatchEvent(new Event('change'));"
            "document.querySelector('#b-param').value='%s'; onParam(); var v=document.querySelector('#b-val'); v.value='%s'; v.dispatchEvent(new Event('input')); document.querySelector('%s').click(); 1"
            % (tab, item.split("_")[0].lower(), item, param, value, add)
        )

    # ---- guard rails of the form ----
    def test_add_button_waits_for_an_item_and_a_real_change(self):
        self.js("showTab('costs'); var q=document.querySelector('#b-search'); q.value=''; q.dispatchEvent(new Event('input')); 1")
        self.assertEqual(self.js("document.querySelector('#b-item').selectedIndex"), -1)  # nothing is chosen for the user
        self.assertTrue(self.js("document.querySelector('#b-add').disabled"))
        self.js("var s=document.querySelector('#b-item'); s.value='WIND_ONSHORE'; s.dispatchEvent(new Event('change')); 1")
        self.assertTrue(self.js("document.querySelector('#b-add').disabled"))  # multiplier 1: nothing would change
        self.js("var v=document.querySelector('#b-val'); v.value='0.7'; v.dispatchEvent(new Event('input')); 1")
        self.assertFalse(self.js("document.querySelector('#b-add').disabled"))

    def test_the_form_and_the_server_agree_on_limits(self):
        """The page checks a limit while the form is filled, the server checks it again on every run: the same cases must give the same answer."""
        import test_webdemo

        for name, (before, new, refused) in test_webdemo.LIMIT_CASES.items():
            js_before = json.dumps([test_webdemo.limit_change(*x) for x in before])
            self.js("changes=%s; 1" % js_before)
            c = json.dumps(test_webdemo.limit_change(*new))
            n = self.js("check(%s).errs.length" % c)
            self.assertEqual(n > 0, refused, name)

    def test_amounts_can_be_typed_in_the_flows_tab(self):
        """Typed with real key presses (setting .value does not show a handler that cancels the keys)."""
        self.js("showTab('flows'); flowChoose(document.querySelector('#fl-item').options[0].value); 1")
        for _ in range(40):
            if self.js("document.querySelectorAll('#fl-body input[data-l]').length"):
                break
            time.sleep(0.25)
        self.js("var i=document.querySelector('#fl-body input[data-l]'); i.focus(); 1")
        for ch in "0.5":
            self.cmd("Input.dispatchKeyEvent", type="keyDown", text=ch, key=ch)
            self.cmd("Input.dispatchKeyEvent", type="keyUp", key=ch)
        self.assertEqual(self.js("document.querySelector('#fl-body input[data-l]').value"), "0.5")

    def test_related_categories_follow_each_other(self):
        order = self.js("[...document.querySelectorAll('#b-group option')].map(o=>o.value).join('|')")
        self.assertIn("Mobility, private passenger|Mobility, public passenger|Mobility, freight", order)

    def test_budget_cards_come_from_the_schema(self):
        self.assertEqual(self.js("document.querySelectorAll('#budgetseg .opt').length"), 3)
        self.assertIn("883,428", self.js("document.querySelector('#budgetseg .opt[data-v=\"67\"]').textContent"))

    def test_a_dialog_replaces_the_browser_confirmation(self):
        self.js("window.__r = null; askConfirm('Sure?', 'Do it', true).then(v => window.__r = v); 1")
        self.assertTrue(self.js("!!document.querySelector('dialog.esqc-dialog[open]')"))
        self.js("document.querySelector('dialog.esqc-dialog [data-ok]').click(); 1")
        self.assertTrue(self.js("window.__r"))
        self.assertFalse(self.js("!!document.querySelector('dialog.esqc-dialog')"))

    # ---- every way of adding something to the scenario ----
    def test_add_a_cost(self):
        self.pick("costs", "c_inv", "WIND_ONSHORE", 0.7)
        self.assertEqual(self.count(), 1)

    def test_a_kind_without_parameters_cannot_be_chosen(self):
        """Found by a random-clicking test: choosing a kind that a tab has no parameter for broke the form (tested by emptying one list)."""
        self.js("window.KEEP = PARAMS.limits.res; PARAMS.limits.res = []; showTab('limits'); 1")
        try:
            self.assertTrue(self.js("document.querySelector('#kindseg [data-v=res]').disabled"))
            self.js("document.querySelector('#kindseg [data-v=res]').click(); 1")  # a disabled button does nothing
            self.assertEqual(self.js("document.querySelector('#b-param').options.length > 0"), True)
            self.js("kind='res'; fillParam(); 1")  # and even forced, the form does not throw
        finally:
            self.js("PARAMS.limits.res = window.KEEP; kind='tech'; showTab('costs'); 1")
        self.assertFalse(self.js("document.querySelector('#kindseg [data-v=res]').disabled"))

    def test_settings_of_the_whole_model_sit_in_their_own_tab(self):
        """The discount rate is in Costs, the carbon capture limit in Emissions, the monthly profiles in Demand, the shares in Shares."""
        where = {"SDR": "costs", "ccs_limit": "carbon", "heating_month": "demand", "share_heat_dhn_max": "shares"}
        self.js("setMode('pathway'); 1")
        for name, tab in where.items():
            self.js(f"showTab('{tab}'); 1")
            self.assertEqual(self.js("getComputedStyle(document.querySelector('#pane-system')).display"), "block", name)
            self.assertIn(name, self.js("[...document.querySelectorAll('#sy-param option')].map(o=>o.value)"))
            for other in [t for t in ("costs", "carbon", "demand", "shares") if t != tab]:
                self.js(f"showTab('{other}'); 1")
                self.assertNotIn(name, self.js("[...document.querySelectorAll('#sy-param option')].map(o=>o.value)"), f"{name} in {other}")
        self.js("showTab('limits'); 1")
        self.assertEqual(self.js("getComputedStyle(document.querySelector('#pane-system')).display"), "none")
        self.js("setMode('snapshot'); showTab('costs'); 1")  # the discount rate only matters in a pathway: nothing to offer
        self.assertEqual(self.js("getComputedStyle(document.querySelector('#pane-system')).display"), "none")

    def test_unit_follows_the_technology(self):
        """A carbon-capture technology is not in GW, a vehicle is not either (the schema's unit is for energy technologies)."""
        def unit(item, param="f_max", op="set"):
            return self.js(
                "showTab('limits'); var q=document.querySelector('#b-search'); q.value='%s'; q.dispatchEvent(new Event('input'));"
                "var s=document.querySelector('#b-item'); s.value='%s'; s.dispatchEvent(new Event('change'));"
                "document.querySelector('#b-param').value='%s'; onParam(); setOp('%s'); document.querySelector('#b-unit').textContent" % (item.split("_")[0].lower(), item, param, op)
            )

        self.assertEqual(unit("CARBON_CAPTURE_AMINES"), "kt CO2/h")
        self.assertEqual(unit("DEEP_SALINE", "out_max"), "kt CO2")
        self.assertEqual(unit("CAR_EV"), "Mpkm/h")
        self.assertEqual(unit("WIND_ONSHORE"), "GW")
        self.assertEqual(self.js("unitFor('M$/GW/year','DAC_LT')"), "M$/(kt CO2/h)/year")

    def test_add_a_limit_and_a_technical_parameter(self):
        self.pick("limits", "f_max", "HYDRO_DAM", 30)
        self.pick("costs", "lifetime", "PV_ROOF", 0.8)
        self.pick("costs", "i_hurdle", "PV_ROOF", 0.06)
        self.assertEqual(self.count(), 3)

    def test_add_emission_cap(self):
        # the last parameter used was a "set to" one: this is what broke the cap button once (it looked up a parameter that does not exist here)
        self.js("showTab('limits'); document.querySelector('#b-param').value='f_max'; onParam(); 1")
        self.assertEqual(self.js("op"), "set")
        self.js("showTab('carbon'); document.querySelector('#cap-val').value='5000'; document.querySelector('#cap-add').click(); 1")
        self.assertEqual(self.count(), 1)

    def test_add_system_value_and_profile(self):
        self.js(
            "setMode('pathway'); showTab('costs'); document.querySelector('#sy-param').value='SDR'; sysParam();"
            "document.querySelector('#sy-val').value='0.06'; document.querySelector('#sy-add').click();"
            "showTab('demand'); document.querySelector('#sy-param').value='cooling_month'; sysParam();"
            "var a=[...document.querySelectorAll('#sy-months input')]; a[0].value='0.1'; a[0].dispatchEvent(new Event('input')); document.querySelector('#sy-norm').click();"
            "document.querySelector('#sy-add').click(); 1"
        )
        self.assertEqual(self.count(), 2)

    def test_every_tab_opens(self):
        for mode, tabs in (("snapshot", ["costs", "limits", "flows", "shares", "demand", "carbon"]), ("pathway", ["transition"])):
            self.js(f"setMode('{mode}'); 1")
            for t in tabs:
                self.js(f"showTab('{t}'); 1")
                shown = self.js("[...document.querySelectorAll('#tabpanel > div')].filter(function(d){return d.style.display!=='none'}).length")
                self.assertGreaterEqual(shown, 1, t)

    # ---- guard rails ----
    def test_max_production_and_max_share_exclude_each_other(self):
        self.pick("limits", "out_max", "HYDRO_DAM", 5000)
        self.pick("limits", "fmax_perc", "HYDRO_DAM", 0.5)
        self.assertEqual(self.count(), 1)

    def test_minimum_share_on_a_technology_that_cannot_produce_is_refused(self):
        self.js("setMode('snapshot'); document.querySelector('#year').value='2050'; 1")
        self.pick("limits", "fmin_perc", "WIND_ONSHORE", 0.1)
        self.assertEqual(self.count(), 0)
        self.pick("limits", "f_max", "WIND_ONSHORE", 50)
        self.pick("limits", "fmin_perc", "WIND_ONSHORE", 0.1)
        self.assertEqual(self.count(), 2)

    def test_references_follow_the_calculation_mode(self):
        # the pathway loads its own data file: its reference values are shown in a pathway, the snapshot ones in a snapshot
        got = self.js(
            "var t=function(m){return refTable(REF,m)['2030'].i_hurdle}; [Object.keys(REF.values_pathway).length>0, "
            "refTable(REF,'pathway')===REF.values_pathway, refTable(REF,'snapshot')===REF.values, "
            "refFor('i_hurdle','PV_ROOF',2030)].join()"
        )
        self.assertTrue(got.startswith("true,true,true"), got)
        self.js("setMode('snapshot'); 1")
        snap = self.js("refFor('i_hurdle','PV_ROOF',2030)")
        self.js("setMode('pathway'); 1")
        path = self.js("refFor('i_hurdle','PV_ROOF',2030)")
        self.assertEqual(path, self.js("REF.values_pathway['2030'].i_hurdle.PV_ROOF"))
        self.assertNotEqual(snap, path)

    def test_run_page_shows_the_model_version(self):
        # recorded version, changed files, and a run made before versions were kept
        html = self.js(
            "versionLine({version:{data:'abcdef1234567890',code:'1234567890abcdef',git:{commit:'b5fc8dd',dirty:true},changed:['shared/model/QC_es_main.mod']}})"
            "+'|||'+versionLine({version:{data:'abcdef1234567890',code:'1234567890abcdef',git:null,changed:[]}})+'|||'+versionLine({})"
        )
        edited, same, none = html.split("|||")
        self.assertIn("b5fc8dd", edited)
        self.assertIn("QC_es_main.mod", edited)
        self.assertIn("edited since this run", edited)
        self.assertIn("has not changed", same)
        self.assertIn("not recorded", none)

    # ---- the All parameters page ----
    def open_params(self):
        self.js("location.hash='#/params'; 1")
        for _ in range(40):
            if self.js("document.querySelector('#pp-count').textContent").startswith(("1", "2", "3", "4", "5", "6", "7", "8", "9")):
                return
            time.sleep(0.25)
        self.fail("the list of parameters did not load")

    def search(self, text, param="", kind="all"):
        self.js(
            "var q=document.querySelector('#pp-q'); q.value=%s; q.dispatchEvent(new Event('input'));"
            "var s=document.querySelector('#pp-param'); s.value=%s; s.dispatchEvent(new Event('change'));"
            "document.querySelector('#pp-kind [data-v=%s]').click(); 1" % (json.dumps(text), json.dumps(param), kind)
        )

    def test_parameters_page_lists_everything_and_only_draws_what_is_visible(self):
        self.open_params()
        self.search("")
        total = int(self.js(r"document.querySelector('#pp-count').textContent.split(' of ')[1].replace(/\D/g,'')"))
        self.assertGreater(total, 90000)
        self.assertLess(self.js("document.querySelectorAll('.pp-row').length"), 120)  # virtual list
        self.js("document.querySelector('#pp-list').scrollTop = 30*50000; 1")
        time.sleep(0.3)
        self.assertGreater(self.js("document.querySelectorAll('.pp-row').length"), 5)

    def test_parameters_page_finds_a_value_by_its_name(self):
        self.open_params()
        self.search("c_inv(2030,CAR_EV)")
        self.assertEqual(self.js("document.querySelectorAll('.pp-name')[0].textContent"), "c_inv(2030,CAR_EV)")
        self.assertEqual(self.js("document.querySelectorAll('.pp-row').length"), 1)

    def test_parameters_page_edit_goes_to_the_scenario(self):
        self.js("setMode('pathway'); 1")
        self.open_params()
        self.search("c_inv(2030,CAR_EV)")
        self.js("document.querySelector('.pp-row [data-act=edit]').click(); 1")
        self.js("var e=document.querySelector('#pp-edit'); e.value='123'; e.dispatchEvent(new Event('input')); document.querySelector('[data-act=add]').click(); 1")
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.js("changes[0].param + changes[0].target + changes[0].value + changes[0].years"), "c_invCAR_EV1232030")
        self.assertIn("in scenario", self.js("document.querySelector('.pp-row').textContent"))

    def test_parameters_page_read_only_values_have_no_edit_button(self):
        self.open_params()
        self.search("loss_coeff")
        self.assertEqual(self.js("document.querySelectorAll('.pp-row [data-act=edit]').length"), 0)
        self.assertIn("read-only", self.js("document.querySelector('.pp-row').textContent"))
        self.search("", kind="edit")
        self.assertNotIn("read-only", self.js("document.querySelector('#pp-space').textContent"))

    def test_parameters_page_greys_out_what_the_calculation_cannot_change(self):
        self.js("setMode('pathway'); 1")
        self.open_params()
        self.search("c_inv(2020,CAR_EV)")
        self.assertEqual(self.js("document.querySelectorAll('.pp-row [data-act=edit]').length"), 0)
        self.assertIn("historical year", self.js("document.querySelector('.pp-row').textContent"))
        self.js("setMode('snapshot'); location.hash='#/run'; 1")
        self.open_params()
        self.search("c_inv(2020,CAR_EV)")
        self.assertEqual(self.js("document.querySelectorAll('.pp-row [data-act=edit]').length"), 1)

    def test_parameters_page_hides_internal_values_until_asked(self):
        self.open_params()
        self.search("years_active")
        self.assertEqual(self.js("document.querySelectorAll('.pp-row').length"), 0)
        self.js("document.querySelector('#pp-internal').click(); 1")
        self.search("years_active")
        self.assertGreater(self.js("document.querySelectorAll('.pp-row').length"), 5)
        self.js("document.querySelector('#pp-internal').click(); 1")
        self.search("")
        total = int(self.js(r"document.querySelector('#pp-count').textContent.split(' of ')[0].replace(/\D/g,'')"))
        self.assertLess(total, 50000)

    def test_parameters_page_edits_one_month_of_a_price(self):
        self.js("setMode('pathway'); 1")
        self.open_params()
        self.search("c_op(2030,NG_EHP,3)")
        self.assertEqual(self.js("document.querySelectorAll('.pp-row').length"), 1)
        self.js("document.querySelector('.pp-row [data-act=edit]').click(); 1")
        self.js("var e=document.querySelector('#pp-edit'); e.value='0.05'; e.dispatchEvent(new Event('input')); document.querySelector('[data-act=add]').click(); 1")
        self.assertEqual(self.js("JSON.stringify(changes[0].months)+changes[0].param"), "[3]c_op")
        status = self.js("(async function(){var r=await fetch('/validate',{method:'POST',body:JSON.stringify(runBody())}); return r.status})()")
        self.assertEqual(status, 200)

    def test_the_discount_rate_is_one_row_and_one_value_for_all_years(self):
        self.js("setMode('pathway'); 1")
        self.open_params()
        self.search("SDR")
        self.assertEqual(self.js("document.querySelectorAll('.pp-row').length"), 1)
        self.assertIn("all years", self.js("document.querySelector('.pp-row').textContent"))
        self.js("document.querySelector('.pp-row [data-act=edit]').click(); 1")
        self.js("var e=document.querySelector('#pp-edit'); e.value='0.03'; e.dispatchEvent(new Event('input')); document.querySelector('[data-act=add]').click(); 1")
        self.assertEqual(self.js("changes[0].param + '|' + changes[0].years"), "SDR|null")

    def test_parameters_page_discount_rate_is_editable_in_a_pathway_only(self):
        self.js("setMode('pathway'); 1")
        self.open_params()
        self.search("SDR(all years)")
        self.assertEqual(self.js("document.querySelectorAll('.pp-row [data-act=edit]').length"), 1)
        self.js("setMode('snapshot'); location.hash='#/run'; 1")
        self.open_params()
        self.search("SDR(all years)")
        self.assertEqual(self.js("document.querySelectorAll('.pp-row [data-act=edit]').length"), 0)
        self.js("document.querySelector('.pp-row.ro').dispatchEvent(new MouseEvent('mouseover',{bubbles:true})); 1")
        self.assertIn("pathway", self.js("document.querySelector('#pp-why').textContent"))

    def test_costs_tab_changes_the_price_of_some_months(self):
        # choose the resource, then its price: the months appear
        self.js("showTab('costs'); document.querySelector('#kindseg [data-v=res]').click(); 1")
        self.pick("costs", "c_op", "NG_EHP", 1.5, add="#b-search")  # selects the item and the parameter, does not add
        self.assertEqual(self.js("document.querySelector('#monthsbox').style.display"), "")
        self.js("document.querySelectorAll('#b-months button').forEach(function(b,i){ if (i>1) b.click(); }); document.querySelector('#b-val').value='1.5'; document.querySelector('#b-add').click(); 1")  # keep Jan and Feb
        self.assertEqual(self.js("JSON.stringify(changes[0].months)"), "[1,2]")
        self.assertIn("Jan, Feb", self.js("changes[0].desc"))
        self.js("if (PARAMS[block]) document.querySelector('#kindseg [data-v=tech]').click(); 1")
        self.pick("costs", "c_inv", "WIND_ONSHORE", 0.7, add="#b-search")
        self.assertEqual(self.js("document.querySelector('#monthsbox').style.display"), "none")

    def test_reference_of_a_price_is_given_for_each_chosen_month(self):
        self.js("showTab('costs'); document.querySelector('#kindseg [data-v=res]').click(); 1")
        self.pick("costs", "c_op", "ELECTRICITY_EHV", 1.5, add="#b-search")
        allm = self.js("document.querySelector('#b-ref').textContent")
        self.assertIn("Reference value", allm)  # average of the year while the 12 months are chosen
        self.js("document.querySelectorAll('#b-months button').forEach(function(b,i){ if (i!=2) b.click(); }); 1")  # March only
        one = self.js("document.querySelector('#b-ref').textContent")
        self.assertIn("Mar", one)
        self.assertTrue(self.js("!!monthlyRef('c_op','ELECTRICITY_EHV',+refYears()[0])"), "monthly reference values are missing: run build_refvalues.py")
        self.assertRegex(one, r"Mar \d")

    # ---- reference layers (the partner's own values) ----
    def make_layer(self, name="Partner A"):
        self.js("(async function(){ await layerCreate(%s); return 1 })()" % json.dumps(name))

    def drop_layer(self):
        self.js("(async function(){ if (LAYER.name) { var n=LAYER.name; await fetch('/layers/delete',{method:'POST',body:JSON.stringify({name:n})}); await layersFetchList(); await layerSelect(null); } return 1 })()")

    def test_layer_edit_changes_the_reference_and_goes_into_the_run(self):
        try:
            self.make_layer()
            self.assertEqual(self.js("LAYER.name"), "Partner A")
            self.open_params()
            self.search("c_inv(2030,CAR_EV)")
            ref0 = self.js("refFor('c_inv','CAR_EV',2030)")
            self.js("document.querySelector('.pp-row [data-act=edit]').click(); 1")
            self.js("var e=document.querySelector('#pp-edit'); e.value='123'; e.dispatchEvent(new Event('input')); document.querySelector('[data-act=add]').click(); 1")
            time.sleep(0.6)
            self.assertEqual(self.js("LAYER.cells.size"), 1)
            self.assertEqual(self.count(), 0)  # it went to the layer, not to the scenario
            self.assertEqual(self.js("refFor('c_inv','CAR_EV',2030)"), 123)
            self.assertNotEqual(ref0, 123)
            self.assertIn("layer", self.js("document.querySelector('.pp-row').textContent"))
            body = self.js("JSON.stringify(runBody())")
            self.assertEqual(json.loads(body)["layer"], "Partner A")
            status = self.js("(async function(){var r=await fetch('/validate',{method:'POST',body:JSON.stringify(runBody())}); return r.status})()")
            self.assertEqual(status, 200)
            # it is on the disk of the server, so it survives a reload
            self.assertEqual(self.js("(async function(){var r=await (await fetch('/layers/Partner%20A')).json(); return r.cells.length})()"), 1)
            self.js("document.querySelector('.pp-row [data-act=unlayer]').click(); 1")
            time.sleep(0.6)
            self.assertEqual(self.js("LAYER.cells.size"), 0)
            self.assertEqual(self.js("refFor('c_inv','CAR_EV',2030)"), ref0)
        finally:
            self.drop_layer()

    def test_several_layer_values_can_be_reset_at_once(self):
        try:
            self.make_layer()
            self.open_params()
            self.search("c_inv(2030,CAR_EV)")
            for item in ("CAR_EV", "BUS_EV"):
                self.search("c_inv(2030,%s)" % item)
                self.js("document.querySelector('.pp-row [data-act=edit]').click(); 1")
                self.js("var e=document.querySelector('#pp-edit'); e.value='123'; e.dispatchEvent(new Event('input')); document.querySelector('[data-act=add]').click(); 1")
                time.sleep(0.6)
            self.assertEqual(self.js("LAYER.cells.size"), 2)
            self.js("document.querySelector('#pp-kind [data-v=layer]').click(); 1")
            self.search("")
            time.sleep(0.4)
            self.assertIn("2", self.js("document.querySelector('#pp-breset-btn').textContent"))
            self.js("document.querySelector('#pp-breset-btn').click(); 1")
            time.sleep(0.3)
            self.js("document.querySelector('.esqc-dialog [data-ok]').click(); 1")  # the confirmation
            time.sleep(0.8)
            self.assertEqual(self.js("LAYER.cells.size"), 0)
            self.assertEqual(self.js("document.querySelector('#pp-breset').style.display"), "none")
        finally:
            self.drop_layer()

    def test_with_a_layer_edits_can_still_go_to_the_scenario(self):
        try:
            self.make_layer()
            self.js("setMode('pathway'); 1")
            self.open_params()
            self.search("c_inv(2030,CAR_EV)")
            self.js("document.querySelector('#pp-target [data-v=scenario]').click(); 1")
            self.js("document.querySelector('.pp-row [data-act=edit]').click(); 1")
            self.js("var e=document.querySelector('#pp-edit'); e.value='222'; e.dispatchEvent(new Event('input')); document.querySelector('[data-act=add]').click(); 1")
            self.assertEqual(self.count(), 1)
            self.assertEqual(self.js("LAYER.cells.size"), 0)
        finally:
            self.drop_layer()

    def test_a_layer_can_hold_a_year_a_pathway_scenario_cannot_change(self):
        try:
            self.make_layer()
            self.js("setMode('pathway'); 1")
            self.open_params()
            self.search("c_inv(2020,CAR_EV)")
            self.assertEqual(self.js("document.querySelectorAll('.pp-row [data-act=edit]').length"), 1)
        finally:
            self.drop_layer()

    def test_the_page_says_if_the_reference_of_the_layer_is_computed(self):
        try:
            self.make_layer()
            self.js("(async function(){ await layerSet('c_inv',['YEAR_2030','CAR_EV'],123); return 1 })()")
            time.sleep(0.6)
            note = self.js("document.querySelector('#page-run .layer-note').textContent")
            self.assertIn("not computed yet", note)
            self.assertIn("without any change", note)
        finally:
            self.drop_layer()

    # ---- Flows tab ----
    def open_flow_tab(self, tech="DEC_HP_ELEC"):
        self.js("flowTech=''; showTab('flows'); var q=document.querySelector('#fl-q'); q.value=%s; q.dispatchEvent(new Event('input')); var s=document.querySelector('#fl-item'); s.value=%s; s.dispatchEvent(new Event('change')); 1" % (json.dumps(tech), json.dumps(tech)))
        for _ in range(30):
            if self.js("flowTech === " + json.dumps(tech) + " && document.querySelectorAll('#fl-body .fl-flow').length") > 0:
                return
            time.sleep(0.2)

    def type_flow(self, layer, value):
        self.js("var i=document.querySelector('#fl-body input[data-l=%s]'); i.value=%s; i.dispatchEvent(new Event('input')); 1" % (layer, json.dumps(str(value))))

    def test_flow_tab_shows_inputs_left_and_outputs_right(self):
        self.open_flow_tab()
        left = self.js("document.querySelector('.fl-col:first-child').innerHTML")
        right = self.js("document.querySelector('.fl-rect .fl-col:last-child').innerHTML")
        self.assertIn("ELECTRICITY_LV", left)
        self.assertIn("HEAT_LOW_T_DECEN", right)
        self.assertIn("%", self.js("document.querySelector('#fl-mid').textContent"))

    def test_flow_tab_adds_a_change_with_the_right_sign(self):
        self.js("setMode('snapshot'); 1")
        self.open_flow_tab()
        self.type_flow("ELECTRICITY_LV", 0.5)
        self.js("document.querySelector('#fl-add').click(); 1")
        self.assertEqual(self.js("changes.length"), 1)
        self.assertEqual(self.js("changes[0].flow + '|' + changes[0].value + '|' + changes[0].op"), "ELECTRICITY_LV|-0.5|set")
        status = self.js("(async function(){var r=await fetch('/validate',{method:'POST',body:JSON.stringify(runBody())}); return r.status})()")
        self.assertEqual(status, 200)

    def test_flow_tab_efficiency_warning_only_when_it_becomes_too_high(self):
        self.open_flow_tab("IND_BOILER_GAS")
        self.type_flow("NG_MP", 0.5)  # a boiler taking in less than it gives out
        self.assertIn("above 100", self.js("document.querySelector('#fl-warn').offsetParent ? document.querySelector('#fl-warn').textContent : ''"))
        self.open_flow_tab("DEC_HP_ELEC")
        self.assertEqual(self.js("document.querySelector('#fl-warn').offsetParent"), None)

    def test_flow_tab_vehicle_shows_energy_use_not_a_percentage(self):
        self.open_flow_tab("CAR_EV")
        mid = self.js("document.querySelector('#fl-mid').textContent")
        self.assertIn("kWh/pkm", mid)
        self.assertNotIn("%", mid)
        self.assertIn("0.1", mid)

    def test_flow_tab_can_be_browsed_by_category(self):
        self.js("showTab('flows'); var q=document.querySelector('#fl-q'); q.value=''; q.dispatchEvent(new Event('input')); 1")
        groups = self.js("document.querySelectorAll('#fl-group option').length")
        self.assertGreater(groups, 5)
        self.js("var g=document.querySelector('#fl-group'); g.value=[].find.call(g.options,function(o){return /Mobility/.test(o.value)}).value; g.dispatchEvent(new Event('change')); 1")
        self.assertGreater(self.js("document.querySelectorAll('#fl-item option').length"), 3)
        self.assertLess(self.js("document.querySelectorAll('#fl-item option').length"), 200)
        self.assertIn("in this selection", self.js("document.querySelector('#fl-count').textContent"))

    def test_guide_explains_layers_flows_and_shares(self):
        txt = self.js("(function(){var s=document.querySelector('#g-layers'); return s ? s.textContent : ''})()")
        self.assertIn("reference layers", txt.lower())
        self.assertIn("New layer", txt)
        page = self.js("document.querySelector('#page-about').textContent")
        for word in ("Flows: what a technology takes in", "Mobility and heat shares", "Schoolbuses follow the public share"):
            self.assertIn(word, page)
        self.assertIn('href="#/about/g-layers"', self.js("document.querySelector('.toc').innerHTML"))
        # the shares are described once, not as 43 list entries
        self.assertNotIn("share_mobility_public_min_sd", self.js("document.querySelector('#g-technical').textContent"))
        self.assertLess(self.js("document.querySelectorAll('#g-technical li').length"), 40)

    def test_guide_gives_the_name_of_each_parameter_in_the_model(self):
        """The Parameters page shows the model's names: the Guide must tell which setting is which."""
        names = self.js("[...document.querySelectorAll('#g-costs li code, #g-limits li code, #g-technical li code')].map(c=>c.textContent)")
        for n in ("c_inv", "c_op", "f_max", "lifetime", "SDR"):
            self.assertIn(n, names)
        self.assertEqual(self.js("document.querySelectorAll('#g-costs li, #g-limits li, #g-technical li').length"), len(names))

    def test_flow_tab_pathway_years(self):
        self.js("setMode('pathway'); 1")
        self.open_flow_tab()
        self.js("[].forEach.call(document.querySelectorAll('#fl-years button'),function(b){ if (b.dataset.y!=='2040') b.click() }); 1")
        self.type_flow("ELECTRICITY_LV", 0.3)
        self.js("document.querySelector('#fl-add').click(); 1")
        self.assertEqual(self.js("JSON.stringify(changes[0].years)"), "[2040]")

    def test_a_flow_of_every_year_can_be_changed_with_the_list(self):
        self.js("setMode('pathway'); 1")
        self.open_params()
        self.search("layers_in_out(*,DEC_HP_ELEC,ELECTRICITY_LV)")
        self.assertGreaterEqual(int(self.js(r"document.querySelector('#pp-bapply').textContent.match(/\d+/)[0]")), 5)
        self.js("document.querySelector('#pp-bval').value='1.2'; document.querySelector('#pp-bapply').click(); 1")
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.js("changes[0].flow + changes[0].op + changes[0].value"), "ELECTRICITY_LVmult1.2")

    # ---- shares and the schoolbus ----
    def add_share(self, param, value):
        self.js(
            "showTab('shares'); var s=document.querySelector('#sy-param'); s.value=%s; sysParam(); document.querySelector('#sy-val').value=%s; document.querySelector('#sy-add').click(); 1"
            % (json.dumps(param), json.dumps(str(value)))
        )

    def test_changing_the_public_share_keeps_the_schoolbus_transport(self):
        self.js("document.querySelector('#year').value='2030'; setMode('snapshot'); 1")
        self.add_share("share_mobility_public_min_sd", 0.2292)  # twice the reference 0.1146
        self.add_share("share_mobility_public_max_sd", 0.2292)
        got = json.loads(self.js("JSON.stringify(changes.map(function(c){return [c.param, c.value, !!c.auto]}))"))
        by = {g[0]: g for g in got}
        self.assertEqual(len(got), 4)
        self.assertAlmostEqual(by["share_public_schoolbus_min_sd"][1], 0.523 / 2, places=3)  # half the share of a public share twice as big
        self.assertAlmostEqual(by["share_public_schoolbus_max_sd"][1], 0.524 / 2, places=3)
        self.assertTrue(by["share_public_schoolbus_min_sd"][2])
        status = self.js("(async function(){var r=await fetch('/validate',{method:'POST',body:JSON.stringify(runBody())}); return r.status})()")
        self.assertEqual(status, 200)
        # removing the public change takes its companion with it
        self.js("removeChange(changes.findIndex(function(c){return c.param==='share_mobility_public_min_sd'})); renderChanges(); 1")
        self.assertEqual(self.count(), 1)

    def test_setting_one_limit_of_the_public_share_sets_the_other(self):
        self.js("document.querySelector('#year').value='2030'; setMode('snapshot'); 1")
        self.add_share("share_mobility_public_min_sd", 0.2)
        got = {c[0]: c[1] for c in json.loads(self.js("JSON.stringify(changes.map(function(c){return [c.param, c.value]}))"))}
        self.assertEqual(got["share_mobility_public_max_sd"], 0.2)
        status = self.js("(async function(){var r=await fetch('/validate',{method:'POST',body:JSON.stringify(runBody())}); return r.status})()")
        self.assertEqual(status, 200)  # the model's rule (same minimum and maximum) is met without the user doing anything
        self.add_share("share_mobility_public_max_sd", 0.3)  # changing it again moves the other limit with it
        got = {c[0]: c[1] for c in json.loads(self.js("JSON.stringify(changes.map(function(c){return [c.param, c.value]}))"))}
        self.assertEqual((got["share_mobility_public_min_sd"], got["share_mobility_public_max_sd"]), (0.3, 0.3))

    def test_a_schoolbus_share_chosen_by_the_user_is_left_alone(self):
        self.js("document.querySelector('#year').value='2030'; setMode('snapshot'); 1")
        self.add_share("share_public_schoolbus_min_sd", 0.4)
        self.add_share("share_mobility_public_min_sd", 0.2292)
        sb = json.loads(self.js("JSON.stringify(changes.filter(function(c){return c.param==='share_public_schoolbus_min_sd'}).map(function(c){return [c.value, !!c.auto]}))"))
        self.assertEqual(sb, [[0.4, False]])

    def test_the_layer_keeps_the_schoolbus_transport_too(self):
        try:
            self.make_layer()
            self.open_params()
            self.search("share_mobility_public_max_sd(2030)")
            self.js("document.querySelector('.pp-row [data-act=edit]').click(); 1")
            self.js("var e=document.querySelector('#pp-edit'); e.value='0.2292'; e.dispatchEvent(new Event('input')); document.querySelector('[data-act=add]').click(); 1")
            time.sleep(0.8)
            self.assertEqual(self.js("LAYER.cells.size"), 4)  # the maximum, the minimum that follows it, and the two schoolbus shares
            self.assertAlmostEqual(self.js("layerGet('share_public_schoolbus_max_sd',['YEAR_2030'])"), 0.524 / 2, places=3)
            self.assertAlmostEqual(self.js("layerGet('share_mobility_public_min_sd',['YEAR_2030'])"), 0.2292, places=4)
        finally:
            self.drop_layer()

    def test_a_scenario_file_remembers_its_layer(self):
        try:
            self.make_layer()
            self.pick("costs", "c_inv", "WIND_ONSHORE", 0.7)
            self.js("window.SAVED=JSON.stringify({app:SC_APP,version:1,...runBody()}); changes=[]; renderChanges(); 1")
            self.assertEqual(json.loads(self.js("window.SAVED"))["layer"], "Partner A")
            self.js("(async function(){ await layerSelect(null); return 1 })()")
            self.assertTrue(self.js("(async function(){return await applyScenario(JSON.parse(window.SAVED))})()"))
            self.assertEqual(self.js("LAYER.name"), "Partner A")  # opening it selects the layer again
            self.assertEqual(self.count(), 1)
        finally:
            self.drop_layer()

    def test_parameter_names_are_not_cut(self):
        self.open_params()
        self.search("layers_in_out(2030,BULK_CARRIER_BIOMEOH_ELD")
        self.assertTrue(self.js("(function(){var n=document.querySelector('.pp-name'); return n.scrollWidth<=n.clientWidth+1})()"))

    def test_fields_stop_at_their_range(self):
        self.js("showTab('limits'); document.querySelector('#b-param').value='fmax_perc'; onParam(); 1")
        self.js("var e=document.querySelector('#b-val'); e.value='2'; e.dispatchEvent(new Event('input')); 1")
        self.assertEqual(self.js("document.querySelector('#b-val').value"), "1")

    def test_no_limit_in_the_reference_leaves_the_field_empty(self):
        self.js(
            "showTab('limits'); var q=document.querySelector('#b-search'); q.value='hydro'; q.dispatchEvent(new Event('input'));"
            "var s=document.querySelector('#b-item'); s.value='HYDRO_DAM'; s.dispatchEvent(new Event('change'));"
            "document.querySelector('#b-param').value='out_max'; onParam(); 1"
        )
        self.assertEqual(self.js("document.querySelector('#b-val').value"), "")

    # ---- saving and opening a scenario, and the server accepting what the page sends ----
    def test_scenario_round_trip(self):
        self.js(
            "setMode('pathway'); showTab('demand'); document.querySelector('#sy-param').value='cooling_month'; sysParam();"
            "document.querySelector('#sy-add').click(); showTab('costs'); document.querySelector('#sy-param').value='SDR'; sysParam();"
            "document.querySelector('#sy-val').value='0.06'; document.querySelector('#sy-add').click();"
            "showTab('carbon'); document.querySelector('#cap-val').value='5000'; document.querySelector('#cap-add').click(); 1"
        )
        n = self.count()
        self.pick("costs", "c_inv", "WIND_ONSHORE", 0.7)
        n += 1
        self.js("window.SAVED=JSON.stringify({app:SC_APP,version:1,...runBody()}); changes=[]; caps=[]; renderChanges(); 1")
        self.assertEqual(self.count(), 0)
        self.assertTrue(self.js("(async function(){return await applyScenario(JSON.parse(window.SAVED))})()"))
        self.assertEqual(self.count(), n)
        status = self.js("(async function(){var r=await fetch('/validate',{method:'POST',body:JSON.stringify(runBody())}); return r.status})()")
        self.assertEqual(status, 200)

    # ---- results ----
    def test_capacity_families(self):
        got = self.js(
            "[capFamily('CAR_EV'), capFamily('SEMI_LH_CNG'), capFamily('PV_ROOF'), capFamily('DEC_HP_ELEC'), TINFRA.has('TRAFO_EH')].join()"
        )
        self.assertEqual(got, "pass,freight,elec,heat,true")

    def test_no_script_error_so_far(self):
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
