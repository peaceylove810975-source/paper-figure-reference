"""Read-only physical-size estimates for verified studio bundles.

The compositor uses user units for text and strokes. The PNG canvas
does not increase the information in a magnified embedded crop.
"""

import math
from pathlib import Path

from figure_bundle import member, read, svg_tree
from figure_overlay import check


def add_cli(sub):
    cli = sub.add_parser("print-size", help="按最终版宽换算蓝图成图中的字号、引线和有效 PPI")
    cli.add_argument("--bundle", type=Path, required=True, help="本技能生成的完整蓝图出图目录")
    cli.add_argument("--width-mm", type=float, nargs="+", required=True, help="一个或多个实际排版宽度，单位 mm")
    cli.add_argument("--min-font-pt", type=float, help="自定最小字号，含编号和图例，单位 pt")
    cli.add_argument("--min-line-pt", type=float, help="自定最细引线宽度，单位 pt")
    cli.add_argument("--min-ppi", type=float, help="自定最低有效 PPI，包含放大图")
    cli.add_argument("--try-columns", action="store_true", help="只读试排一至四列底栏，比较同一模型在不同版宽下的测量值")
    cli.add_argument("--strict", action="store_true", help="未达任一指定门槛或仍为草图时返回 2")


def positive(value, field):
    check(type(value) in (float, int) and math.isfinite(value) and .0001 <= value <= 1000000,
          field+" 需要有效正数（0.0001 至 1000000）")
    return value


def sizes(root):
    """Recover geometry from the actual SVG, including numeric badges."""
    px, py = (positive(float(root.get(k)), k) for k in ("width", "height"))
    _, _, vw, vh = map(float, root.get("viewBox").split())
    # SVG defaults to xMidYMid meet, even for a rounded integer PNG canvas.
    fit = min(px / positive(vw, "viewBox"), py / positive(vh, "viewBox"))
    fonts = {}
    strokes = []
    detail_zoom = None

    def collect(item, key):
        nonlocal detail_zoom
        tag = item.tag.rsplit("}", 1)[-1]
        ident = item.get("id", "")
        if ident in ("detail", "legend"):
            key = ident
        if tag == "text":
            fonts.setdefault(key, []).append(float(item.get("font-size")))
        elif tag == "svg" and item is not root:
            # The only nested viewport is the magnified detail. One model
            # pixel represents one user unit in the outer SVG.
            _, _, w, h = map(float, item.get("viewBox").split())
            detail_zoom = min(float(item.get("width")) / positive(w, "crop"),
                              float(item.get("height")) / positive(h, "crop"))
        elif tag == "g" and ident.startswith("callout-"):
            # Exclude detail corners. White halos are wider than the leader.
            strokes.extend(float(a.get("stroke-width")) for a in item
                           if a.tag.endswith("}polyline"))
        for child in item:
            collect(child, key)

    collect(root, "labels")
    return dict(width_px=px, height_px=py, fit=fit, detail_zoom=detail_zoom,
                fonts={k: min(v) for k, v in fonts.items()}, line=min(strokes, default=None))


