# SPDX-License-Identifier: GPL-3.0-or-later
"""Local HTML inspection page for the known synthetic sail fixture only."""

from .projection import project


def proof(out, report, k, views, before, after, baseline):
    buttons = []
    frames = []
    for i, (name, label) in enumerate(
        [
            ("front", "Front / 正面"),
            ("quarter", "50° / 斜侧"),
            ("reverse", "−50° / 留出视角"),
        ]
    ):
        buttons.append(
            f'<button data-view="{name}" aria-pressed="{str(i == 0).lower()}">{label}</button>'
        )
        p, q = project(views[name], before.v[k]), project(views[name], after.v[k])
        frames.append(
            f'<div data-camera="{name}" data-a="{p[0]:.9f},{p[1]:.9f}" data-b="{q[0]:.9f},{q[1]:.9f}"></div>'
        )
    rows = "".join(
        f"<tr><th>{cam}</th><td>{m['mean_px']:.3f} px</td><td>{report['after_px'][cam]['mean_px']:.3f} px</td></tr>"
        for cam, m in report["before_px"].items()
    )
    details = report["surface"]["by_index"]
    doc = """<!doctype html><html lang="zh-Hans"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>AstraForge · 折扇样件</title>
<style>
*{box-sizing:border-box}body{background:#171924;color:#faf6ea;font:16px/1.6 system-ui,sans-serif;margin:0}
main{max-width:1050px;margin:auto;padding:3.2vw}h1{font-size:clamp(28px,5vw,68px);line-height:1;margin:12px 0 26px;letter-spacing:-.04em}
small,em{font:700 13px/2 monospace;color:#8ef0d6}button,a{color:inherit;padding:.55rem .85rem;border:1px solid #6b7084;background:none;cursor:pointer;font:600 14px system-ui}
button[aria-pressed=true]{background:#8ef0d6;color:#111223}button:focus-visible,a:focus-visible{outline:3px solid coral}
nav{display:flex;gap:8px;flex-wrap:wrap;margin:18px 0}.twins{display:grid;grid-template-columns:1fr 1fr;gap:1.3vw}
figure{position:relative;background:radial-gradient(#35384a,#262936);margin:0;aspect-ratio:1}figcaption{position:absolute;left:4%;top:3%;font:700 13px/1.8 monospace}
img{width:100%;display:block}i{border:2px solid #ff765c;box-shadow:0 0 0 2px #30273e;position:absolute;width:13px;height:13px;transform:translate(-50%,-50%);border-radius:50%}
table{border-collapse:collapse;width:100%;margin:24px 0}td,th{text-align:left;padding:8px;border-bottom:1px solid #404456;font-variant-numeric:tabular-nums}
p{color:#c9ccdf;max-width:75ch}strong{color:#8ef0d6} @media(max-width:620px){button{padding:.4rem}figcaption{font-size:10px}td,th{font-size:13px;padding:6px}}
</style><main>
<small>ASTRAFORGE &nbsp; / &nbsp; CALIBRATION 01</small><h1>折扇上的一个点</h1>
<p>用正面和右侧两个投影，给同一个顶点设定目标。左侧留作检查，看背向镜头的折面有没有被带歪。红圈标出移动的控制点，另一枚固定点用来约束附近的形状。</p>
<nav>__BT__</nav>
<div class="twins"><figure><img id="a" alt="Before fitting" src="a-front-clay.png"><figcaption>01 &nbsp;原形</figcaption><i></i></figure>
<figure><img id="b" alt="After fitting" src="b-front-clay.png"><figcaption>02 &nbsp;候选</figcaption><i></i></figure></div>
<nav><button data-mode="clay" aria-pressed="true">白模</button><button data-mode="wire" aria-pressed="false">三角网</button><button data-mode="normal" aria-pressed="false">法线</button><button data-mode="depth" aria-pressed="false">深度</button></nav>
__FR__
<table><thead><tr><th>已用视角</th><th>原投影误差均值</th><th>候选误差均值</th></tr></thead><tbody>__ROWS__</tbody></table>
<p>移动了 <strong>__MOVED__</strong> 个顶点，法线反向候选 <strong>__FLIPS__</strong> 个。拟合点的投影误差只说明控制点的对位程度。深度图按各自可见范围拉伸，比较数值时请读 NPZ 文件。检查负角度、切片和相邻折面之后，再决定是否采用。</p>
<p>同样的目标，分片独立求解时有 <strong>__OLD__</strong> 个重合点分离。改用共点约束和 RBF 后降至 <strong>__NEW__</strong> 个。两次都能命中投影点，但只有后者保住了这条折线的接缝。</p><nav><a href="unshared.json">失败样例</a><a href="fit/report.json">测量报告</a><a href="fit/recipe.json">修形参数</a><a href="curve.json">曲线留出点</a><a href="shade.png">阴影距离场</a></nav>
<small>porfeng × GPT 6.3 Astra</small>
</main>
<script>
let camera='front',mode='clay';
function update(){
 const d=document.querySelector('[data-camera="'+camera+'"]').dataset;
 for (const k of ['a','b']){
   const im=document.getElementById(k), dot=im.parentNode.querySelector('i'),p=d[k].split(',');
   im.src=k+'-'+camera+'-'+mode+'.png';
   dot.style.left=(p[0]*100)+'%';dot.style.top=(p[1]*100)+'%';
 }
 document.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.view===camera||b.dataset.mode===mode)));
}
document.querySelectorAll('button').forEach(b=>b.onclick=()=>{camera=b.dataset.view||camera;mode=b.dataset.mode||mode;update()});update()
</script></html>"""
    for key, value in {
        "OLD": baseline["surface"]["by_index"]["split_copies"],
        "NEW": details["split_copies"],
        "BT": "".join(buttons),
        "FR": "".join(frames),
        "ROWS": rows,
        "MOVED": report["checks"]["changed_vertices"],
        "FLIPS": details["flipped_candidates"],
    }.items():
        doc = doc.replace("__" + key + "__", str(value))
    with (out / "index.html").open("x", encoding="utf8", newline="\n") as f:
        f.write(doc)
