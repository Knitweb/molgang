"""River-flow room — JS sim parity with the Python reference.

`web/river-flow-sim.js` is a 1:1 port of the Python authority
(molgang-web repo: simulation/viscosity_lab/river_flow.py, guarded by its
own 18-check proof suite). Unlike the viscosity room's iterative
Gauss-Seidel solver, the kinematic-wave channel router is a deterministic,
non-iterative explicit scheme, so parity is proven by running BOTH
implementations through an IDENTICAL step sequence from identical initial
conditions and comparing the resulting state field-by-field to tight
relative tolerance, rather than hand-deriving closed forms for a
stateful, multi-step trajectory.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SIM = ROOT / "web" / "river-flow-sim.js"
NODE = shutil.which("node")
PY_ROOT = Path("/media/knight2/EDS2/projects/molgang-web/simulation/viscosity_lab")

pytestmark = pytest.mark.skipif(
    NODE is None or not PY_ROOT.exists(),
    reason="node or the Python river_flow authority is not available")

# Identical scenario for both sides: a 500 m reach, one creek, run for
# 300 s, then check the sediment/deposit response of a channel widening.
SCENARIO = dict(length_m=500.0, width_m=10.0, slope=0.0025, n_cells=25,
                creek_q=5.0, creek_phi=0.08, widen_from=12, widen_to=35.0,
                run_s=300.0, dt=1.0)

PY_RUNNER = f"""
import sys
sys.path.insert(0, {str(PY_ROOT)!r})
import json
from river_flow import RiverChannel, RawMaterialSupply

sc = {SCENARIO!r}
r = RiverChannel([(0.0, 0.0), (sc['length_m'], 0.0)], width_m=sc['width_m'],
                 slope=sc['slope'], n_cells=sc['n_cells'])
r.width[sc['widen_from']:] = sc['widen_to']
r.add_creek(sc['creek_q'], sc['creek_phi'], at_fraction=0.0)
steps = int(sc['run_s'] / sc['dt'])
for _ in range(steps):
    r.step(sc['dt'])
snap = r.snapshot()
supply = RawMaterialSupply(r, at_fraction=0.7, eur_per_kg=8.0)
result = {{
    'snapshot': snap,
    'h': r.h.tolist(),
    'phi': r.phi.tolist(),
    'deposit': r.deposit_kg_per_m.tolist(),
    'supply_available_kg': supply.available_kg(),
    'collect': supply.collect(),
}}
print(json.dumps(result))
"""

JS_RUNNER = """
import {{ RiverChannel, RawMaterialSupply }} from '{sim_url}';

const sc = {scenario_json};
const r = new RiverChannel([[0.0, 0.0], [sc.length_m, 0.0]],
  {{ widthM: sc.width_m, slope: sc.slope, nCells: sc.n_cells }});
for (let i = sc.widen_from; i < r.n; i++) r.width[i] = sc.widen_to;
r.addCreek(sc.creek_q, sc.creek_phi, 0.0);
const steps = Math.round(sc.run_s / sc.dt);
for (let i = 0; i < steps; i++) r.step(sc.dt);
const snap = r.snapshot();
const supply = new RawMaterialSupply(r, {{ atFraction: 0.7, eurPerKg: 8.0 }});
const result = {{
  snapshot: snap,
  h: Array.from(r.h),
  phi: Array.from(r.phi),
  deposit: Array.from(r.depositKgPerM),
  supply_available_kg: supply.availableKg(),
  collect: supply.collect(),
}};
console.log(JSON.stringify(result));
"""


def _run_python():
    proc = subprocess.run([sys.executable, "-c", PY_RUNNER],
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, f"python authority failed: {proc.stderr}"
    return json.loads(proc.stdout)


@pytest.fixture(scope="module")
def parity(tmp_path_factory):
    py_result = _run_python()
    tmp = tmp_path_factory.mktemp("river")
    runner = tmp / "runner.mjs"
    runner.write_text(JS_RUNNER.format(
        sim_url=SIM.resolve().as_uri(),
        scenario_json=json.dumps(SCENARIO)), encoding="utf-8")
    proc = subprocess.run([NODE, str(runner)], capture_output=True,
                          text=True, timeout=60)
    assert proc.returncode == 0, f"node failed: {proc.stderr}"
    js_result = json.loads(proc.stdout)
    return py_result, js_result


def _approx_list(a, b, rel=1e-9, abs_=1e-9):
    assert len(a) == len(b)
    for i, (x, y) in enumerate(zip(a, b)):
        assert x == pytest.approx(y, rel=rel, abs=abs_), \
            f"index {i}: python={x} js={y}"


def test_snapshot_fields_match(parity):
    py, js = parity
    ps, js_s = py["snapshot"], js["snapshot"]
    for key in ("length_m", "n_cells", "mean_depth_m", "mean_velocity_ms",
               "max_velocity_ms", "mean_phi_pct", "max_phi_pct",
               "mean_eta_app_pa_s", "total_flow_m3s", "total_deposit_kg"):
        assert ps[key] == pytest.approx(js_s[key], rel=1e-6, abs=1e-9), (
            f"{key}: python={ps[key]} js={js_s[key]}")


def test_full_depth_field_matches(parity):
    py, js = parity
    _approx_list(py["h"], js["h"], rel=1e-6)


def test_full_sediment_field_matches(parity):
    py, js = parity
    _approx_list(py["phi"], js["phi"], rel=1e-6, abs_=1e-8)


def test_full_deposit_field_matches(parity):
    py, js = parity
    _approx_list(py["deposit"], js["deposit"], rel=1e-6, abs_=1e-6)


def test_raw_material_supply_matches(parity):
    py, js = parity
    assert py["supply_available_kg"] == pytest.approx(
        js["supply_available_kg"], rel=1e-6)
    assert py["collect"]["kg"] == pytest.approx(js["collect"]["kg"], rel=1e-6)
    assert py["collect"]["payout"] == js["collect"]["payout"]
