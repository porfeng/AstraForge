# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare browser and Python band values. Requires Node, no npm packages."""
import json
import subprocess
from pathlib import Path
import sys
import math
import random

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ViewForm/src"))
from viewform import core  # noqa: E402


def main():
    js = """
    const vf=require('./web/viewform.js'), assert=require('node:assert/strict');
    const items=JSON.parse(require('fs').readFileSync(0,'utf8'));
    assert.deepEqual(vf.angles([0,0,0]),[0,0]);
    assert.equal(vf.value('VF.R45.Eyes@Blink',vf.weights(45,0),{Eyes:.5},{Blink:.8}),.4);
    assert.equal(vf.value('Blink',vf.weights(12,3)),null);
    assert.equal(vf.value('VF.R45@Blink',vf.weights(45,0)),0);
    assert.equal(vf.weights(45,0,{}, {Strength:.75,Horizontal:.5}).R45,.375);
    assert.throws(()=>vf.value('VF.Unknown',{}));
    assert.throws(()=>vf.weights(22,NaN));assert.throws(()=>vf.angles([Infinity,0,0]));
    assert.throws(()=>vf.weights(0,0,{quarter:70,side:20}));
    console.log(JSON.stringify(items.map(([a,b,p])=>vf.weights(a,b,p))));
    """
    rng = random.Random(76)
    cases = []
    for p in [core.DEFAULT, core.Profile(0, 37, 67, 120, 2, 23, 13, 85)]:
        for a in [0, 6, 45, 60, 70, 89, 90, 91, 180, -45, -70, 540, -450]:
            for b in [0, 3, 4, 12, 24, -24, 33, 35, -37, 82, 90]:
                cases.append((a, b, p.as_dict()))
        for _ in range(500):
            cases.append((rng.uniform(-720, 720), rng.uniform(-90, 90), p.as_dict()))
    rows = json.loads(
        subprocess.check_output(
            ["node", "-e", js], input=json.dumps(cases).encode(), cwd=ROOT
        )
    )
    assert len(rows) == len(cases)
    worst = 0.0
    for (a, b, p), v in zip(cases, rows):
        truth = core.weights(a, b, core.Profile(**p))
        assert truth.keys() == v.keys()
        worst = max(worst, *[abs(x - v[k]) for k, x in truth.items()])
    assert math.isfinite(worst) and worst < 1e-11
    print("PASS", len(rows), "angles, max absolute difference", worst)


if __name__ == "__main__":
    main()
