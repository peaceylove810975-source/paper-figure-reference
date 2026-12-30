"""Data-only checkpoints for local jobs. No stored code, commands or paths."""
from pathlib import Path
from tempfile import TemporaryDirectory
from studio_geometry import canonical,sha,keys
from studio import read_blueprint
from figure_bundle import member,digest


def record(job,args):
    return dict(format="studio-resume-1",blueprint_sha256=sha(canonical(job)),draft=bool(args.draft),
                model_required=bool(args.model_required),no_blender=bool(args.no_blender))


def checkpoint(folder,job,args,paused=None):
    from figure import save
    from figure_auto import save_auto
    dest=Path(folder).absolute()
    if dest.exists() or dest.is_symlink():
        raise ValueError("检查点需使用新的独立目录")
    dest.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix=".resume-",dir=dest.parent) as d:
        stage=Path(d)/"pending"
        stage.mkdir()
        save(stage/"blueprint.json",job)
        save(stage/"resume.json",record(job,args))
        info=None
        if paused is not None:
            info=save_auto(stage,dict(status="resources_busy",route="prepare_blueprint",
                resume_job="blueprint.json",mesh=False,png=False,model=False,reason=paused,
                note="已保留输入，尚未完成出图和交付核查。资源恢复后用 auto --resume 此目录，传入同一原图并指定新的 --outdir。"))
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(dest)
        stage.rename(dest)
    return dict(info,outdir=str(dest)) if info else None


def restore(folder,args):
    folder=Path(folder).resolve(strict=True)
    if any((folder/n).is_symlink() for n in ("blueprint.json","resume.json")):
        raise ValueError("检查点不得包含链接文件")
    job=read_blueprint(member(folder,"blueprint.json"))
    state=read_blueprint(member(folder,"resume.json"))
    keys(state,"format blueprint_sha256 draft model_required no_blender","resume")
    if (state.get("format")!="studio-resume-1" or state.get("blueprint_sha256")!=sha(canonical(job))
        or not all(type(state.get(k))==bool for k in ("draft","model_required","no_blender"))):
        raise ValueError("检查点格式无效或蓝图已发生变化。若需修改蓝图，请另存后使用 --job")
    if args.draft and not state["draft"]:
        raise ValueError("恢复正式任务时不能改为草图")
    args.draft=state["draft"]
    args.model_required=state["model_required"] or args.model_required
    args.no_blender=args.no_blender or (state["no_blender"] and not args.blender)
    if args.model_required and args.no_blender:
        raise ValueError("要求 .blend 文件时不能禁用 Blender")
    return job


def guard(draft,*,blender=False):
    from figure import windows_memory
    mem=windows_memory() or {}
    # Protect headroom for the OS and other clients. Do not require a
    # particular amount of free physical RAM when commit is sufficient.
    commit=mem.get("commit_available_mib")
    minimum=(1536 if draft else 2560) if blender else 420 if draft else 820
    if commit is not None and commit<minimum:
        name="Blender" if blender else "草图" if draft else "正式绘图"
        raise MemoryError(f"{name}启动前可用提交额度仅 {commit} MiB，低于本次预留值 {minimum} MiB")
    return mem
