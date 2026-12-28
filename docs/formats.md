# 输入、坐标与度量

以下命令假定已经生成 [折扇样件](workflow.md)。工具读取受信任的本地数据。请给每个操作一个新输出路径。中途失败可能留下部分文件，换新路径重试即可。

## 几何

| 文件 | 约定 |
| --- | --- |
| `.obj` | 每个 `v` 三个坐标，`f` 三个顶点，可含负索引。读入时忽略 UV、法线、材质与分组。请先三角化。 |
| `.npz` | 两个数值数组 `v` 和 `t`，形状分别为 N × 3 与 M × 3。`t` 从 0 开始计数。拒绝对象数组和额外项，声明解压总量最多 512 MiB。 |
| Blender 导出 | 使用对象本地空间的 Basis 或未变形的顶点坐标和循环三角形。绑定、材质和四边面仍留在原始场景中。 |

工具将位置转为小端 64 位浮点数，索引转为小端 32 位整数。几何指纹包含有序坐标与三角形索引，重新排点、翻面和单位变动都可能使已有参数失效。指纹不涵盖纹理、权重、单位标签或材质。

### 可复现的命令

~~~sh
python -m astraforge stats work/fan/sail.npz
python -m astraforge inspect work/fan/sail.npz --views front quarter reverse --size 420 --out work/views
python -m astraforge pick work/views/front.npz 235 205
python -m astraforge fit work/fan/sail.npz work/fan/fit/recipe.json --out work/repeat
python -m astraforge review work/fan/sail.npz work/repeat/candidate.npz --size 420 --out work/pair
python -m astraforge compare work/fan/sail.npz work/repeat/candidate.npz --samples 12000 --out work/cloud.json
python -m astraforge section work/fan/sail.npz --center 0 0 0.4 --normal 0 0 1 --out work/slice.json
~~~

上述像素仅适用于默认样件与 420 × 420 图。`pick` 的两个整数分别是列 x、行 y，左上角为 (0,0)。点击背景会被拒绝。命中的顶点是最前方三角形的最近投影角点，有时会落在轮廓线外。取点后要核对编号和相邻面。

## 相机

示例约定 +Z 向上，角色朝 −Y。正面相机在 −Y 一侧。`front` 为 0°，`quarter` 为 +50°，`reverse` 为 −50°，`side` 为 +90°，`back` 为 180°。可视化渲染使用正交相机。纯平面从侧面看可能没有任何像素，遇到空视图时请只选有效角度。

对齐点在相机原画幅的边界归一化。左上为 (0,0)，右下为 (1,1)。像素 (x,y) 的中心是 `((x+0.5)/W, (y+0.5)/H)`。如果参考图发生裁切、拉伸或加边，必须先恢复相机与图像坐标的对应关系。

`P` 为 3 × 4 矩阵。令 `h = P @ [x,y,z,1]`，投影为 `[h₀/h₂,h₁/h₂]`。数值求解也支持正深度的透视相机。`projection.camera_matrix` 取 Blender 的世界空间相机；若顶点为对象局部坐标，需要在右侧乘对象的世界矩阵。单视角只能约束两个方向。夹角很小的多台相机也无法可靠恢复深度。

## 参数文件

最方便的模板来自 `inspect` 或 `demo`。下面仅展示单条标记，数据示意不适用于其他模型。

~~~json
{"i": 1964, "cam": "front", "uv": [0.58, 0.47], "weight": [1, 1]}
~~~

| 字段 | 意义 |
| --- | --- |
| `version`、`mesh_sha256` | 格式版本 1 和输入的几何指纹。保留导出值。 |
| `resolution`、`views` | 宽高与相机名到矩阵的映射。用于误差计量与三维恢复。 |
| `marks` | 最多 2,048 条。每个顶点在每台相机最多出现一次，求解后分组最多 256 个控制点。权重可给一个数或水平、垂直两个数。 |
| `radius`、`limit` | 邻域半径与单顶点位移上限，均须大于 0。单位同输入几何。 |
| `mode`、`steps`、`guide` | RBF、ARAP 或 HYBRID。后两者迭代 1 至 50 次。HYBRID 使用 0 至 10 的位移先验权重。 |
| `gain` | 全局位移倍率，大于 0 且不超过 1。 |
| `share_coincident` | 默认关闭。对坐标完全相同的点临时合并求解，然后映射回原索引。每个重合组每个视角只保留一条目标。 |

`inspect` 的本地标记页包含几何坐标与命中表。为了避免生成过大的内嵌数据，当 `宽 × 高 × 视图数 + 3 × 顶点数` 超过一千万时仅输出逐视图文件。可降低分辨率、减少视图或使用 `pick`。命中表的 `face` 和 `vertex` 背景编号为 −1，`depth` 为朝相机方向的轴向投影值，`weights` 为重心坐标。

## 报告

- **投影与限幅**　`before_px`、`after_px` 仅统计有权重的标记轴。`capped_pins` 表示目标恢复时被限幅的控制点数。`clipped` 表示后续位移场超限的顶点数。`control_residual` 对照的是处理过的三维控制量。
- **按编号比较**　点数与三角形索引完全匹配时才有 `by_index`。重排后的同构网格仍要核对顶点含义。`split_copies` 统计相对于组内首个点偏离超过 1e−9 模型单位的副本。`flipped_candidates` 记录新旧法线夹角大于 90° 的非零面积三角形。它包含大角度旋转，不能单凭此断言面已翻转。
- **表面近邻**　两个方向都按面积独立采样并查询最近采样点。相同表面也存在采样误差。比较不同方案时固定坐标、单位、样本量和随机种子。不要把样本最大值当成精确 Hausdorff 距离。
- **截面**　每个相交三角形输出一段线及三角形编号。共面面片忽略，落在平面上的顶点归负侧。结果未自动连接成轮廓。
- **待审核**　`decision` 保持 `REVIEW`。零警告不能证明无自交、无穿插、绑定正确或角色美感合格。

[工作流](workflow.md) · [Blender](blender.md) · [首页](../README.md)
