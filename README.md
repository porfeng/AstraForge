# AstraForge

**简体中文** · [English](README.en.md)　|　[下载源码 ZIP](https://github.com/porfeng/AstraForge/archive/refs/heads/main.zip) · [ViewForm 插件](ViewForm/README.md) · [工作流](docs/workflow.md) · [GPL-3.0-or-later](LICENSE)

**AstraForge 是一套给角色建模师和技术美术用的开源工具。** 在 Blender 里让修形跟随镜头，在浏览器里给同一个顶点标出多个视角的目标，再用 Python 检查接缝、法线和衣物穿插。计算在本机完成，无需 AI 账号或 API 密钥。

*Blender tools for camera-driven shape keys, multi-view mesh fitting and contact inspection.*　[Read in English →](README.en.md)

## 转到 45°，看远处那只眼睛

![同一台正交相机下，左侧为校准面具原形，右侧为 ViewForm 修形，水平角 45°](docs/images/viewform.png)

**现在就能试。** 下载并解压整个仓库，双击 `web/index.html`。横向拖动面具，再把强度从 100% 拉到 0%。停在 45° 点「眨眼」，观察远眼、嘴角和下巴。左右共用相机，左边始终保留原形。右上角可切换中英文。画面需要 WebGL 2，无法开启时仍可查看权重。

**在 Blender 里用。** 在仓库根目录运行下面的命令，再从磁盘安装 `ViewForm/dist/ViewForm-0.1.1.zip`，启用插件后在 3D 视图按 `N` 打开 ViewForm。

~~~sh
python ViewForm/pack.py
~~~

[ViewForm 绑定指南](ViewForm/docs/Guide.md) · [生成带眨眼和相机轨迹的 Blender 示例](ViewForm/README.md)

ViewForm 在头部局部坐标中读取相机角度，驱动预先雕好的校正形态键。可以只给眼睛加权，也可以让修形跟随眨眼。换成自己的角色时，需要为它制作对应的形态键。仓库里的独立面具用来演示这个过程。

## 两个视角都对齐了，接缝为什么还会裂？

这把[五片折扇](docs/images/fan.png)有四条公共边。在正面和 +50° 移动同一个点，保留 −50° 做检查。用同一个 RBF 求解器，两次的最大投影误差都小于 0.001 像素。独立移动扇面时有 **29 个重合顶点副本分离**，让公共边上的重合点一起移动后降至 **0 个**。

| 在两个视角标同一个点 | 在第三个视角检查改动范围 |
| --- | --- |
| [![标记页中选中同一个扇面顶点，设置目标和位移上限](docs/images/pins.png)](docs/images/pins.png) | [![用同机位位移热图比较两个版本，查看接缝和法线读数](docs/images/review.png)](docs/images/review.png) |
| 拖动设目标，单击固定锚点。 | 切换白模、线框、法线和位移热图。 |

只对本应一起运动的接缝开启共点约束。眼皮与眼球、外套与内搭需要各自的活动空间。[查看六组实验和 AI 辅助检查示例](docs/workflow.md)

### 自己跑一遍

在仓库根目录使用 Python 3.10 或更高版本。建议在虚拟环境中安装依赖。重复实验时请换一个输出目录。

~~~sh
python -m pip install -r requirements.txt
python -m astraforge demo --out work/fan
python -m astraforge inspect work/fan/sail.npz --out work/points
python -m astraforge review work/fan/sail.npz work/fan/fit/candidate.npz --out work/check
~~~

1. 打开 `work/fan/index.html` 看折扇和失败样例。运行 `python examples/compare_solvers.py` 可比较三种求解器。
2. 打开 `work/check/index.html` 看内置修形的前后对照。
3. 想试自己的改法，打开 `work/points/index.html`，从两个角度标记一个点，固定附近的锚点。把导出的标记存为 `work/checked.json`，然后运行下面两行。结果在 `work/review/index.html`。

~~~sh
python -m astraforge fit work/fan/sail.npz work/checked.json --out work/fit
python -m astraforge review work/fan/sail.npz work/fit/candidate.npz --out work/review
~~~

> **遇到误差变大的警告？** 这组正交相机只绕竖轴旋转，同一顶点在两张图里应当等高。一次试标中，两个目标相差约 2.52 像素，斜侧误差从 1.00 增到 1.26 像素。对齐高度后又碰到位移上限。把正面目标的水平移动量减小 2 像素，两条警告都消失了。先检查标记，再缩小改动，最后回看第三个角度。

## 袖口那圈暗色，是折面还是穿插？

| LightLab · 固定相机，转动灯光 | TouchLab · 逐帧测量衣袖和手臂 |
| --- | --- |
| [![从 36 个方向观察折扇的几何起伏](docs/images/light.png)](docs/images/light.png) | [![第 24 帧袖口处的穿入采样点与三角面交线](docs/images/contact.png)](docs/images/contact.png) |
| 预览 36 个光向，按选区反差推荐三个观察方向。 | 粉色标出穿入点，黄色表示间距不足，白线表示三角面相交。 |

在袖口样例中，第 12 帧已有 15 个采样点接近前臂，尚未检测到交线。第 24 帧有 271 个采样点进入前臂。回到原动作检查这两帧之间的变化。[复现实验，或换成自己的网格](docs/diagnostics.md)

折扇练习完成后可以直接运行以下命令。第二行需要系统能找到 Blender。分别打开两个输出目录里的 `index.html` 查看结果。

~~~sh
python -m astraforge light work/fan/sail.npz --view quarter --out work/light
blender -b --factory-startup --offline-mode --disable-autoexec --python-exit-code 4 -P blender/contact.py -- --example --out work/cuff
~~~

## 带到自己的项目里

- [Blender 脚本](docs/blender.md)可以把改动写进新文件的形态键、沿引导线生成发束，或在简化骨架上联动调整身体比例。
- [输入格式和测量约定](docs/formats.md)说明坐标、单位、顶点身份及报告的限制。请从可信副本开始。标记页和接触报告可能包含网格数据，请留在本机。
- [AI 辅助工作流](docs/workflow.md)给出如何从参考图提出假设、固定对照条件和审核修改参数的示例。AI 参与讨论，选点、限幅和验收由使用者决定。

在 Windows、Blender 5.3.1、Python 3.12.3 下验证。其他平台和 Blender 版本尚未验证。[测试与贡献](CONTRIBUTING.md) · [版本记录](CHANGELOG.md)

**[porfeng × GPT 6.3 Astra](CREDITS.md)** · 通用工具、文档和合成示例采用 [GPL-3.0-or-later](LICENSE)。ASTRA 角色、白龙模型和影片另行保留权利，未收录在本仓库。
