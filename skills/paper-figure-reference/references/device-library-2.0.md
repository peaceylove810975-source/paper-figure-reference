# 原创装置模型、材质和标准画法

[60 件设备实物渲染图谱](../examples/device-library/atlas-60.png)。图谱来自 60 个分别建立的 Blender 场景，不是 60 个别名或一张生成图；优先的 12 件显示剖切，其余显示外观。运行时在线安装、账号或付费服务均不是必需条件。**模板是通用示意，非用户实测、非生产图纸。** 图上颜色、材料、液位、内部结构、相对尺度和接口仅是本模板的明确设定，不应用来推断真实装置。没有结构证据时，不能把模版几何当作实际模型。

## 输出一件设备

在技能目录运行（Python 3.9+；导出 SVG 与 3D 输入 JSON 不需要 Blender）：

```sh
python scripts/device_library.py --list
python scripts/device_library.py --id shell_tube --style section --quality preview --outdir hx-input
blender -b --factory-startup --python-exit-code 1 --python scripts/science_scene.py -- --scene hx-input/scene-input.json --outdir hx-render
```

输入目录与渲染目录必须新建或为空。前者包含 `device.svg`（逐面矢量，可按 `data-part` 选取）、`scene-input.json`（每个零件可独立修改），以及 `device.json`（分类、名称、实际接口、示意声明）。后者包含 `scene.blend`（不同部件分别为命名网格对象，非单一合并网格）、`scene.png`（RGBA）和 `scene.json`（实际分辨率、单位和投影锚点）。旧版 `science-scene.json` 与基本图元仍可直接渲染。

六种画法：`flat` 正投影扁平色；`isometric` 简化漫反射轴测；`material` 真实着色器材质示意；`transparent` 仅外壳/盖板半透明；`section` 圆壁移除朝相机的局部扇区并封堵断面，板式组件剖去前段，检修盖揭开；`exploded` 保持组成件、拉开放置间距。二维 SVG 的透明度和深度排序是矢量近似，折射、粗糙度、真实遮蔽以 Cycles 成图为准。爆炸图的间距不是实际安装尺寸。

三档：`preview` 1600×1280/16 samples、`standard` 3200×2560/48、`fine` 4800×3840/96。Cycles、正交相机、主光/补光/轮廓光、几何倒角和曲面平滑、双边抑噪与透明背景为统一预设。按环境检查加速设备，自动模式在实际渲染前作小图探测，失败退回 CPU；`--device cpu` 固定 CPU。未实际测试的 GPU 平台不做性能承诺。印刷前按期刊的最终栏宽计算有效 dpi 并做视觉复核。

## 改尺寸、颜色、零部件，而不改代码

`--scale 1.2` 等比例缩放，或在 `--edit edit.json` 中提供修改：
```json
{"stretch":[1.05,1.0,1.2],"colors":{"brushed_steel":"8299aa"},"parts":{"tube_0":{"scale":[1,1.1,1.1],"translate":[0,0,0.02],"material":"copper"}}}
```
使用 `scene-input.json` 中真实的零件 ID。更换为别种材料，移动、缩放、隐藏部件，或改材质示意色都可单独进行。真实原图不能擅自改动、增删未知部件；务必先由事实/证据确认。原生 `.blend` 内保留 3D 可编辑性，不依赖外部贴图。

## 24 套程序材质

耐蚀钢、拉丝钢、铝、铜、钨、铂；石墨、氧化铝、氮化硼、石英、耐火砖、保温棉；普通玻璃、磨砂玻璃、亚克力；水、熔盐、电解液、油；橡胶、塑料、PTFE、陶瓷胶、喷涂金属。`device_materials.py` 定义统一颜色/粗糙度/金属度/透射/折射和表面纹理；Principled 着色器统一设置反射。拉丝/纤维使用波纹，颗粒/多孔使用噪声和微观法线，光滑液体和抛光透明介质明确不加凸起。所有数值仅为示意外观。

## 复核范围

```sh
python -m unittest discover -s tests -p test_device_library.py
blender -b --factory-startup --python-exit-code 1 --python tests/blender_device_smoke.py -- new-smoke
python tests/render_device_atlas.py --renders new-smoke --font PATH_TO_CJK_TTF --out atlas.png
```

验证包括十类×六种、不重复几何、每件独立部件、网格封闭和绕序、12 项精细剖面、六种画法和三档尺寸、禁止覆写与非法参数拒绝。Blender 批测实际保存并读取每件成图、核对可编辑对象、输出尺寸/透明度/唯一哈希。低分辨率渲染仅验能力，不代替逐台仪器的实测对照、论文级视觉复核或各平台的实际调用。
