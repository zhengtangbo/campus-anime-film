"""Package a rendered campus film into shot clips and an independent audio track."""

import argparse
from contextlib import redirect_stdout
from fractions import Fraction
from inspect import signature
from itertools import accumulate
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid


MICROSECONDS = 1_000_000
WINDOWS_DEVICE = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.I)


def load_backend(override, backend):
    roots = (override,) if override else (
        os.environ.get("JY_SKILL_ROOT"),
        Path(__file__).resolve().parents[2] / "jianying-editor",
        Path.home() / ".codex" / "skills" / "jianying-editor",
        Path.cwd() / ".agents" / "skills" / "jianying-editor",
        Path.cwd() / ".agent" / "skills" / "jianying-editor",
        Path.cwd() / ".claude" / "skills" / "jianying-editor",
        Path.cwd() / "skills" / "jianying-editor",
    )
    if backend != "native":
        for root in roots:
            if not root:
                continue
            scripts = Path(root).resolve() / "scripts"
            if not (scripts / "jy_wrapper.py").is_file():
                continue
            previous_path = sys.path.copy()
            sys.path[:0] = [str(scripts), str(scripts / "vendor")]
            try:
                import pyJianYingDraft as native
                from jy_wrapper import JyProject, get_default_drafts_root

                if "script_instance" not in signature(JyProject).parameters:
                    raise ImportError("JyProject 缺少 script_instance 接口")
            except ImportError as error:
                sys.path[:] = previous_path
                if override or backend == "editor":
                    raise RuntimeError(f"无法加载指定的 jianying-editor：{error}") from error
                print(f"jianying-editor 无法加载，继续用随包草稿后端：{error}", file=sys.stderr)
                break
            return native, JyProject, get_default_drafts_root, "editor"
        if override or backend == "editor":
            raise RuntimeError("找不到 jianying-editor。请设置 JY_SKILL_ROOT 或 --editor-root。")

    sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
    import campus_jianying_native as native

    return native, None, None, "native"


def resolve_draft_root(override, editor_default):
    if override is not None:
        return override.expanduser().resolve()

    candidates = []
    if editor_default is not None:
        candidates.append(Path(editor_default()))
    if sys.platform == "win32":
        subpath = Path("JianyingPro") / "User Data" / "Projects" / "com.lveditor.draft"
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            candidates.append(Path(local_app_data) / subpath)
        candidates.append(Path.home() / "AppData" / "Local" / subpath)
    elif sys.platform == "darwin":
        candidates.append(Path.home() / "Movies" / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft")

    for candidate in candidates:
        if candidate.is_dir():
            return candidate.resolve()
    raise FileNotFoundError("未检测到剪映本地草稿目录。先运行剪映完成初始化，或用 --draft-root 指定草稿输出目录。")


def load_manifest(path):
    film = json.loads(path.read_text(encoding="utf-8-sig"))
    for key in ("width", "height", "fps", "totalFrames"):
        if type(film.get(key)) is not int or film[key] < 1:
            raise ValueError(f"项目的 {key} 必须为正整数。")
    shots = film.get("shots")
    if not isinstance(shots, list) or not shots:
        raise ValueError("项目至少需要一镜。")
    for shot in shots:
        if not isinstance(shot, dict) or not re.fullmatch(r"[A-Za-z0-9_-]+", str(shot.get("id", ""))):
            raise ValueError("shot.id 只能包含字母、数字、下划线和连字符。")
        if type(shot.get("frames")) is not int or shot["frames"] < 1:
            raise ValueError(f"镜头 {shot['id']} 的帧数必须为正整数。")
    if sum(shot["frames"] for shot in shots) != film["totalFrames"]:
        raise ValueError("镜头帧数之和与 totalFrames 不一致。")
    return film


def probe(path):
    options = (
        "stream=codec_type,width,height,avg_frame_rate,nb_frames,"
        "start_time,duration,duration_ts,time_base"
    )
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", options, "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(result.stdout)["streams"]


def verify_picture(path, width, height, fps, frames):
    streams = probe(path)
    if len(streams) != 1 or streams[0]["codec_type"] != "video":
        raise ValueError(f"需要只有视频轨的 MP4 文件：{path}")
    video = streams[0]
    actual = (
        video["width"], video["height"], Fraction(video["avg_frame_rate"]),
        int(video.get("nb_frames", "0")),
    )
    if actual != (width, height, fps, frames):
        raise ValueError(f"{path.name} 的画幅、帧率或帧数与计划不符：{actual}")


def audio_duration(path):
    streams = probe(path)
    if len(streams) != 1 or streams[0]["codec_type"] != "audio":
        raise ValueError("--audio 需要只有一条音频轨的独立文件。")
    stream = streams[0]
    duration = Fraction(stream["duration_ts"]) * Fraction(stream["time_base"])
    duration_us = round(duration * MICROSECONDS)
    if duration_us <= 0:
        raise ValueError("独立音频时长必须大于零。")
    return duration_us


def split_picture(picture, media_dir, film):
    fps = film["fps"]
    boundaries = list(accumulate(shot["frames"] for shot in film["shots"]))[:-1]
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-n",
        "-threads", "2", "-i", str(picture), "-map", "0:v:0", "-an", "-c:v", "libx264",
        "-preset", "fast", "-crf", "14", "-threads", "4", "-pix_fmt", "yuv420p", "-bf", "0",
    ]
    if boundaries:
        command += [
            "-force_key_frames", ",".join(f"{frame / fps:.9f}" for frame in boundaries),
            "-f", "segment", "-segment_format", "mp4",
            "-segment_format_options", "movflags=+faststart",
            "-segment_frames", ",".join(map(str, boundaries)),
            "-reset_timestamps", "1", "-segment_start_number", "1",
        ]
        output = media_dir / "%03d.mp4"
    else:
        command += ["-movflags", "+faststart"]
        output = media_dir / "001.mp4"
    subprocess.run([*command, str(output)], check=True)

    clips = []
    for index, shot in enumerate(film["shots"], 1):
        split = media_dir / f"{index:03d}.mp4"
        verify_picture(split, film["width"], film["height"], fps, shot["frames"])
        renamed = media_dir / f"{index:03d}_{shot['id'][:64]}.mp4"
        split.rename(renamed)
        clips.append(renamed)
    return clips


