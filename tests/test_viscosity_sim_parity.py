"""Viscosity room — JS sim parity with the Python reference.

`web/viscosity-sim.js` is a 1:1 port of the Python authority
(molgang-web repo: simulation/viscosity_lab/viscosity_core.py, guarded by
its own 47-check proof suite). This test runs the JS model under node and
asserts (a) the closed-form rheology/power numbers match the reference
formulas to double precision, and (b) the behavioural invariants match the
Python suite: stirring raises mixedness and draws power, >phi_max paste
locks the motor at the torque limit, pulls stall current and trips the
breaker after 5 s, and slag mass is conserved by the solver.
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SIM = ROOT / "web" / "viscosity-sim.js"
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="node not available")

# Reference constants (must mirror viscosity-sim.js and the Python module).
RHO_W, RHO_S, ETA_W = 1000.0, 3400.0, 1.0e-3
PHI_MAX, INTR, PHI_Y, TAU0 = 0.58, 2.5, 0.20, 3.0
KS, D_IMP, KP, NP_T = 11.0, 0.12, 70.0, 1.5

RUNNER = """
import {{ SlurryRheology, Stirrer, MixingTank }} from '{sim_url}';

const rh = new SlurryRheology();
const out = {{}};
out.rheology = {{
  phi_50: rh.phiFromW(0.5),
  rho_60: rh.rhoMix(0.6),
  eta_inf_30: rh.etaInfinite(0.30),
  tau_y_45: rh.tauYield(0.45),
  vs_1pct: rh.settlingVelocity(0.01),
  eta_app: rh.apparentViscosity(0.30, 55.0),
}};

const st = new Stirrer();
st.pluggedIn = true; st.on = true; st.rpmSet = 300;
st.update(1000.0, rh, 0.0, 1 / 30);
out.stirrer = {{ p300: st.pShaft, re300: st.re }};
st.rpmSet = 600; st.update(1000.0, rh, 0.0, 1 / 30);
out.stirrer.p600 = st.pShaft;

const st2 = new Stirrer();
st2.pluggedIn = true; st2.on = true; st2.rpmSet = 400;
const w85 = 0.85, phi85 = rh.phiFromW(w85), rho85 = rh.rhoMix(w85);
st2.update(rho85, rh, phi85, 1 / 30);
out.paste = {{ overload: st2.overload, torque: st2.torque,
              p_el: st2.pElectric, rpm: st2.rpmActual }};
for (let i = 0; i < 200; i++) st2.update(rho85, rh, phi85, 1 / 30);
out.paste.tripped = st2.tripped;

// ---- silicon-wash level (ultrasound 28/40 kHz) ----
import {{ SiliconWashLevel, UltrasoundBath, ETA_CAV_LO, ETA_CAV_HI,
         LIGHT_FRACTION_OF_SLAG }} from '{sim_url}';
out.cav = {{
  mid: UltrasoundBath.cavitationEfficiency(
    Math.sqrt(ETA_CAV_LO * ETA_CAV_HI), 0.0),
  lo: UltrasoundBath.cavitationEfficiency(ETA_CAV_LO, 0.0),
  hi: UltrasoundBath.cavitationEfficiency(ETA_CAV_HI, 0.0),
  phiKill: UltrasoundBath.cavitationEfficiency(0.001, 0.30),
  phiHalf: UltrasoundBath.cavitationEfficiency(0.001, 0.15),
}};

function playLevel(on28, on40, seconds) {{
  const tk = new MixingTank({{ n: 32, waterL: 14, wPct: 20 }});
  tk.placed = true; tk.stirrer.pluggedIn = true;
  const lv = new SiliconWashLevel(tk);
  lv.start();
  lv.bath.on28 = on28; lv.bath.on40 = on40;
  tk.stirrer.on = true; tk.stirrer.rpmSet = 60;
  const dt = 0.1, steps = Math.round(seconds / dt);
  for (let i = 0; i < steps; i++) {{
    if (i % 10 === 0 && tk.volumeL < tk.capacityL * 0.97) tk.addWater(0.5);
    tk.step(dt); lv.step(dt);
  }}
  return lv;
}}
const lvThick = (() => {{
  const tk = new MixingTank({{ n: 32, waterL: 14, wPct: 20 }});
  tk.placed = true; tk.stirrer.pluggedIn = true;
  const lv = new SiliconWashLevel(tk);
  lv.start();
  lv.bath.on28 = lv.bath.on40 = true;
  for (let i = 0; i < 600; i++) {{ tk.step(0.1); lv.step(0.1); }}
  return lv;
}})();
const lvFull = playLevel(true, true, 360);
const lv28 = playLevel(true, false, 180);
const lv40 = playLevel(false, true, 180);
const lvDual180 = playLevel(true, true, 180);
const freed = (lv) => lv.lightTotal - (lv.boundCoarse + lv.boundFine);
out.level = {{
  light_frac: LIGHT_FRACTION_OF_SLAG,
  thick_captured: lvThick.capturedPct(),
  full_captured: lvFull.capturedPct(),
  full_stars: lvFull.stars(),
  full_energy_kwh: lvFull.energyKwh(),
  mass_balance: lvFull.boundCoarse + lvFull.boundFine + lvFull.free
    + lvFull.froth + lvFull.captured,
  light_total: lvFull.lightTotal,
  freed_dual: freed(lvDual180), freed_28: freed(lv28), freed_40: freed(lv40),
  fine_locked_28: lv28.boundFine > lv28.boundCoarse,
  coarse_locked_40: lv40.boundCoarse > lv40.boundFine,
}};

