"""Recreate a checked local annotation or composition in a fresh directory.
Only the installed drawing modules are called. Bundle contents are data.
"""
import importlib.util
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from figure_bundle import digest, member, read, verify
from figure_compare import compare_png
from figure_overlay import check


def passed(folder):
    result = verify(folder)
    check(result["automatic"] == "pass", "目录复核失败，" + result.get("reason", "请核对原任务"))
    return result["metrics"]


def prepare_edit(folder, job, font):
    """Check all raster inputs, including the optional clean base and binary mask."""
    prior = read(folder, "edit-check.json")
    files = prior.get("files", {})
    required = {"job.json", "edit-mask.png", "figure.png", "figure.svg", "annotations.svg"}
    check(isinstance(files, dict) and required <= files.keys(),
          "缺少带文件摘要的完整改图验收记录，请先核对原任务并用新版 annotate 重新导出")
    for key in ("source", "clean_source", "mask"):
        if key not in job:
            continue
        rel = job[key]
        check(isinstance(rel, str) and re.fullmatch(r"inputs/" + key + r"(?:\.[a-z0-9]{1,12})?", rel),
              "只接受已导出目录 inputs 中的标准输入文件")
        actual = digest(member(folder, rel))
        expected = prior["source_sha256"] if key == "source" else files.get(rel)
        check(actual == expected, "输入摘要缺失或文件变化，请用原始任务重新导出 " + key)
    # Never dereference a font path from someone else's task.
    style = job.get("style", {})
    check(isinstance(style, dict), "原任务字体配置无效")
    if "font" in style:
        check(font is not None, "原任务指定过字体，请用 --font 提供当前本机核准的同款字体文件")
        check(font.is_file() and font.suffix.lower() in (".ttf", ".otf", ".ttc", ".otc"),
              "需要当前本机可读的字体文件")
        style["font"] = str(font.resolve(strict=True))
    else:
        check(font is None, "原任务使用自动字体，复现时请勿覆盖")
    return prior


def replay_blueprint(folder,target,reference,side_reference=None):
    """Recompile measured geometry offline. No command or external asset from the bundle."""
    from argparse import Namespace
    from studio import generate,read_blueprint
    before = passed(folder)
    check(before["mode"]=="blueprint","原目录不是已核验蓝图")
    prior = read(folder,"quality.json")
    plan = read_blueprint(member(folder,"blueprint.json"))
    args = Namespace(reference=reference,side_reference=side_reference,model_required=False,draft=before["draft"],blender=None,
                     no_blender=True,threads=None,replay_view=prior["viewport"])
    target.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=target.parent,prefix=".replay-") as temp:
        fresh = Path(temp)/"out"
        result = generate(args,fresh,plan)
        check(result.get("status")=="generated_pending_review","复现需要安装器的完整三项离线依赖")
        after = passed(fresh)
        check(all(after[k]==before[k] for k in ("triangles","parts","labels","relationships","draft")),
              "重建后的数量不一致，请核对原任务和版本")
        report = compare_png(member(folder,"figure.png"),fresh/"figure.png","local_bundle")
        check(report["reference"]["sha256"]==prior["files"]["figure.png"],"原图在复现时发生变化")
        matches = {name:prior["files"][name]==digest(fresh/name)
                   for name in ("model.glb","model.png","parts.png","figure.svg")}
        report.update(mode="blueprint",bundle_integrity="pass",visual_review="pending",
                      file_matches=matches,triangles=after["triangles"],draft=after["draft"],
                      original_blend=before["blend_reopened"],replay_blend=False)
        (fresh/"replay.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
        check(not target.is_symlink() and not target.exists(),"输出位置已被占用")
        fresh.rename(target)
    return report


def replay(bundle, outdir, font=None, reference=None, side_reference=None):
    """Re-run trusted local parameters and give an explicit pixel verdict, never overwrite."""
    folder = Path(bundle).resolve(strict=True)
    target = Path(outdir).resolve()
    check(not Path(outdir).is_symlink() and not target.exists() and folder not in target.parents,
          "请使用原任务目录之外的全新输出目录")
    if (folder/"blueprint.json").is_file():
        check(font is None,"蓝图复现使用随包字体")
        return replay_blueprint(folder,target,reference,side_reference)
    check(reference is None and side_reference is None,"--reference 只用于带原图标定的蓝图")
    job = read(folder, "job.json")
    check(isinstance(job, dict), "原任务格式无效")
    edit = (folder / "edit-check.json").is_file()
    check(edit or ("devices" in job and (folder / "check.json").is_file()),
          "仅支持已导出 PNG 的保真改图或设备组合目录")
    check(importlib.util.find_spec("PIL") is not None, "逐像素复现需要 Pillow")
    if edit:
        prior = prepare_edit(folder, job, font)
    else:
        check(font is None, "组合图请使用原来的随包字体")
        check(importlib.util.find_spec("resvg_py") is not None, "组合图逐像素复现需要 resvg-py")
        prior = read(folder, "check.json")
        check("figure.png" in prior.get("files", {}), "原组合任务只有 SVG，缺少 PNG 对照")
        check(prior.get("fallback_count") == 0 and all(a.get("source") == "prerender"
              for a in prior["assets"]), "复现仅支持原先就使用完整预渲染素材的组合任务")
    original = member(folder, "figure.png")
    before = passed(folder)
    check(before["mode"] == ("annotate" if edit else "compose"), "原任务类型不符")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent, prefix=".replay-") as temp:
        scratch = Path(temp)
        fresh = scratch / "out"
        if edit:
            from figure_edit import process
            (scratch / "inputs").mkdir()
            for key in ("source", "clean_source", "mask"):
                if key in job:
                    rel = job[key]
                    shutil.copyfile(member(folder, rel), scratch / rel)
                    expected = prior["source_sha256"] if key == "source" else prior["files"][rel]
                    check(digest(scratch / rel) == expected, "复现时输入发生变化")
            task = scratch / "job.json"
            task.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
            process(task, fresh)
        else:
            from figure_compose import compose
            compose(job, fresh)
        after = passed(fresh)
        if edit:
            check(after["outside_changed_pixels"] == 0 and
                  after["protected_pixels"] == before["protected_pixels"], "两次保护区不一致")
        else:
            check(after["fallback_count"] == 0, "复现时缺少原任务预渲染素材")
        report = compare_png(original, fresh / "figure.png", "local_bundle")
        check(report["reference"]["sha256"] == prior["files"]["figure.png"], "复现时上次成图发生变化")
        report.update(mode=after["mode"], bundle_integrity="pass", visual_review="pending")
        if edit:
            report.update(protected_pixels=after["protected_pixels"],
                          outside_changed_pixels=after["outside_changed_pixels"])
        else:
            report.update(devices=after["devices"], fallback_count=after["fallback_count"])
        (fresh / "replay.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                            encoding="utf-8")
        check(not target.is_symlink() and not target.exists(), "输出位置已被占用")
        fresh.rename(target)
    return report