def evaluate(metrics, widths, limits, draft):
    """Compute each lower bound for type/line and upper bound for imagery."""
    check(0 < len(widths) <= 64, "请给出 1 至 64 个宽度")
    for mm in widths:
        positive(mm, "--width-mm")
    check(set(limits) <= {"font_pt", "line_pt", "ppi"}, "未知的排版门槛")
    for name, value in limits.items():
        positive(value, name)
    px = metrics["width_px"]
    fit = metrics["fit"]
    pt_per_unit_per_mm = 72 / 25.4 * fit / px
    fonts = {k: v * pt_per_unit_per_mm for k, v in metrics["fonts"].items()}
    line = metrics["line"]
    rates = dict(font_pt=min(fonts.values(), default=None),
                 line_pt=line * pt_per_unit_per_mm if line is not None else None)
    # Constants in PPI * mm. Limit each raster by its own native resolution.
    pixels = dict(png=px * 25.4, model=px * 25.4 / fit)
    if metrics["detail_zoom"] is not None:
        pixels["detail"] = pixels["model"] / metrics["detail_zoom"]
    raster = min(pixels.values())
    missing = [k for k in rates if k in limits and rates[k] is None]
    lower = max((limits[k] / v for k, v in rates.items() if k in limits and v), default=0)
    upper = raster / limits["ppi"] if "ppi" in limits else None
    def ge(a, b):
        return a >= b or math.isclose(a, b, rel_tol=1e-10)
    def rounded(x):
        return None if x is None else round(x, 4)
    feasible = not missing and (upper is None or ge(upper, lower))
    rows = []
    for mm in widths:
        measures = {k: v * mm if v is not None else None for k, v in rates.items()}
        measures["ppi"] = raster / mm
        below = [k for k, t in limits.items() if measures[k] is not None and not ge(measures[k], t)]
        rows.append(dict(width_mm=mm, height_mm=rounded(mm * metrics["height_px"] / px),
                         font_pt=rounded(measures["font_pt"]), line_pt=rounded(measures["line_pt"]),
                         min_font_by_group_pt={k: rounded(v * mm) for k, v in fonts.items()},
                         native_ppi={k: rounded(v / mm) for k, v in pixels.items()},
                         effective_ppi=rounded(measures["ppi"]), below=below))
    status = ("review" if draft or missing or any(r["below"] for r in rows)
              else "within_limits" if limits else "measured")
    result = dict(status=status, draft=draft, limits=limits, missing=missing, measurements=rows,
                  note="仅测量未裁切、等比例排版时的标称字号和引线。有效 PPI 取主图 PNG、模型与可选局部图的最低值。"
                       "印刷效果、最细结构和文字可读性仍需按最终版宽目检。")
    if limits:
        result["width_range_mm"] = dict(minimum=rounded(lower) if lower else None,
                                        maximum=rounded(upper), feasible=feasible)
    if draft:
        result["warning"] = "草图只供排版预估，正式图需重测。"
    if missing:
        result["missing_note"] = "没有相应的矢量文字或引线，无法核对指定门槛。"
    elif not feasible:
        result["advice"] = "仅调整版宽无法同时满足这些门槛。请重新排版、缩小局部放大倍数或拆图。"
    return result


def columns(folder, widths, limits):
    """Estimate optional layouts from the verified visibility pass, without changing any file."""
    from dataclasses import replace
    from xml.etree.ElementTree import fromstring
    from PIL import Image
    from studio import compile_scene, read_blueprint
    from studio_layout import compose

    q = read(folder, "quality.json")
    job = read_blueprint(member(folder, "blueprint.json"))
    view = q["viewport"]
    labels = q["layout"]["labels"]
    if not view.get("studio_version") or "detail" in job or not labels or not all(
            r.get("number") is not None for r in labels):
        return {"skipped": "试排要求 3.1 蓝图，每个标签已有编号且不带局部放大框。"}
    scene = compile_scene(job)
    def pins(rows):
        return {r["number"]: (r["id"], r["x"], r["y"], r["text"]) for r in rows}

    expected = pins(labels)
    values = []
    with Image.open(member(folder, "parts.png")) as mask:
        for count in range(1, min(4, len(labels)) + 1):
            opt = dict(job.get("legend", {}), columns=count)
            opt.pop("positions", None)
            alt = replace(scene, job=dict(job, legend=opt))
            try:
                # No model pixels need to be copied for this measurement.
                svg, layout = compose(alt, mask, view, b"")
                check(pins(layout["labels"]) == expected, "标注目标、内容或落点变化")
                check(not layout["crossings"], "试排出现交叉引线")
                proposal = evaluate(sizes(fromstring(svg)), widths, limits, q["draft"])
                rows = [{k: r[k] for k in ("width_mm", "height_mm", "font_pt", "line_pt", "effective_ppi", "below")}
                        for r in proposal["measurements"]]
                near = len(layout.get("near_markers", []))
                values.append(dict(columns=count, measurements=rows, near_markers=near,
                                   status="review" if near else proposal["status"]))
            except ValueError as e:
                values.append(dict(columns=count, status="unavailable", reason=str(e)))
    return dict(candidates=values,
                note="仅估算各列数。经用户允许后，在蓝图副本的 legend 内删除 positions、设置 columns，"
                     "保留其他配置，另行出图检查。原图与现有交付未改动。")


def measure(args):
    from studio import verify
    folder = args.bundle.resolve(strict=True)
    want = dict(font_pt=args.min_font_pt, line_pt=args.min_line_pt, ppi=args.min_ppi)
    limits = {k: v for k, v in want.items() if v is not None}
    check(limits or not args.strict, "--strict 需要至少一个排版门槛")
    check((folder / "blueprint.json").is_file() and (folder / "quality.json").is_file(),
          "print-size 仅适用于包含 blueprint.json 和 quality.json 的蓝图成图")
    verified = verify(folder)
    check(verified.get("automatic") == "pass", "请先处理蓝图成图核查问题")
    metrics = sizes(svg_tree(member(folder, "figure.svg")))
    result = evaluate(metrics, args.width_mm, limits, verified["metrics"]["draft"])
    if args.try_columns:
        result["alternatives"] = columns(folder, args.width_mm, limits)
    return result
