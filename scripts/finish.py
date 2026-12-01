"""Export and verify a campus film with reference AAC or a finished sound mix."""

import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
from math import lcm
from pathlib import Path
import re
import subprocess
import tempfile


STREAM_FIELDS = (
    "index,codec_type,codec_name,profile,width,height,sample_aspect_ratio,"
    "avg_frame_rate,r_frame_rate,time_base,start_pts,duration_ts,duration,"
    "nb_frames,sample_rate,channels,channel_layout,extradata_hash"
)
OUTPUT_TYPES = {"output": ".mp4", "report": ".json", "extract_audio": ".m4a"}


def run(*args):
    result = subprocess.run(
        [str(arg) for arg in args], capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=False,
    )
    if result.returncode != 0:
        raise ValueError(f"{args[0]}: {result.stderr.strip()}")
    return result.stdout


def probe(path, *options):
    return json.loads(run("ffprobe", "-v", "error", *options, "-of", "json", path))


def stream_summary(path):
    return probe(
        path, "-show_streams", "-show_data_hash", "sha256",
        "-show_entries", f"format=duration:stream={STREAM_FIELDS}:stream_side_data=rotation",
    )


def stream_by_type(summary, kind):
    streams = [stream for stream in summary["streams"] if stream["codec_type"] == kind]
    if len(streams) != 1:
        raise ValueError(f"Expected exactly one {kind} stream, found {len(streams)}.")
    return streams[0]


def time_value(stream, field):
    return int(stream[field]) * Fraction(stream["time_base"])


def video_timeline(path, stream):
    data = probe(
        path, "-select_streams", "v:0", "-show_frames",
        "-show_entries", "frame=best_effort_timestamp",
    )
    fps = Fraction(stream["avg_frame_rate"])
    if fps <= 0:
        raise ValueError(f"No usable average video frame rate in {path}.")
    pts = [int(frame["best_effort_timestamp"]) for frame in data.get("frames", [])]
    if not pts:
        raise ValueError(f"No decodable frames in {path}.")

    start = time_value(stream, "start_pts")
    duration = time_value(stream, "duration_ts")
    tick = Fraction(stream["time_base"])
    for index, timestamp in enumerate(pts):
        expected = start + index / fps
        if abs(timestamp * tick - expected) > tick / 2:
            raise ValueError(f"Frame {index} is off the {fps} fps presentation grid in {path}.")
    if abs(duration - len(pts) / fps) > tick:
        raise ValueError(f"Video duration does not span all frames at {fps} fps in {path}.")

    width, height = stream["width"], stream["height"]
    sar_value = stream.get("sample_aspect_ratio", "1:1")
    sar = Fraction(sar_value.replace(":", "/")) if sar_value not in {"N/A", "0:1"} else Fraction(1)
    rotation = next(
        (round(float(item["rotation"])) % 360 for item in stream.get("side_data_list", [])
         if "rotation" in item), 0,
    )
    if rotation % 90:
        raise ValueError(f"Unsupported display rotation ({rotation} degrees) in {path}.")
    aspect = Fraction(width, height) * sar
    if rotation in {90, 270}:
        aspect = 1 / aspect
    return {
        "width": width,
        "height": height,
        "sample_aspect_ratio": str(sar),
        "display_rotation_degrees": rotation,
        "display_aspect_ratio": str(aspect),
        "fps": str(fps),
        "frame_count_decoded": len(pts),
        "start_seconds_exact": str(start),
        "duration_seconds_exact": str(duration),
        "duration_seconds": float(duration),
    }


def audio_packets(path, stream):
    data = probe(
        path, "-select_streams", "a:0", "-show_packets", "-show_data_hash", "sha256",
        "-show_entries",
        "packet=pts,dts,duration,size,flags,data_hash:"
        "packet_side_data=side_data_type,skip_samples,discard_padding",
    )
    packets = data.get("packets", [])
    if not packets:
        raise ValueError(f"No audio packets in {path}.")
    tick = Fraction(stream["time_base"])
    signatures = []
    chain = hashlib.sha256()
    for packet in packets:
        digest = packet["data_hash"].split(":", 1)[1]
        chain.update(bytes.fromhex(digest))
        signatures.append((
            int(packet["pts"]) * tick,
            int(packet["dts"]) * tick,
            int(packet["duration"]) * tick,
            int(packet["size"]),
            packet["flags"],
            packet.get("side_data_list", []),
            digest,
        ))
    return signatures, {
        "packet_count": len(packets),
        "ordered_packet_sha256_chain": chain.hexdigest(),
        "start_seconds_exact": str(time_value(stream, "start_pts")),
        "duration_seconds_exact": str(time_value(stream, "duration_ts")),
        "duration_seconds": float(time_value(stream, "duration_ts")),
    }


