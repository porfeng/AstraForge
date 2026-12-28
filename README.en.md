# AstraForge

[简体中文](README.md) · **English**　|　[Download source ZIP](https://github.com/porfeng/AstraForge/archive/refs/heads/main.zip) · [ViewForm add-on](ViewForm/README.md) · [Tests](CONTRIBUTING.md) · [GPL-3.0-or-later](LICENSE)

**AstraForge is an open-source toolkit for character modelers and technical artists.** Drive corrective shape keys from the camera in Blender, pin the same vertex in multiple views in a browser, and use Python to check seams, normals and clothing contact. The tools run locally without an AI account or API key.

## Turn to 45° and watch the far eye

![The same orthographic camera shows the base mask on the left and the ViewForm correction on the right at 45 degrees](docs/images/viewform-en.png)

**Try it in a browser.** Extract the entire source ZIP and open `web/index.html` locally. Drag to orbit, then move Strength from 100% to 0%. At 45°, click Blink and compare the far eye, mouth and chin. Both views share a camera. The left mask always shows the base shape. Use the language button at the top right to switch between English and Chinese. If WebGL 2 is unavailable, you can still inspect the weights.

**Try it in Blender.** Run this command from the repository root. In Blender, use **Install from Disk** to install `ViewForm/dist/ViewForm-0.1.1.zip`. Enable the add-on and press `N` in the 3D Viewport to find the ViewForm panel. Select **EN** for English.

~~~sh
python ViewForm/pack.py
~~~

[Create an animated Blender example and bind your own mesh](ViewForm/README.md) · [Chinese guide](ViewForm/docs/Guide.md)

ViewForm measures camera angles in the head's local frame and blends corrections you sculpt. You can adjust the eyes independently or tie a correction to a blink. The example uses a synthetic mask. Each new character needs its own corrective shapes.

## Both views hit the target. Why did the seam open?

The [five-panel fan](docs/images/fan.png) has four shared edges. Move one point using the front and +50° views. Keep −50° for inspection. Two runs of the same RBF solver both produce less than 0.001 pixels of peak projection error. Solving panels independently separates **29 coincident vertex copies**. Moving the shared edge vertices together brings that count to **zero**.

| Pin one vertex in two views | Check the edit in a third view |
| --- | --- |
| [![Pin editor with two targets for one vertex, a radius and a displacement limit](docs/images/pins.png)](docs/images/pins.png) | [![Displacement heatmaps under matched cameras with a count of split vertices](docs/images/review.png)](docs/images/review.png) |
| Drag to set a target. Click in place to pin an anchor. | Compare the clay, wireframe, normal and displacement views. |

Only share positions along seams that should stay together. Eyelids and eyeballs, for example, need room to move independently.

### Reproduce the experiment

Use Python 3.10 or later from the repository root, preferably in a virtual environment. Install dependencies once. Use fresh output directories for each run.

~~~sh
python -m pip install -r requirements.txt
python -m astraforge demo --out work/fan
python -m astraforge inspect work/fan/sail.npz --out work/points
python -m astraforge review work/fan/sail.npz work/fan/fit/candidate.npz --out work/check
~~~

1. Open `work/fan/index.html` to see the fan and the failed fit. Run `python examples/compare_solvers.py` to compare all three solvers.
2. Open `work/check/index.html` to inspect the built-in correction.
3. For your own edit, open `work/points/index.html`. Mark the same vertex from two angles and pin a nearby anchor. Save the exported targets as `work/checked.json`, then run the following commands. Open `work/review/index.html` to inspect your result.

~~~sh
python -m astraforge fit work/fan/sail.npz work/checked.json --out work/fit
python -m astraforge review work/fan/sail.npz work/fit/candidate.npz --out work/review
~~~

> **Did the fit make one view worse?** These orthographic cameras rotate around the vertical axis. A vertex should sit at the same height in both images. In one trial, a 2.52-pixel height mismatch increased the side-view error from 1.00 to 1.26 pixels. Matching the heights exposed a second warning about the displacement limit. Reducing the horizontal move in the front view by 2 pixels cleared both warnings. Always inspect the third view afterward.

## Is that dark edge a fold or a collision?

| LightLab · Move the light | TouchLab · Measure contact |
| --- | --- |
| [![A fan lit from a selection of 36 directions](docs/images/light.png)](docs/images/light.png) | [![Three projections of a cuff intersecting a forearm at frame 24](docs/images/contact.png)](docs/images/contact.png) |
| Keep the camera fixed. Rank 36 directions by local contrast and inspect three picks. | Pink marks penetration, yellow marks low clearance and white lines show triangle intersections. |

At frame 12, 15 cuff samples are close to the arm and the probe finds no intersection segments. At frame 24, 271 samples are inside the arm. Inspect the frames between them in Blender. After the fan demo, run these commands with Blender on your PATH, then open `index.html` in each output directory.

~~~sh
python -m astraforge light work/fan/sail.npz --view quarter --out work/light
blender -b --factory-startup --offline-mode --disable-autoexec --python-exit-code 4 -P blender/contact.py -- --example --out work/cuff
~~~

## Bring your own assets

- [Blender scripts](docs/blender.md) write an edit to a new shape key in a separate file, sweep strands along guides and adjust proportions on simple rest rigs.
- [Data formats](docs/formats.md) cover axes, units, vertex identity and metric limits. Start with a trusted copy. Keep inspection pages and contact reports private because they can contain geometry.
- [The modeling workflow](docs/workflow.md) explains where AI assistance fits. Ask for a hypothesis and a test that could disprove it. Keep one camera out of the fit, review proposed targets, and decide which changes to accept. The tools never call an external model.

The detailed workflow guides are primarily in Chinese. The [ViewForm instructions](ViewForm/README.md) and [diagnostics quick guide](docs/diagnostics.md#english-quick-guide) are available in English. Tested on Windows with Blender 5.3.1 and Python 3.12.3. Other platforms and Blender versions remain unverified. [Contributing](CONTRIBUTING.md) · [Release notes](CHANGELOG.md)

**[porfeng × GPT 6.3 Astra](CREDITS.md)** · The generic tools, documentation and synthetic examples are available under [GPL-3.0-or-later](LICENSE). The ASTRA character, white dragon model and films are separate works with rights reserved. They are excluded from this repository.
