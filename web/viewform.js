// SPDX-License-Identifier: GPL-3.0-or-later
// Native browser + CommonJS reference implementation of ViewForm's angle kernel.
(function (root) {
  'use strict';
  const bands = Object.freeze(['R45', 'L45', 'R70', 'L70', 'Up', 'Down']);
  const regions = Object.freeze(['Eyes', 'Mouth', 'Jaw', 'Nose', 'Aim']);
  const defaults = Object.freeze({
    onset: 6,
    quarter: 45,
    side: 70,
    release: 90,
    pitch_onset: 4,
    up: 33,
    down: 24,
    pole: 82,
  });
  function finite(x) {
    if (!Number.isFinite(x)) throw new RangeError('Expected finite angles and gains');
    return x;
  }
  const clamp = (x) => Math.min(1, Math.max(0, finite(x)));
  function ease(a, b, x) {
    const t = clamp((x - a) / (b - a));
    return t * t * (3 - 2 * t);
  }
  function angles(vector) {
    if (!vector || vector.length !== 3) throw new TypeError('Use [x, y, z] in the head frame');
    const [x, y, z] = Array.from(vector, finite);
    if (Math.hypot(x, y, z) < 1e-8) return [0, 0];
    const r = Math.hypot(x, y);
    return [r ? (Math.atan2(x, -y) * 180) / Math.PI : 0, (Math.atan2(z, r) * 180) / Math.PI];
  }
  function profile(input = {}) {
    for (const key of Object.keys(input)) {
      if (!Object.prototype.hasOwnProperty.call(defaults, key))
        throw new TypeError('Unknown knot ' + key);
      finite(input[key]);
    }
    const p = { ...defaults, ...input };
    if (
      !(
        0 <= p.onset &&
        p.onset < p.quarter &&
        p.quarter < p.side &&
        p.side < p.release &&
        p.release <= 165 &&
        0 <= p.pitch_onset &&
        p.pitch_onset < Math.min(p.up, p.down) &&
        Math.max(p.up, p.down) < p.pole &&
        p.pole <= 90
      )
    )
      throw new RangeError('Unordered ViewForm knots');
    return p;
  }
  function weights(yaw, pitch, knots = {}, gains = {}) {
    const p = profile(knots);
    if (Math.abs(finite(pitch)) > 90) throw new RangeError('Pitch must be in [-90, 90]');
    yaw = ((((finite(yaw) + 180) % 360) + 360) % 360) - 180;
    const a = Math.abs(yaw),
      b = Math.abs(pitch);
    const h = 1 - ease(Math.max(p.up, p.down), p.pole, b);
    const v = 1 - ease(p.quarter, p.release, a);
    const side = yaw >= 0 ? 'R' : 'L';
    const turn = ease(p.quarter, p.side, a);
    const peak = pitch >= 0 ? p.up : p.down;
    const strength = clamp(gains.Strength ?? 1);
    const x = strength * clamp(gains.Horizontal ?? 1);
    const y = strength * clamp(gains.Vertical ?? 1);
    const result = { R45: 0, L45: 0, R70: 0, L70: 0, Up: 0, Down: 0 };
    result[side + '45'] = x * h * ease(p.onset, p.quarter, a) * (1 - turn);
    result[side + '70'] = x * h * turn * (1 - ease(p.side, p.release, a));
    result[pitch >= 0 ? 'Up' : 'Down'] =
      y * v * ease(p.pitch_onset, peak, b) * (1 - ease(peak, p.pole, b));
    return result;
  }
  function value(key, bandValues, gains = {}, expressions = {}) {
    if (!key.startsWith('VF.')) return null;
    const [stem, expr, ...extra] = key.slice(3).split('@');
    const [band, region, ...bad] = stem.split('.');
    if (
      extra.length ||
      bad.length ||
      !bands.includes(band) ||
      (region !== undefined && !regions.includes(region)) ||
      (expr !== undefined && (!expr.trim() || expr.startsWith('VF.')))
    )
      throw new TypeError('Invalid corrective ' + key);
    const g = region ? clamp(gains[region] ?? 1) : 1;
    const b =
      expr && Object.prototype.hasOwnProperty.call(expressions, expr)
        ? clamp(expressions[expr])
        : expr
          ? 0
          : 1;
    return clamp(bandValues[band]) * g * b;
  }
  const api = Object.freeze({ bands, regions, defaults, angles, weights, value });
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.ViewForm = api;
})(globalThis);
