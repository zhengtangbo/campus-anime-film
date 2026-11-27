"""Generate an original timing reference without downloading any media."""

import argparse
from array import array
from fractions import Fraction
import json
from math import exp, sin, tau
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import wave


WIDTH, HEIGHT, FPS, FRAMES = 1280, 720, 30, 911
SAMPLE_RATE = 48_000
DURATION = Fraction(FRAMES, FPS)
SAMPLES = int(DURATION * SAMPLE_RATE)
BEAT = SAMPLE_RATE * 12 // 25
CHORDS = ((50, 57, 60, 64), (46, 53, 57, 60), (48, 55, 59, 62), (45, 52, 55, 60))
PHRASE = ((1, 12), (3, 12), (2, 12), (3, 0), (1, 12), (2, 12), (3, 12), (2, 0))


def run(*args):
    result = subprocess.run([str(arg) for arg in args], capture_output=True,
                            text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise ValueError(f"{args[0]}: {result.stderr.strip()}")
    return result.stdout


def beat_sound(pitch, length, gain, overtone, attack):
    period = tau * 440 * 2 ** ((pitch - 69) / 12) / SAMPLE_RATE
    fade_start = length * 0.76
    return array("f", (
        gain * (sin(n * period) + overtone * sin(n * period * 2))
        * min(1, n / attack) * exp(-3.0 * n / length)
        * min(1, (length - n) / (length - fade_start))
        for n in range(length)
    ))


def write_score(path):
    left = array("f", [0]) * SAMPLES
    right = array("f", [0]) * SAMPLES
    tones = {}

    def add(start, pitch, kind, pan):
        if (pitch, kind) not in tones:
            params = (int(BEAT * 1.45), 0.12, 0.24, 520) if kind == "lead" else (
                BEAT * 3, 0.105, 0.09, 3_000
            )
            tones[pitch, kind] = beat_sound(pitch, *params)
        sample = tones[pitch, kind]
        for i, value in enumerate(memoryview(sample)[:SAMPLES - start], start):
            left[i] += value * (1 - pan)
            right[i] += value * (1 + pan)

    for beat, start in enumerate(range(0, SAMPLES, BEAT)):
        chord = CHORDS[(beat // 8) % len(CHORDS)]
        offset, octave = PHRASE[beat % len(PHRASE)]
        add(start, chord[offset] + octave, "lead", 0.14 if beat % 2 else -0.14)
        if beat % 4 == 0:
            add(start, chord[0] - 12, "bass", 0)

    pcm = array("h")
    for index, (first, second) in enumerate(zip(left, right)):
        gain = 27_000 * min(1, (SAMPLES - index - 1) / (SAMPLE_RATE * 0.7))
        pcm.extend((round(first * gain), round(second * gain)))
    if sys.byteorder != "little":
        pcm.byteswap()
    with wave.open(str(path), "wb") as output:
        output.setparams((2, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        output.writeframes(pcm.tobytes())


def picture_filter():
    # Programmatic shapes establish clear editorial beats without depicting a real campus.
    bands = [
        (0, 400, "#335168"),
        (400, 155, "#367376"),
        (555, 165, "#223c53"),
    ]
    scenery = [f"drawbox=x=0:y={y}:w=iw:h={h}:color={tone}:t=fill" for y, h, tone in bands]
    palette = ("#dc957c", "#e5b578", "#87c2b3", "#8ba3d2")
    for group in range(8):
        tone = palette[group % len(palette)]
        x = 140 + (group % 4) * 260
        at = group * 3.84
        until = (group + 1) * 3.84
        scenery.append(f"drawbox=x={x}:y=142:w=96:h=96:color={tone}:t=fill:"
                       f"enable='gte(t,{at:.2f})*lt(t,{until:.2f})'")
    scenery.append("drawbox=x=64:y=646:w=1152:h=3:color=white@0.22:t=fill")
    scenery.append("drawbox=x=64:y=642:w=70:h=10:color=#eac78c:t=fill:"
                   "enable='lt(mod(t,0.48),0.095)'")
    return ",".join([*scenery, f"trim=end_frame={FRAMES}", "setsar=1"])


def verify(path):
    media = json.loads(run("ffprobe", "-v", "error", "-of", "json", "-show_streams", path))
    video, audio = media["streams"]
    geometry = (video["width"], video["height"], Fraction(video["avg_frame_rate"]),
                int(video["nb_frames"]))
    assert geometry == (WIDTH, HEIGHT, FPS, FRAMES), geometry
    assert video["codec_name"] == "h264" and audio["codec_name"] == "aac"
    for stream in (video, audio):
        assert int(stream["start_pts"]) == 0, stream["start_pts"]
        exact = int(stream["duration_ts"]) * Fraction(stream["time_base"])
        assert exact == DURATION, exact


def generate(output):
    if output.suffix.lower() != ".mp4":
        raise ValueError("Output path must end in .mp4.")
    if output.exists():
        raise ValueError(f"Output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="campus-reference-", dir=output.parent) as directory:
        staging = Path(directory)
        score = staging / "score.wav"
        clip = staging / "reference.mp4"
        write_score(score)
        run("ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-n",
            "-f", "lavfi", "-i", f"color=s={WIDTH}x{HEIGHT}:r={FPS}", "-i", score,
            "-vf", picture_filter(), "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-c:a", "aac", "-b:a", "160k", "-video_track_timescale", "90000",
            "-movie_timescale", "30000", "-map_metadata", "-1", "-movflags", "+faststart", clip)
        verify(clip)
        with clip.open("rb") as source, output.open("xb") as target:
            shutil.copyfileobj(source, target)
    print(f"{output} | {WIDTH}x{HEIGHT}, {FPS} fps, {FRAMES} frames, {DURATION} s, AAC")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="New MP4 file to generate.")
    args = parser.parse_args()
    try:
        generate(args.output.resolve())
    except (AssertionError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