def verify_audio(source_stream, source_packets, path, delivered_stream):
    for field in ("codec_name", "sample_rate", "channels", "extradata_hash"):
        if delivered_stream.get(field) != source_stream.get(field):
            raise ValueError(f"Audio {field} changed during stream copy to {path}.")
    for field in ("start_pts", "duration_ts"):
        if time_value(delivered_stream, field) != time_value(source_stream, field):
            raise ValueError(f"Audio {field} changed during stream copy to {path}.")
    signatures, summary = audio_packets(path, delivered_stream)
    if len(signatures) != len(source_packets):
        raise ValueError(f"Audio packet count changed during stream copy to {path}.")
    for index, (source, delivered) in enumerate(zip(source_packets, signatures)):
        if source != delivered:
            raise ValueError(f"Audio packet #{index} differs in hash or timing in {path}.")
    return summary


def stream_copy(inputs, mappings, destination):
    input_args = [arg for path in inputs for arg in ("-i", path)]
    map_args = [arg for stream in mappings for arg in ("-map", stream)]
    run(
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-n", "-copyts",
        *input_args, *map_args, "-map_metadata", "-1", "-map_chapters", "-1", "-c", "copy",
        "-movflags", "+faststart", "-avoid_negative_ts", "disabled", destination,
    )


def mixed_audio_summary(path, picture):
    media = stream_summary(path)
    audio = stream_by_type(media, "audio")
    if len(media["streams"]) != 1 or path.suffix.lower() != ".wav" or not audio["codec_name"].startswith("pcm_"):
        raise ValueError("--mixed-audio expects a standalone PCM WAV.")
    if (audio.get("sample_rate"), audio.get("channels")) != ("48000", 2):
        raise ValueError("The mixed WAV must be 48 kHz stereo.")
    mix_start = time_value(audio, "start_pts") if "start_pts" in audio else 0
    if Fraction(picture["start_seconds_exact"]) or mix_start:
        raise ValueError("The silent picture and mixed WAV must start at zero.")
    samples = round(Fraction(picture["duration_seconds_exact"]) * 48000)
    duration = Fraction(samples, 48000)
    if time_value(audio, "duration_ts") != duration:
        raise ValueError(f"Mixed WAV length must be {samples} samples at 48 kHz.")
    return media, duration


def mux_mix(picture, mixed, destination, video_stream):
    timescale = lcm(48000, Fraction(video_stream["time_base"]).denominator)
    run(
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-n",
        "-i", picture, "-i", mixed, "-map", "0:v:0", "-map", "1:a:0",
        "-map_metadata", "-1", "-map_chapters", "-1", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
        "-movie_timescale", timescale, "-movflags", "+faststart", destination,
    )


def outputs_for(args, inputs):
    selected = vars(args)
    paths = {
        name: selected[name].resolve()
        for name in OUTPUT_TYPES
        if selected[name] is not None
    }
    if "report" not in paths:
        paths["report"] = paths["output"].with_suffix(".verification.json")
    if len(set(paths.values())) != len(paths) or set(paths.values()).intersection(inputs):
        raise ValueError("Input and output paths must be distinct.")
    for name, path in paths.items():
        if path.suffix.lower() != OUTPUT_TYPES[name]:
            raise ValueError(f"{name} path must end with {OUTPUT_TYPES[name]}: {path}")
        if path.exists() and (not args.overwrite or not path.is_file()):
            raise ValueError(f"Output already exists: {path}")
    return paths


