# 衣物的黑边，到底是阴影还是穿插？

衣袖贴到手腕时，一圈暗色可能来自表面折角，也可能有两层网格相交。先在固定机位换光，看形状是否连续。再从动作里取出同一帧，在三维空间测两层的间距。这两项可以独立使用。

示例从仓库根目录运行，按 [README](../README.md) 安装 Python 依赖。接触检查需要 Blender 命令行，使用单独的后台进程。生成目录必须是新路径。接触报告含有物体名称、世界坐标和部分目标几何，请按输入模型的敏感程度保管。

## 1　固定机位，转灯检查折面

![在折扇样件上调整光向，黄框里是参与评分的区域](images/light.png)

已有 `work/fan/sail.npz` 时跳过第一行。第二行的四个数字从画面左上角开始，依次代表横坐标、纵坐标、宽和高，都是图像宽高的比例。

~~~sh
python -m astraforge demo --out work/fan
python -m astraforge light work/fan/sail.npz --view quarter --size 512 --box 0.22 0.27 0.57 0.53 --out work/light
python -m astraforge light work/fan/sail.npz --view quarter --size 512 --box 0.22 0.27 0.57 0.53 --flat --out work/facets
~~~

打开 `work/light/index.html` 和 `work/facets/index.html`，在两个页面选择同一方位角与仰角。默认法线由相邻面按面积加权。`--flat` 使用单个三角面的法线。只在平滑图出现的褶痕，值得查相邻顶点、法线和硬边。两个页面都有的轮廓折点，再去 [检查截面和网格](formats.md)。

- **相机**　五个固定方向与 `inspect` 共用。每次运行都按输入物的包围范围取景。跨网格的严格对照请用 `review`。
- **光源**　12 档方位角乘 3 档仰角。0° 方位指向相机，正值往画面右侧旋转。`lights.json` 的 `toward_light` 是从表面指向光源的单位向量，使用输入网格坐标。
- **读数**　双面可见，灰度为基底 0.10 加上正向漫反射项乘 0.88。评分用内部像素的亮度跨度、结构附近的亮度梯度和极亮极暗占比。三个推荐方向两两相隔至少约 48°。框选不改变取景。有效内部像素不足 40 时，扩大框选或提高分辨率。
- **局限**　这一步没有场景材质、自定义分裂法线、光线追踪或投影。导入的材质与灯光仍要在原渲染器里回看。

## 2　检查一个运动中的袖口

![第 24 帧的袖口。粉红点进入闭合圆台，白线标记布片和表面的三角形交线](images/contact.png)

~~~sh
blender -b --factory-startup --offline-mode --disable-autoexec --python-exit-code 4 -P blender/contact.py -- --example --out work/cuff
~~~

打开 `work/cuff/index.html`。合成样件是开口薄袖筒套在封闭圆台上。每帧取 816 个顶点和 1536 个面中心，预设间距 0.003 个场景单位。依次点击三个帧号，再勾选「只看接近与穿入」。以下为 Blender 5.3.1 的一组回归读数，切线附近的数值可能受版本和精度影响。

| 帧 | 已穿入 | 未穿入但距离不超过阈值 | 相交线段 | 如何看 |
| --- | ---: | ---: | ---: | --- |
| 1 | 0 | 0 | 0 | 抽查没有发现冲突 |
| 12 | 0 | 15 | 0 | 先检查靠近的那一侧，保留动作所需余量 |
| 24 | 271 | 187 | 90 | 面片穿过了目标，在原动作里查首次接触的时间 |

### 换成自己的物体

对可信的副本运行。命令里的 `Sleeve` 和 `Arm` 要换为当前视图层里两个不同的网格物体名。较大的角色可先在副本里单独准备衣袖和前臂。若文件里有依赖脚本的驱动，关闭自动执行后应核对姿势，必要时先在可信制作环境中烘焙。脚本不保存场景。

~~~sh
blender -b --factory-startup --offline-mode --disable-autoexec shot.blend --python-exit-code 4 -P blender/contact.py -- --probe Sleeve --target Arm --frames 1 7 12 18 24 --clearance 0.003 --budget 12000 --out work/sleeve
~~~

- **取样方向**　`--probe` 是需要检查的表面，`--target` 是被接近的表面。程序在每帧读取含父级变换和修改器的求值网格，应用世界矩阵。默认采用视图层求值，渲染专用修改器和实例需要另查。场景单位为米时，0.003 对应 3 毫米。程序不换算显示单位。
- **点与面**　顶点和面中心按固定种子抽样。`--budget` 限制点数，不限制三角面交线计算。接触点集中在窄边时，提高预算、缩小对象范围或交换两者再查。交线段按相交的三角形对计数，同一道褶皱可以产生很多段。
- **符号**　有边界、非流形边或绕序不一致的目标部件只给无符号距离。此时靠近的黄色点也只代表距离。封闭部件使用射线奇偶与歧义时的立体角检查。重叠部件取各自读数中的最小值，重叠区深度是估计值。自交、极薄间隙、大尺度差异与浮点误差都会影响判断。
- **动作范围**　可追加 `--move 0.01 0 0`，沿世界 X 轴试移本帧的检测点。记录静止目标的首次射线命中，不会移动任何物体。这不能代替两物体一起运动时的连续碰撞检测。初始穿入看负距离，试移的首次命中可能是离开表面的时刻。每轮最多 120 个指定帧。
- **回到 Blender**　在 `contact.json` 里找冲突帧。转到原场景对应帧，看同名部件，检查骨骼权重、修改器顺序与碰撞余量。调整副本，输出到新目录。先检查同一帧，再看前后几帧。

### 读出距离最小的点

~~~python
import numpy as np

with np.load("work/cuff/sample-002.npz", allow_pickle=False) as frame:
    k = frame["distance"].argmin()
    print(frame["point"][k], frame["closest"][k])
    print(frame["distance"][k], frame["signed"][k])
    print("kind / index", frame["kind"][k], frame["index"][k])
~~~

`kind` 为 0 表示顶点，为 1 表示三角形中心。`index` 与 `target_triangle` 分别指向当帧求值后的索引。修改器改变拓扑时，跨帧没有固定编号保证。`cuts` 给出世界坐标线段端点，`cut_triangles` 给出两侧的三角形编号。`target_chord` 为最近目标三角形中心向内发射的局部弦长，无法测量时为 NaN。这个值不等于衣料厚度。`tangent` 是试移向量去掉当前法线分量后的结果。`travel_fraction` 为沿试移路径首次命中的比例，−1 表示未测到。

## English quick guide

The first two experiments run on synthetic fixtures. Open each generated `index.html` locally. The lighting tool sweeps 36 directions at a fixed orthographic view, with a grayscale diffuse model. Its three picks favor local contrast. The Blender probe evaluates a pair of world-space meshes at explicit frames. Pink marks sampled penetration, amber marks nonnegative distances within the threshold, and white segments indicate noncoplanar cuts. Open targets give unsigned distances. Both reports are diagnostics. Inspect adjacent frames and keep the outputs private.

[完整工作流](workflow.md) · [Blender 使用手册](blender.md) · [返回首页](../README.md)