const tank = new MixingTank({{ n: 64, waterL: 12, wPct: 10 }});
tank.settleBottom();
const mass0 = tank.grid.totalPhi();
const mix0 = tank.grid.mixedness();
tank.stirrer.pluggedIn = true; tank.stirrer.on = true;
tank.stirrer.rpmSet = 400;
for (let i = 0; i < 240; i++) tank.step(1 / 30);
const s = tank.snapshot();
out.mixing = {{ mix0, mix1: s.mixedness_pct, p_el: s.p_electric_w,
               kwh: s.energy_kwh, mass0, mass1: tank.grid.totalPhi(),
               regime: s.regime }};
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def js(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("visc")
    runner = tmp / "runner.mjs"
    runner.write_text(RUNNER.format(sim_url=SIM.resolve().as_uri()),
                      encoding="utf-8")
    proc = subprocess.run([NODE, str(runner)], capture_output=True,
                          text=True, timeout=120)
    assert proc.returncode == 0, f"node failed: {proc.stderr}"
    return json.loads(proc.stdout)


def _phi(w):
    return (w / RHO_S) / (w / RHO_S + (1 - w) / RHO_W)


def test_rheology_matches_reference_formulas(js):
    r = js["rheology"]
    assert r["phi_50"] == pytest.approx(_phi(0.5), rel=1e-12)
    assert r["rho_60"] == pytest.approx(
        1 / (0.6 / RHO_S + 0.4 / RHO_W), rel=1e-12)
    assert r["eta_inf_30"] == pytest.approx(
        ETA_W * (1 - 0.30 / PHI_MAX) ** (-INTR * PHI_MAX), rel=1e-12)
    assert r["tau_y_45"] == pytest.approx(
        TAU0 * ((0.45 - PHI_Y) / (PHI_MAX - 0.45)) ** 2, rel=1e-12)
    v0 = (RHO_S - RHO_W) * 9.81 * (5e-6) ** 2 / (18 * ETA_W)
    assert r["vs_1pct"] == pytest.approx(v0 * 0.99 ** 4.65, rel=1e-12)
    eta_expected = (ETA_W * (1 - 0.30 / PHI_MAX) ** (-INTR * PHI_MAX)
                    + TAU0 * ((0.30 - PHI_Y) / (PHI_MAX - 0.30)) ** 2 / 55.0)
    assert r["eta_app"] == pytest.approx(eta_expected, rel=1e-12)


def test_stirrer_power_correlation(js):
    s = js["stirrer"]
    # Recompute P_shaft(300 rpm, water) from the reference correlation.
    n = 300 / 60.0
    eta = ETA_W  # phi=0: no KD/yield contribution
    re = RHO_W * n * D_IMP ** 2 / eta
    np_ = KP / re + NP_T * re / (re + 300.0)
    p_expected = np_ * RHO_W * n ** 3 * D_IMP ** 5
    assert s["re300"] == pytest.approx(re, rel=1e-12)
    assert s["p300"] == pytest.approx(p_expected, rel=1e-12)
    # Turbulent scaling ~N^3 (same invariant as the Python suite).
    assert 6.0 < s["p600"] / s["p300"] < 10.0


def test_paste_locks_stalls_and_trips(js):
    p = js["paste"]
    assert _phi(0.85) > PHI_MAX  # sanity: this really is paste
    assert p["overload"] is True
    assert p["rpm"] < 0.9 * 400
    assert p["torque"] == pytest.approx(1.5, abs=0.05)
    assert p["p_el"] >= 300.0 - 1e-6  # stall current
    assert p["tripped"] is True


def test_cavitation_efficiency_golden_values(js):
    """Same closed forms as ultrasound.py's proof suite (parity)."""
    c = js["cav"]
    assert c["mid"] == pytest.approx(0.5, abs=1e-9)
    assert c["lo"] == 1.0
    assert c["hi"] == 0.0
    assert c["phiKill"] == 0.0
    assert c["phiHalf"] == pytest.approx(0.5, abs=1e-9)


def test_silicon_wash_level_behaviour(js):
    lv = js["level"]
    assert lv["light_frac"] == pytest.approx(0.15)
    assert lv["thick_captured"] < 1.0          # viscosity gate holds
    assert lv["full_captured"] >= 60.0         # correct play wins
    assert lv["full_stars"] >= 2
    assert lv["mass_balance"] == pytest.approx(lv["light_total"], rel=1e-6)
    assert lv["freed_dual"] > 1.25 * max(lv["freed_28"], lv["freed_40"])
    assert lv["fine_locked_28"] is True
    assert lv["coarse_locked_40"] is True


def test_mixing_raises_mixedness_and_conserves_mass(js):
    m = js["mixing"]
    assert m["mix1"] > m["mix0"] + 10.0
    assert m["p_el"] > 10.0
    assert m["kwh"] > 0.0
    assert m["mass1"] == pytest.approx(m["mass0"], rel=0.01)
    assert m["regime"] in {"laminair", "overgang", "turbulent"}
