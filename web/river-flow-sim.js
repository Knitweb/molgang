/* MOLGANG river-flow sim — 1:1 JS port of the Python reference
 * (molgang-web/simulation/viscosity_lab/river_flow.py).
 *
 * Kreken (creeks) flowing from the mountains into the river at each
 * steelworks site, with flow dynamics and viscosity visible in the river
 * itself, carrying raw material (ore-bearing sediment) downstream for
 * mining. Reuses the SlurryRheology math 1:1 from viscosity-sim.js (same
 * Krieger-Dougherty + Richardson-Zaki formulas as the Python authority)
 * rather than a second physics stack.
 *
 * A river reach is overwhelmingly one-directional flow over kilometres —
 * not a stirred tank — so this is a 1D depth-averaged kinematic-wave
 * channel router (Manning closure, explicit CFL-substepped), not the 2D
 * Stam solver viscosity-sim.js uses for the mixing tank. Deliberate,
 * documented choice, matching the Python reference's own reasoning.
 *
 * Parity contract: tests/test_river_flow_sim_parity.py runs this file
 * under node and compares against golden values from the Python proof
 * suite (test_river_flow.py). Change formulas ONLY together with the
 * Python reference.
 */

import { SlurryRheology, GAMMA_MIN } from './viscosity-sim.js';

export const RHO_ORE = 4500.0;
export const RHO_GOLD = 19300.0;
export const MANNING_N = 0.035;
export const MIN_DEPTH = 0.02;
export const KINEMATIC_CELERITY_FACTOR = 5.0 / 3.0;
export const SHEAR_DEPTH_FACTOR = 1.0;
export const VISCOUS_DRAG_EXPONENT = 0.15;
export const SETTLING_KM = 0.35;

function manningVelocity(h, slope, nEff) {
  const hh = Math.max(h, MIN_DEPTH);
  return (1 / Math.max(nEff, 1e-6)) * hh ** (2 / 3) * Math.sqrt(Math.max(slope, 1e-6));
}

export class RiverChannel {
  constructor(ptsM, { widthM = 11.0, slope = 0.0015, nCells = null, rheo = null } = {}) {
    if (ptsM.length < 2) throw new Error('river needs at least 2 points');
    const seg = [];
    for (let i = 1; i < ptsM.length; i++) {
      seg.push(Math.hypot(ptsM[i][0] - ptsM[i - 1][0], ptsM[i][1] - ptsM[i - 1][1]));
    }
    const s = [0];
    for (const d of seg) s.push(s[s.length - 1] + d);
    this.lengthM = s[s.length - 1];
    if (this.lengthM <= 0) throw new Error('river has zero length');
    const n = nCells || Math.max(8, Math.min(400, Math.round(this.lengthM / 20.0)));
    this.n = n;
    this.ds = this.lengthM / n;
    const cellS = Array.from({ length: n }, (_, i) => (i + 0.5) * this.ds);
    const interp = (arrX, arrS, target) => {
      let j = 0;
      while (j < arrS.length - 2 && arrS[j + 1] < target) j++;
      const t = (target - arrS[j]) / Math.max(arrS[j + 1] - arrS[j], 1e-12);
      return arrX[j] + t * (arrX[j + 1] - arrX[j]);
    };
    const xs = ptsM.map((p) => p[0]), ys = ptsM.map((p) => p[1]);
    this.x = cellS.map((cs) => interp(xs, s, cs));
    this.y = cellS.map((cs) => interp(ys, s, cs));
    this.width = new Float64Array(n).fill(widthM);
    this.slope = slope;
    this.rheo = rheo || new SlurryRheology({ rhoSolid: RHO_ORE });
    this.h = new Float64Array(n).fill(MIN_DEPTH * 3);
    this.phi = new Float64Array(n);
    this.depositKgPerM = new Float64Array(n);
    this._creeks = [];
    this.timeS = 0;
  }

  addCreek(qM3s, phiSediment, atFraction = 0.0) {
    const idx = Math.floor(Math.min(Math.max(atFraction, 0), 0.999) * this.n);
    this._creeks.push({ idx, q: qM3s, phi: phiSediment });
    return this._creeks.length - 1;
  }

  setCreekFlow(creekId, qM3s, phiSediment = null) {
    const c = this._creeks[creekId];
    c.q = qM3s;
    if (phiSediment !== null) c.phi = phiSediment;
  }

  _shear(i) {
    const h = Math.max(this.h[i], MIN_DEPTH);
    const u = manningVelocity(h, this.slope, MANNING_N);
    return u / (SHEAR_DEPTH_FACTOR * h);
  }

