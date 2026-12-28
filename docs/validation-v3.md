# 3.0 验证范围

本版把新装置的出图分成两步。能读图的智能体负责把证据和假设写入蓝图，离线程序自动生成零件、材质、主图和标注。独立看图的结果可能不同。想减少重复判断，优先分享经确认的蓝图。

## 已实际验证

| 问题 | 测试方式与观察 |
|---|---|
| 未安装 Blender 能否现场新建三维图 | Windows x64、Python 3.12，Pillow 13.0.0、resvg-py 0.5.0、wasmtime 51.0.0。禁用 Blender 后从两份原创蓝图生成新的 GLB、PNG、可编辑标注与检查报告 |
| 能否保留主体结构与局部细节 | 两个不同模型使用隔离的对话和各自的文件副本，分别观察同一份获授权的本地测试输入、独立建模并生成正式图。独立复核发现一稿局部对比度不足。调整共用光影和排版程序后，分别用两份原蓝图重渲。每一稿的模型和零件编号图均与其各自的初稿一致，两稿间的零件拆分不同。两稿均通过本次视觉审查。没有公开测试输入、蓝图和成图 |
| 相同蓝图能否重现 | `cutaway.json` 正式主图为 3126 × 2724。同一环境重新建模和渲染，8,515,224 个像素中变化为 0。GLB、透明视图、零件编号图和 SVG 的摘要也一致 |
| Blender 附加文件是否有效 | Blender 4.5.18 LTS 后台建场景、保存、重开并运行 Cycles。剖面容器有 19 个有名称的网格，回读 57,668 个三角面。两种环境共用主图渲染，Cycles 另存 |
| 测量的适用条件 | 84 个程序合成的正视试例，主体边界误差不超过 3 像素，中轴误差不超过 2 像素。80 个俯角误差在 2.5° 内，3 个小图偏差较大，另 1 个留空。7 个照片或多面板试例均返回低置信度。数字限于这些试例 |
| 误标和错误装配会怎样 | 测试包括被完全遮挡的标签、内外径冲突、插入深度、伸出端被改齐、重复字段、图像与模型被改写以及原图摘要不匹配。语义仍需看图校对 |
| 升级是否可撤销 | 在独立用户目录从未修改的 2.3.0 实装升级，随后恢复旧版。回滚后的 1,374 个文件指纹与升级前一致。另测无依赖、旧双依赖及三依赖环境 |

## 客户端加载与出图分别验

在本地隔离目录使用完整副本。三个探测都没有把实验图发给外部模型。不同客户端对技能入口的调用方式可能变化，换版本后请重新核实。

- DeepSeek Harness 0.3.0-rc.4，Node.js 24.24.0。调用真实文件系统技能提供器、注册表和原生 `skill` 工具，检查唯一匹配、资源目录、返回正文、蓝图示例、脚本及内核摘要。未在该测试中进行 DeepSeek 模型推理。
- Codex CLI 0.180.0-alpha.5.1 使用本机 app-server 的 `skills/list` 强制重载，核对启用状态、路径与说明。已验证受信任项目中的 `.agents/skills` 和在其他项目中使用独立 `CODEX_HOME/skills`。此版 Windows 客户端会读取系统账户的共享技能，仅设置临时 `USERPROFILE` 没有切换共享目录。
- OpenCode 1.19.6 使用 `debug skill` 检查完整技能的位置、说明和正文。
- 此轮未实测 Claude Code、其他客户端的会话激活、其他操作系统和不同 Python 版本的整套新建模功能。支持安装路径不等于已实测绘图质量。

## 自己复核

在实际的技能目录，用安装回执中指向的解释器执行。选择全新的输出目录。

```sh
python -B -X utf8 scripts/figure.py doctor --verify-assets
python -B -X utf8 scripts/figure.py auto --job examples/blueprints/cutaway.json --no-blender --outdir demo
python -B -X utf8 scripts/figure.py check --bundle demo
python -B -X utf8 scripts/figure.py replay --bundle demo --outdir again
```

核对 `available.studio_cpu`、`mesh=true`、`draft=false` 和 `model.glb`。检查返回 `automatic=pass` 且 `status=pending` 时，退出码 2 表示还要核对图意。打开 `figure.png` 看标注、端部和剖面，再看 `again/replay.json`。原图标定的任务要另传 `--reference`。不得把这些样例的通过记录当作新装置的科学结论。

## 开发者复建

开发者可用 Zig 0.17.1 在仓库根目录执行 `python tools/build_studio.py --zig <zig路径> --check`。安装和使用不依赖编译器。内核源文件为 [studio.c](../tools/studio.c)，随包模块不导入主机函数，不读取文件或网络。宿主限制线性内存、部件和三角面数量。发布包校验程序检查源码与模块各自的摘要和导入表。验证仅覆盖分发的一组版本和测试环境。
