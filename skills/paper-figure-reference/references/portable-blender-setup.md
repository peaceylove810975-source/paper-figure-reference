# 按需使用便携 Blender

检索、保真 PNG、组合库内的三维视图时，不下载 Blender。只有新增三维几何或重新渲染时才需要 Blender。先用后台 `bpy` 测试核验已有 4.5 LTS 程序，再考虑独立便携版本。

```text
python -X utf8 scripts/setup_blender.py --cache-dir "<你可写且信任的新缓存目录>"
```

自动绘图入口会在以下用户缓存子目录寻找已校验的便携程序。Windows 默认在 `%LOCALAPPDATA%/paper-figure-reference/blender`，Linux 默认在 `~/.cache/paper-figure-reference/blender` 或 `$XDG_CACHE_HOME/paper-figure-reference/blender`。如果使用其他目录，把成功检测到的程序绝对路径通过 `auto --blender` 提供给本次任务。自动绘图只检查既有程序，无法用作下载器。

- 返回 `ready` 时，读取 JSON 的 `executable`（绝对路径）与 `version`。可以通过 `--blender "<已知 Blender 程序的绝对路径>"` 指定手头已有安装；不会编辑系统 PATH，也不会更换已有安装。缓存只放在用户自己控制的目录，不使用共享可写目录。运行时不启用 Blender 用户偏好或自动脚本。
- 返回 `portable_consent_required` 时，只读探测已经完成，还没有下载。告诉实际使用者将从 Blender 基金会下载哪个包、多少字节及放在哪里。确认之后才加 `--allow-download`，或对已有的官网下载包使用 `--archive "<ZIP 或 TAR.XZ 路径>"`。运行后缓存的独立程序可离线读取；不需要全局安装、改 PATH 或安装插件。
- 官方版本固定为 **4.5.18 LTS**。Linux x64 .tar.xz **377,791,068** 字节，Windows x64 .zip **398,359,975** 字节。校验值来自[ Blender 基金会官方下载目录 SHA-256 清单](https://download.blender.org/release/Blender4.5/blender-4.5.18.sha256)，程序不从下载内容接受可替换的校验值。不套用 macOS、ARM64 或其他 Linux 发行版的包。没有支持的便携包时可以提供本机已兼容程序，或继续 2D。
- 出错时不自动删除已有缓存目录，也不把不完整的包作为通过。缓存最初从校验过的归档建成；复用时校验记录与程序摘要并重新烟测。此记录用于发现误修改，不能抵御能同时写入缓存文件和记录的同一账户。
- 真正下载完成后先校验大小及 SHA-256，再在临时目录解析并限制解压路径、成员、字符和符号链接，最后用后台 Blender 实际运行 `bpy`。禁止下载重定向、路径穿越、设备节点和超出预期的归档。不将未通过烟测的目录当作可用缓存。

下载程序优先按 2 MiB 分段，逐段检查响应区间，单段出错自动重试。服务器不支持分段时只接受完整响应。合并后仍要求大小和 SHA-256 全部匹配。无法连接官网下载站时，可以将同一版本的已知归档放到本机，用 `--archive` 走同样的校验流程。

将返回的路径显式传入统一入口。无需更改 PATH。

```text
python -X utf8 scripts/figure.py doctor --blender "<executable>"
python -X utf8 scripts/figure.py render --job examples/render-job.json --outdir "<新输出目录>" --blender "<executable>"
```

## 仍需的轻量绘图条件

- 保真 PNG：Python 3.12 / Pillow 13.0.0 已验证。Pillow 缺失时，在**本任务专用虚拟环境**中安装；先确认使用者同意下载，或从已经核验的离线 wheel 安装，不改系统 Python。命令显式选用该环境的 Python，不需要修改全局 PATH。
- SVG 栅格化与渲染后的带标注 PNG：需要可调用的 Inkscape 或在同一专用环境安装并验证 `resvg-py`。不要把 Pillow 保真编辑成功当作 SVG 渲染器已就绪。运行 doctor，并实际打开生成的图验证；缺渲染器时不把模型 PNG 误报成最终带标注 PNG。
- 随包 [Noto Sans CJK SC](../assets/fonts/README.md) 支持常见中英文字形。遇到缺字时请提供适用的本地字体并复核化学式和单位。
- 可用空间至少留 1.8 GB；实际空间会因系统与包体不同而变化。驱动/GPU 是否可用另测，缺 GPU 可走 CPU。

单位、部件结构或实验输入不明确时先问清；安装成功不是科学正确性验收。