  _velocities() {
    const n = this.n;
    const etaApp = new Float64Array(n);
    const u = new Float64Array(n);
    for (let i = 0; i < n; i++) {
      etaApp[i] = this.rheo.apparentViscosity(this.phi[i], Math.max(this._shear(i), GAMMA_MIN));
      const nEff = MANNING_N * (etaApp[i] / this.rheo.etaLiquid) ** VISCOUS_DRAG_EXPONENT;
      u[i] = manningVelocity(this.h[i], this.slope, nEff);
    }
    return [u, etaApp];
  }

  _cflDt(u, dtWanted) {
    let maxCel = 1e-6;
    for (let i = 0; i < u.length; i++) {
      maxCel = Math.max(maxCel, KINEMATIC_CELERITY_FACTOR * Math.abs(u[i]));
    }
    return Math.min(dtWanted, 0.9 * this.ds / maxCel);
  }

  step(dt) {
    let remaining = dt;
    const n = this.n;
    let lastU = null, lastEta = null;
    while (remaining > 1e-9) {
      const [u, etaApp] = this._velocities();
      const subDt = this._cflDt(u, remaining);

      const Q = new Float64Array(n), phiQ = new Float64Array(n);
      for (let i = 0; i < n; i++) {
        Q[i] = this.width[i] * this.h[i] * u[i];
        phiQ[i] = Q[i] * this.phi[i];
      }
      for (const c of this._creeks) {
        Q[c.idx] += c.q;
        phiQ[c.idx] += c.q * c.phi;
      }

      const Qup = new Float64Array(n), phiQup = new Float64Array(n);
      Qup[0] = Q[0]; phiQup[0] = phiQ[0];
      for (let i = 1; i < n; i++) { Qup[i] = Q[i - 1]; phiQup[i] = phiQ[i - 1]; }

      const volOld = new Float64Array(n), sedVolOld = new Float64Array(n);
      for (let i = 0; i < n; i++) {
        volOld[i] = Math.max(this.width[i] * this.h[i] * this.ds, 1e-9);
        sedVolOld[i] = this.phi[i] * volOld[i];
      }

      for (let i = 0; i < n; i++) {
        const dh = (Qup[i] - Q[i]) / (this.width[i] * this.ds) * subDt;
        this.h[i] = Math.max(this.h[i] + dh, MIN_DEPTH);
      }

      for (let i = 0; i < n; i++) {
        const volNew = Math.max(this.width[i] * this.h[i] * this.ds, 1e-9);
        const sedVolNew = sedVolOld[i] + (phiQup[i] - phiQ[i]) * subDt;
        this.phi[i] = Math.max(0, sedVolNew / volNew);
      }

      for (let i = 0; i < n; i++) {
        const vSettle = this.rheo.settlingVelocity(this.phi[i]);
        const slow = Math.exp(-u[i] / SETTLING_KM);
        const dropFrac = Math.min(Math.max(
          vSettle / Math.max(MIN_DEPTH, 1e-3) * slow * subDt, 0), 0.9);
        const dropped = this.phi[i] * dropFrac;
        this.phi[i] -= dropped;
        this.depositKgPerM[i] += dropped * this.rheo.rhoSolid * this.width[i] * this.h[i];
      }

      remaining -= subDt;
      this.timeS += subDt;
      lastU = u; lastEta = etaApp;
    }
    this._lastU = lastU;
    this._lastEta = lastEta;
  }

  snapshot() {
    const [u, etaApp] = this._velocities();
    const mean = (arr) => arr.reduce((a, b) => a + b, 0) / arr.length;
    const flow = Array.from({ length: this.n },
      (_, i) => this.width[i] * this.h[i] * u[i]);
    return {
      time_s: this.timeS,
      length_m: this.lengthM,
      n_cells: this.n,
      mean_depth_m: mean(this.h),
      mean_velocity_ms: mean(u),
      max_velocity_ms: Math.max(...u),
      mean_phi_pct: mean(this.phi) * 100,
      max_phi_pct: Math.max(...this.phi) * 100,
      mean_eta_app_pa_s: mean(etaApp),
      total_flow_m3s: mean(flow),
      total_deposit_kg: Array.from(this.depositKgPerM)
        .reduce((a, b) => a + b, 0) * this.ds,
    };
  }

  depositAt(atFraction) {
    const idx = Math.floor(Math.min(Math.max(atFraction, 0), 0.999) * this.n);
    return this.depositKgPerM[idx] * this.ds;
  }
}

export class RawMaterialSupply {
  constructor(channel, { atFraction = 0.5, eurPerKg = 8.0 } = {}) {
    this.channel = channel;
    this.atFraction = atFraction;
    this.eurPerKg = eurPerKg;
    this.collectedKg = 0;
  }

  availableKg() {
    return Math.max(0, this.channel.depositAt(this.atFraction) - this.collectedKg);
  }

  collect(maxKg = null) {
    const avail = this.availableKg();
    const take = maxKg === null ? avail : Math.min(avail, maxKg);
    this.collectedKg += take;
    return { kg: take, payout: Math.round(take * this.eurPerKg) };
  }
}
