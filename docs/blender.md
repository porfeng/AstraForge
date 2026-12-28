# 在 Blender 里使用 AstraForge

测试环境为 Windows 版 Blender 5.3.1。所有命令都从本仓库根目录运行。若终端找不到 `blender`，可将它替换为实际可执行文件。只使用受信任的场景副本。批处理脚本使用后台模式，保存时要求一个尚不存在的目标文件。

## ViewForm　视角修形

~~~sh
python ViewForm/pack.py
blender -b --factory-startup --offline-mode --disable-autoexec --python-exit-code 5 -P ViewForm/examples/make_demo.py -- calibration.blend
~~~

用“从磁盘安装”选择 `ViewForm/dist/ViewForm-0.1.1.zip`。打开 `calibration.blend`，在相机视图播放并比较 A/B。选项卡位于 3D 视图的 N 面板。切换到自己的模型前，阅读[绑定与解除](../ViewForm/docs/Guide.md)。锚点必须随头部运动，局部 −Y 朝正前，+Z 朝上。空白形态键要先制作差值才会有视觉变化。

视角驱动、几何修形与眼球注视是三套问题。一个角度的远眼宽度修正不能代替视线对焦。导出实时应用时，验证浏览器与 Blender 的视角方向、增益和表情门控。重放镜头时还要验证旋转经过阈值时是否平稳。

## Mesh Bridge　保留原始拓扑和现有表情

以下假设已有 `source.blend`，其中的对象名为 `Panel`。它应是本地、对象模式、单用户的可编辑网格。只支持相对形态键。请用实际输入名替换示例。

~~~sh
blender -b --factory-startup --offline-mode --disable-autoexec source.blend --python-exit-code 5 -P blender/mesh_bridge.py -- export --object Panel --out basis.npz
python -m astraforge inspect basis.npz --out work/panel
~~~

打开 `work/panel/index.html`，在至少两个有效视角标记，下载到 `work/checked.json`。只需调整很小一块时，把半径限制在该区域。选择可见且位置明确的顶点。原场景的世界变换不会被烘焙。现有表情即使启用，编辑基准仍是 Basis。

~~~sh
python -m astraforge fit basis.npz work/checked.json --out work/panel-fit
python -m astraforge review basis.npz work/panel-fit/candidate.npz --out work/panel-review
~~~

先读 `work/panel-fit/report.json`，打开对照页检视。确认后才运行下一条命令。

~~~sh
blender -b --factory-startup --offline-mode --disable-autoexec source.blend --python-exit-code 5 -P blender/mesh_bridge.py -- attach --object Panel --fit work/panel-fit --out reviewed.blend
~~~

写入时比对当前 Basis、候选几何与报告指纹，确认点数和三角形索引一致。存在警告时默认拒绝。只有逐条审核警告后才考虑在参数末尾加入 `--accept-warnings`。该标志无法绕过身份、拓扑和输出路径检查。

打开 `reviewed.blend`，在形态键列表找到包含 `Reviewed fit` 的新键。新键值为 1。将其他表情暂时归零，先比较新键在 0 与 1 的结果，再逐个恢复眨眼、微笑和口型。原文件仍可用来回退。通过 OBJ 重新导入会丢掉原工程中的权重和表情关系。

## CurveLab、Sculpt 与 ShadeLab

- 在 Blender 文本编辑器中打开并执行 `blender/curve_lab.py`，本次会话的 **Forge** 选项卡将出现曲线工具。选择一条开放的三维贝塞尔线生成圆管或发束，两条线可引导双轨扫掠。改动控制点后再刷新。输出网格已被改动、同一数据被复用或存在形态键时，请建立新输出。刷新会重建顶点坐标，先保留手工调整过的版本。
- `blender/sculpt.py` 提供局部笔刷、连通域限制和可取消的形态键层。`astraforge/shade_field.py` 计算二维符号距离，`drawn` 在 Blender 里写入非色彩数据纹理。`tests/blender_tools.py` 有可运行的投射、撤销与打包纹理示例。
- 这些模块可以在脚本中使用。本仓库提供的独立安装包是 ViewForm。装入它不会自动安装所有实验工具。

## BodyLab　五组比例与一个测试骨架

`examples/body.json` 以米为例，描述赤足静止姿势。将单位统一后量取地面、踝、膝、胯、腰、肩、颈、下巴和头顶的高度，以及肩关节半间距。目标只分五组。

| 目标 | 作用 |
| --- | --- |
| `head_units`、`neck_offset` | 头身比与颈长微调，保留下巴到头顶的距离 |
| `shoulder_offset_each` | 每侧肩部横向偏移，联动向两侧平举的手臂 |
| `waist_scale` | 腰部相对髋部的横向宽度 |
| `knee_fraction` | 踝至膝占踝至髋高度的比例 |
| `heel_degrees` | 绕足部横轴的独立姿势，示例中抬起足跟并补偿脚尖高度 |

~~~sh
blender -b --factory-startup --offline-mode --disable-autoexec --python-exit-code 5 -P blender/bodylab.py -- gauge --config examples/body.json --out gauge.blend
~~~

查看 1、20、40、60、80、100 帧。依次是赤足静止、落臂、抬手屈肘、迈步、微蹲、高跟偏移。脚本以数值比较样件的直接绑定和关节变换是否一致。样件没有人体皮肤和复杂衣装。

可选的 `fit` 路径仅面向共享单位坐标、原点居中、+Z 向上、脚尖朝 −Y 的简化 T 姿。对象世界矩阵须为单位阵。列出绑定到同一骨架的全部网格，各有一个骨架修改器。动画、约束、未清空姿势、复杂变形骨、附属挂件和网格形态键等情况可能被拒绝。不要对带表情和控制器的成品角色直接试跑。

~~~sh
blender -b --factory-startup --offline-mode --disable-autoexec base.blend --python-exit-code 5 -P blender/bodylab.py -- fit --config examples/body.json --armature Simple --meshes Skin --out body-review.blend
~~~

此命令将同一空间映射用于网格与静止骨骼端点，保留已有权重。高跟角度留给单独姿势。它不负责 VRM 导入、自动布线、权重修复和布料解算。真实模型仍需人工复查肩、腋下、膝盖、踝关节和衣物穿插。

## TouchLab 与 LightLab

[在袖口上量间距，在折扇上换光](diagnostics.md)。两个样件都能独立重建。真实场景的接触数据用世界坐标，Mesh Bridge 和换光工具的裸网格使用物体局部坐标，比较之前先确认变换与单位。

[回到工作流](workflow.md) · [测试方法](../CONTRIBUTING.md)
