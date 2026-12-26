# Same-canvas figure editing

## 先测量原图

在技能根目录运行，路径替换成当前任务的原图和新目录。仅在确认底部旧图例有几行时添加 `--footer-lines`，参数是旧行数，和图例条数无关。以下用两行旧图例举例。

```sh
python -B -X utf8 scripts/figure.py inspect --source "source.png" --footer-lines 2 --outdir measurement
```

读 `inspect.json` 和 `rulers.png`。标尺标的是原图像素，预览图可能缩小。没有指定行数或候选区域检查未通过时，只做测量。通过时还可查看原尺寸的 `footer-preview.png` 和 `draft.json`。橙框标出候选范围，深色像素行和留白无法证明这块区域仅有旧文字。工具不做 OCR，不将图片发往网络。

1. 对照原图和经作者确认的名称表核对每一个编号。确认候选框完全包含旧图例、背景为白色，且不含装置、图线、数据和比例尺。没有证据时保留测量结果，说明缺少哪些资料。
2. 有证据后，在草稿中填写 `apparatus_bbox`、`labels`、`language` 和 `legend_panel.reference`，再将 `confirmed_text_only` 改为 `true`。按[公开样例](../examples/annotate-job.json)的字段填写，按实际像素调整 `regions` 和 `legend_rect`。保留 `source_sha256`，运行前会复核原文件。换原图后重新测量。
3. 运行 `python -B -X utf8 scripts/figure.py annotate --job measurement/draft.json --outdir corrected`。核对成图及保护区像素，再用 `python -B -X utf8 scripts/figure.py check --bundle corrected` 独立复核。复核的退出码 2 表示仍需人工确认。不要把测量预览或草稿作为成品交付。

## Editing contract

Use this workflow for a real uploaded, oriented PNG/JPEG. Do not redraw an apparatus to change a legend. The older `figure_overlay.py` deliberately grows the canvas; it is not the same as local same-canvas editing.

```sh
python examples/make_edit_example.py demo-input
python scripts/figure_edit.py --job demo-input/legend.json --outdir demo-legend
python scripts/figure_edit.py --job demo-input/numbered.json --outdir demo-numbered
python scripts/figure_edit.py --job demo-input/direct.json --outdir demo-direct
python tests/test_figure_edit.py -v
```

The example uses an original, synthetic, nonexperimental recirculation schematic. Never put personal source images, parameter files, private .blend files, or generated local bundles into a public commit.

**Coordinates and evidence.** Rectangles are integer image pixels, top-left origin, half-open `[left,top,right,bottom]`, before any resizing. All files are local; relative input paths resolve against the job file's directory. Copy placement/part identity from the user's verified source; the program does NOT identify scientific parts. It checks that IDs 1..N are unique and contiguous, component keys are unique, and geometry is in bounds. Its machine-readable report gives ID ↔ component ↔ label ↔ anchor for human verification. A review is still necessary for a leader that crosses an unmarked device feature, print contrast, and any tentative part assignment.

**Three distinct intents**

- `mode: preserve`: use an immutable source and explicit authorized `regions` (rectangles) or binary 1/L PNG `mask` (255 editable, 0 protected). Only pixels in that mask may change. Original canvas, geometry and external pixels are not resampled. For a flattened legacy legend that must disappear, set `restore: clean` and provide a same-size, same-profile unlabelled `clean_source`. The two images must agree outside your mask; otherwise the program stops, not guesses. `restore: none` is additive and never clears old marks. `layout: none, labels: []` with clean restore is the clear-only option. No inpainting. If the author explicitly identifies a standalone, opaque bottom text-only footer, an optional `restore: legend_panel` can replace that panel, **not recover its underlying stock**. Supply `apparatus_bbox` and `legend_panel: {"confirmed_text_only":true,"reference":"source evidence","old_row_count":4,"color":"#ffffff"}`. The mask must be a single lower rectangle, clearly separated from the apparatus; neutral color, row count, gaps and density must pass. PNG, check and SVG retain a manual-review flag/geometry for that footer. Do not use this option for source labels over apparatus, colored scales, micrographs or plots.
- `mode: visual_optimize`: the same constraints, with independently adjustable text/line style. Only on a confirmed schematic (`illustration_confirmed: true`) may the job remap exact palette colors within the mask, or add `inset: {"source_rect":[...],"target_rect":[...]}`. A detail inset magnifies existing pixels at fixed aspect, not new scientific detail; allocate unobstructed space inside the editing mask. Optional author-supplied `apparatus_bbox` produces margin/occupancy measurements and protects the apparatus from inset placement. For experimental intensity images do not use recoloring.
- 3D reconstruction is a different renderer and requires confirmed geometry; no automatic fallback from a failed preserve edit.

**Text/layout.** Every label carries integer `id`, `component` (stable identity), `en`, `zh`, and for callouts `anchor:[x,y]` plus optional `side`. Use `language: en|zh|bilingual`. `layout: two_rows` uses the chosen legend rectangle and two continuous left-aligned rows (not a grid); `columns` accepts a column count; `direct` uses editable text alongside source anchors; `numbered` pairs editable side leaders/numbers with a multicolumn legend. Specify `callout_rect` separately from `legend_rect`. Size, text, configured ink, line ink and line width are independent of the source. Preserve Unicode units, subscripts and Greek symbols (e.g. CO₂, ΔT, µm); the chosen font must really contain the characters. For CJK, point `style.font` at a licensed local font if automatic detection fails; `style.font_index` selects a TTC face. Fonts are not copied or redistributed. When switching SVG editors ensure the same font is installed.

**Checks and files.** At most three font-size attempts, down to `style.minimum_font_size`; crossing leaders, clipped labels, missing glyphs or writes outside the mask fail the operation instead of producing an apparently finished final. Supply a new output directory. PNG is rendered offline with Pillow/FreeType; the independent editable SVG stores vector text/lines and an embedded raster apparatus. PNG anti-aliasing can differ from an external SVG renderer; protected **decoded RGBA** pixels in the delivered PNG are checked, not the compressed PNG bitstream. `annotations.svg` has only the editable groups. `edit-mask.png`, reproducible `job.json` + inputs, `edit-check.json`, and `check.md` are local. A missing clean base is identified for manual review; do not publish it as a repaired scientific figure.

A source with EXIF rotation, animated frames, 16-bit intensities, or unsupported color model must first be converted explicitly into an independently reviewed 8-bit display illustration; never overwrite the scientific master.
