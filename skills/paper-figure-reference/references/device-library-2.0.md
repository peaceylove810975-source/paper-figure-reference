# 原创装置模型、材质和标准画法

[60 种设备示意图谱](../examples/device-library/atlas-60.png)按用途分成 10 组。每种设备都有独立的部件定义。模板用于说明结构和排版，颜色、材质、液位、内部结构、相对尺度和接口都属于示例设定。绘制实际装置时，请用原图、实验记录和已确认的尺寸逐项核对。

## 直接使用随包视图

`scripts/figure.py catalog` 列出 60 种设备。完整版含 216 个透明背景的 PNG 与同名 JSON。标准、正侧与轴测图宽 1600 像素。12 种重点装置另有 3200 像素宽的剖面、1600 像素宽的半透明和爆炸视图。读[组合说明](高清素材组合.md)可直接使用这些成果。下方三档采样是重新建模的默认参数，预制素材的视角、渲染方式与采样数见各自的元数据。

## 输出一件设备

新建三维场景前运行 `python -B -X utf8 scripts/figure.py doctor`。Windows 可查看 `memory_snapshot`。其中 `physical_available_mib` 反映当前可用物理内存，`commit_available_mib` 反映 Windows 当时可再提供给当前进程的内存提交额度。后者受系统和进程限制影响，两项不能相加。它们都是瞬时读数，参见 [Microsoft 的 MEMORYSTATUSEX 字段说明](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/ns-sysinfoapi-memorystatusex)。

电脑繁忙时，优先使用已渲染视图。确实需要新建场景时，可先降低输出尺寸，用 `python -B -X utf8 scripts/figure.py render --job examples/render-job.json --outdir demo-render --threads 2` 试跑。默认最多使用 4 个渲染线程。`--threads` 控制渲染线程数，不限制整个程序的内存。检查命令不会修改系统设置或分页文件。

在技能目录使用 Python 3.9 及以上版本运行以下命令。导出 SVG 与三维输入 JSON 均无需 Blender。最后一条命令用于有 Blender 的机器。

```sh
python -B -X utf8 scripts/device_library.py --list
python -B -X utf8 scripts/device_library.py --id shell_tube --style section --quality preview --outdir hx-input
python -B -X utf8 scripts/figure.py validate-scene --scene hx-input/scene-input.json
blender -b -noaudio --factory-startup --disable-autoexec --python-exit-code 1 --python -B -X utf8 scripts/science_scene.py -- --scene hx-input/scene-input.json --outdir hx-render
```

输入目录与渲染目录必须新建或为空。前者包含 `device.svg`（逐面矢量，可按 `data-part` 选取）、`scene-input.json`（每个零件可独立修改），以及 `device.json`（分类、名称、实际接口、示意声明）。后者包含 `scene.blend`（不同部件分别为命名网格对象，非单一合并网格）、`scene.png`（RGBA）和 `scene.json`（实际分辨率、单位和投影锚点）。旧版 `science-scene.json` 与基本图元仍可直接渲染。

六种画法：`flat` 正投影扁平色；`isometric` 简化漫反射轴测；`material` 真实着色器材质示意；`transparent` 仅外壳/盖板半透明；`section` 圆壁移除朝相机的局部扇区并封堵断面，板式组件剖去前段，检修盖揭开；`exploded` 保持组成件、拉开放置间距。二维 SVG 的透明度和深度排序是矢量近似，折射、粗糙度、真实遮蔽以 Cycles 成图为准。爆炸图的间距不是实际安装尺寸。

三档输出分别为 `preview` 1600 × 1280、16 采样，`standard` 3200 × 2560、48 采样，`fine` 4800 × 3840、96 采样。使用 Cycles、正交相机、主光、补光与轮廓光，配合几何倒角、曲面平滑和透明背景。导出时按环境选择降噪方式。自动模式在渲染前做小图探测，失败时退回 CPU。可用 `--device cpu` 固定 CPU。其他 GPU 平台的性能需另测。印刷前按期刊的最终栏宽计算有效 dpi 并做视觉复核。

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
blender -b -noaudio --factory-startup --disable-autoexec --python-exit-code 1 --python tests/blender_device_smoke.py -- new-smoke
python tests/render_device_atlas.py --renders new-smoke --font PATH_TO_CJK_TTF --out atlas.png
```

验证包括十类×六种、不重复几何、每件独立部件、网格封闭和绕序、12 项精细剖面、六种画法和三档尺寸、禁止覆写与非法参数拒绝。Blender 批测实际保存并读取每件成图、核对可编辑对象、输出尺寸/透明度/唯一哈希。低分辨率渲染仅验能力，不代替逐台仪器的实测对照、论文级视觉复核或各平台的实际调用。