def finish(args):
    reference, picture = args.reference.resolve(strict=True), args.picture.resolve(strict=True)
    mixed = getattr(args, "mixed_audio", None)
    inputs = {reference, picture}
    if mixed is not None:
        mixed = mixed.resolve(strict=True)
        inputs.add(mixed)
    if not all(path.is_file() for path in inputs):
        raise ValueError("All input paths must be files.")
    paths = outputs_for(args, inputs)
    source_media, picture_media = stream_summary(reference), stream_summary(picture)
    source_video = video_timeline(reference, stream_by_type(source_media, "video"))
    picture_stream = stream_by_type(picture_media, "video")
    if any(stream["codec_type"] == "audio" for stream in picture_media["streams"]):
        raise ValueError("Picture input must have no audio stream.")
    picture_video = video_timeline(picture, picture_stream)
    expected_picture = {
        "fps": str(Fraction(source_video["fps"]) * args.fps_multiplier),
        "frame_count_decoded": source_video["frame_count_decoded"] * args.fps_multiplier,
        "start_seconds_exact": source_video["start_seconds_exact"],
        "duration_seconds_exact": source_video["duration_seconds_exact"],
        "display_aspect_ratio": source_video["display_aspect_ratio"],
    }
    for field, expected in expected_picture.items():
        if picture_video[field] != expected:
            raise ValueError(f"Picture {field} is {picture_video[field]}, expected {expected}.")
    if args.size and (picture_video["width"], picture_video["height"]) != args.size:
        raise ValueError(f"Picture coded size is {picture_video['width']}x{picture_video['height']}.")

    reference_audio = {}
    if mixed is None or "extract_audio" in paths:
        source_audio = stream_by_type(source_media, "audio")
        if source_audio["codec_name"] != "aac":
            raise ValueError("Copying or extracting the original needs an AAC reference audio stream.")
        source_packets, source_audio_verification = audio_packets(reference, source_audio)
        reference_audio["audio_packets"] = source_audio_verification
    if mixed is not None:
        mix_media, mix_duration = mixed_audio_summary(mixed, picture_video)

    with ExitStack() as stack:
        staged = {}
        for name, path in paths.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            directory = stack.enter_context(tempfile.TemporaryDirectory(prefix=".finish-", dir=path.parent))
            staged[name] = Path(directory, path.name)

        final = staged["output"]
        if mixed is None:
            stream_copy([picture, reference], ["0:v:0", "1:a:0"], final)
        else:
            mux_mix(picture, mixed, final, picture_stream)
        final_media = stream_summary(final)
        final_video = video_timeline(final, stream_by_type(final_media, "video"))
        if final_video != picture_video:
            raise ValueError("MP4 remux changed the verified picture timeline or geometry.")
        checks = {
            "requested_frame_rate_and_decoded_count_match": True,
            "reference_start_and_duration_match_exactly": True,
            "reference_display_aspect_ratio_matches": True,
            "picture_timeline_preserved_on_remux": True,
        }
        final_audio = stream_by_type(final_media, "audio")
        if mixed is None:
            final_audio_details = verify_audio(source_audio, source_packets, final, final_audio)
            checks["aac_configuration_packets_timestamps_and_trim_match"] = True
        else:
            if (final_audio["codec_name"], final_audio["sample_rate"], final_audio["channels"]) != ("aac", "48000", 2):
                raise ValueError("The final mix must be AAC at 48 kHz stereo.")
            if time_value(final_audio, "start_pts") or time_value(final_audio, "duration_ts") != mix_duration:
                raise ValueError("AAC mux did not preserve the mixed WAV's timeline.")
            _, final_audio_details = audio_packets(final, final_audio)
            checks["mixed_audio_duration_and_start_preserved"] = True
        run("ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-xerror", "-i", final,
            "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-")
        checks["complete_audio_and_video_decode"] = True
        if args.fps_multiplier == 1:
            checks["reference_frame_rate_and_decoded_count_match"] = True
        report = {
            "schema_version": 2,
            "verified_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "fps_multiplier": args.fps_multiplier,
            "reference": {
                "path": str(reference), **source_media, "video": source_video,
                **reference_audio,
            },
            "silent_picture": {
                "path": str(picture), **picture_media, "video": picture_video,
            },
            "output": {
                "path": str(paths["output"]), **final_media, "video": final_video,
                "audio_packets": final_audio_details,
            },
            "checks": checks,
        }
        if mixed is not None:
            report["mixed_audio"] = {"path": str(mixed), **mix_media, "duration_seconds_exact": str(mix_duration)}
        if "extract_audio" in staged:
            audio_only = staged["extract_audio"]
            stream_copy([reference], ["0:a:0"], audio_only)
            audio_only_media = stream_summary(audio_only)
            audio_only_verification = verify_audio(
                source_audio, source_packets, audio_only, stream_by_type(audio_only_media, "audio"),
            )
            report["extracted_audio"] = {
                "path": str(paths["extract_audio"]), **audio_only_media,
                "audio_packets": audio_only_verification,
            }

        staged["report"].write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        # Publish the report last so its presence signifies that both media files passed.
        for name in ("output", "extract_audio", "report"):
            if name in staged:
                if not args.overwrite and paths[name].exists():
                    raise ValueError(f"Output already exists: {paths[name]}")
                staged[name].replace(paths[name])
    return {"output": str(paths["output"]), "report": str(paths["report"]), **final_video}


def dimensions(value):
    match = re.fullmatch(r"([1-9]\d*)x([1-9]\d*)", value, flags=re.IGNORECASE)
    if not match:
        raise argparse.ArgumentTypeError("expected WIDTHxHEIGHT")
    return tuple(map(int, match.groups()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--picture", type=Path, required=True, help="Audio-free MP4")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, help="Defaults to the output with .verification.json suffix")
    parser.add_argument("--extract-audio", type=Path, help="Also write a verified .m4a for the editing timeline")
    parser.add_argument("--mixed-audio", type=Path, help="Use a frame-matched 48 kHz stereo PCM WAV for the MP4 audio")
    parser.add_argument("--size", type=dimensions, help="Optional exact output size, e.g. 1920x1080")
    parser.add_argument(
        "--fps-multiplier", type=int, choices=(1, 2), default=1,
        help="Expected picture fps and frame count relative to reference. 2 verifies 30→60 fps without changing duration or audio.",
    )
    parser.add_argument("--overwrite", action="store_true", help="Replace the specified outputs after verification")
    args = parser.parse_args()
    try:
        print(json.dumps(finish(args)))
    except (KeyError, ValueError, ArithmeticError, OSError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