def draft_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]|\.\.', "_", name.strip().strip("."))
    name = re.sub(r"\s+", " ", name).strip()[:100].rstrip(". ")
    if not name:
        raise ValueError("请输入可用的剪映草稿名。")
    return f"_{name}" if WINDOWS_DEVICE.match(name) else name


def write_metadata(folder, final, film, timeranges, expected_audio):
    info = folder / "draft_info.json"
    data = json.loads(info.read_text(encoding="utf-8"))
    total_us = timeranges[-1][0] + timeranges[-1][1]
    canvas = data["canvas_config"]
    if (canvas["width"], canvas["height"], data["fps"], data["duration"]) != (
        film["width"], film["height"], film["fps"], total_us,
    ):
        raise RuntimeError("剪映草稿画幅、帧率或时长与计划不符。")

    video, audio = data["tracks"]
    expected = {"video": timeranges, "audio": [(0, expected_audio)]}
    for track in (video, audio):
        times = [seg["target_timerange"] for seg in track["segments"]]
        if [(item["start"], item["duration"]) for item in times] != expected[track["type"]]:
            raise RuntimeError("剪映草稿轨道起点和片段边界与计划不符。")
    if video["type"] != "video" or audio["type"] != "audio" or audio["segments"][0]["volume"] != 1:
        raise RuntimeError("剪映草稿的素材轨道或原声音量与计划不符。")

    media = data["materials"]
    for group in ("videos", "audios"):
        for item in media[group]:
            staged = Path(item["path"]).resolve(strict=True)
            relative = staged.relative_to(folder.resolve(strict=True))
            item["path"] = (final / relative).as_posix()

    identity = str(uuid.uuid4()).upper()
    data.update(id=identity, name=final.name)
    content = json.dumps(data, ensure_ascii=False, indent=2)
    info.write_text(content, encoding="utf-8")
    (folder / "draft_content.json").write_text(content, encoding="utf-8")

    meta_path = folder / "draft_meta_info.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    now = time.time_ns() // 1000
    meta.update(
        draft_id=identity, draft_name=final.name,
        draft_fold_path=final.as_posix(), draft_root_path=final.parent.as_posix(),
        tm_draft_create=now, tm_draft_modified=now, tm_duration=total_us,
        draft_cover="draft_cover.jpg",
    )
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def assemble(args):
    film = load_manifest(args.project)
    width, height, fps, frames = (film[key] for key in ("width", "height", "fps", "totalFrames"))
    picture = args.picture.resolve(strict=True)
    audio = args.audio.resolve(strict=True)
    verify_picture(picture, width, height, fps, frames)
    audio_us = audio_duration(audio)
    native, project_class, editor_default, backend = load_backend(args.editor_root, args.draft_backend)
    root = resolve_draft_root(args.draft_root, editor_default)
    root.mkdir(parents=True, exist_ok=True)
    name = draft_name(args.name)
    final = root / name
    if final.exists() or final.is_symlink():
        final = root / f"{name} {uuid.uuid4().hex[:8]}"

    frame_ends = list(accumulate(shot["frames"] for shot in film["shots"]))
    frame_edges = [0, *[round(Fraction(frame * MICROSECONDS, fps)) for frame in frame_ends]]
    ranges = [(start, end - start) for start, end in zip(frame_edges, frame_edges[1:])]
    usable_audio = min(audio_us, frame_edges[-1])
    video_track, audio_track = "校园动画镜头", "独立原声"

    with tempfile.TemporaryDirectory(prefix=".campus-draft-", dir=root) as staging:
        folder = Path(staging) / final.name
        script = native.DraftFolder(staging).create_draft(final.name, width, height, fps)
        media_dir = folder / "materials"
        media_dir.mkdir()
        clips = split_picture(picture, media_dir, film)

        script.add_track(native.TrackType.video, video_track)
        for clip, (start, duration) in zip(clips, ranges):
            material = native.VideoMaterial(str(clip))
            # With confirmed frame counts, round from the timeline instead of MediaInfo's millisecs.
            material.duration = duration
            script.add_segment(native.VideoSegment(
                material, native.trange(start, duration),
                source_timerange=native.trange(0, duration), volume=0,
            ), video_track)

        audio_copy = media_dir / f"原声{audio.suffix.lower()}"
        shutil.copyfile(audio, audio_copy)
        audio_material = native.AudioMaterial(str(audio_copy), audio.stem)
        audio_material.duration = audio_us
        script.add_track(native.TrackType.audio, audio_track)
        script.add_segment(native.AudioSegment(
            audio_material, native.trange(0, usable_audio),
            source_timerange=native.trange(0, usable_audio), volume=1,
        ), audio_track)
        if project_class is None:
            script.save()
        else:
            project_class(final.name, drafts_root=staging, overwrite=False, script_instance=script).save()

        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-n",
            "-ss", str(min(1.0, (frames - 1) / fps)), "-i", str(picture), "-frames:v", "1",
            "-vf", "scale='min(700,iw)':-2", "-update", "1", str(folder / "draft_cover.jpg"),
        ], check=True)
        write_metadata(folder, final, film, ranges, usable_audio)
        if folder.resolve().parent != Path(staging).resolve() or final.parent.resolve() != root:
            raise ValueError("草稿发布路径超出指定目录。")
        folder.rename(final)

    return {
        "draft": str(final), "name": final.name, "width": width, "height": height, "fps": fps,
        "frames": frames, "shot_count": len(ranges), "duration_us": frame_edges[-1],
        "audio_duration_us": usable_audio, "draft_backend": backend,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--picture", type=Path, required=True, help="Silent, full-length Remotion MP4.")
    parser.add_argument("--project", type=Path, required=True, help="Validated Remotion project JSON.")
    parser.add_argument("--audio", type=Path, required=True, help="Standalone soundtrack retained byte-for-byte.")
    parser.add_argument("--name", required=True, help="Name of the new Jianying draft.")
    parser.add_argument("--draft-root", "--drafts-root", type=Path, help="Override Jianying's draft root.")
    parser.add_argument("--editor-root", type=Path, help="Override installed jianying-editor skill path.")
    parser.add_argument("--draft-backend", choices=("auto", "editor", "native"), default="auto",
                        help="Use an existing editor wrapper first, or select the bundled offline draft writer.")
    args = parser.parse_args()
    if args.draft_backend == "native" and args.editor_root is not None:
        parser.error("--draft-backend native cannot be combined with --editor-root")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    with redirect_stdout(sys.stderr):
        result = assemble(args)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
