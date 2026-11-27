"""Create visual review strips for camera handoffs and native-size sign crops."""

import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
import re
import subprocess


def run_video(command, output=False):
    return subprocess.run(command, check=True, stdout=subprocess.PIPE if output else None).stdout


def media_info(video):
    result = run_video([
        'ffprobe', '-v', 'error', '-select_streams', 'v:0',
        '-show_entries', 'stream=width,height,avg_frame_rate,nb_frames', '-of', 'json', str(video),
    ], output=True)
    streams = json.loads(result)['streams']
    if not streams:
        raise ValueError(f'No video stream in {video}')
    return streams[0]


def frame_selector(frames):
    return "select='" + '+'.join(f'eq(n,{frame})' for frame in frames) + "'"


def capture(video, filters, target):
    run_video([
        'ffmpeg', '-v', 'error', '-y', '-i', str(video), '-an',
        '-vf', filters, '-frames:v', '1', '-update', '1', str(target),
    ])


def render_review_strip(video, frames, target):
    rows = math.ceil(len(frames) / 4)
    capture(video, f'{frame_selector(frames)},scale=320:-2:flags=lanczos,tile=4x{rows}', target)


def activity_samples(video, width, height, frames):
    raw = run_video([
        'ffmpeg', '-v', 'error', '-i', str(video), '-an',
        '-vf', f'{frame_selector(frames)},scale={width}:{height}:flags=area,format=gray',
        '-fps_mode', 'passthrough', '-f', 'rawvideo', '-',
    ], output=True)
    frame_size = width * height
    if len(raw) != frame_size * len(frames):
        raise ValueError('The decoder returned fewer motion samples than the timeline requests.')
    samples = [memoryview(raw)[offset:offset + frame_size] for offset in range(0, len(raw), frame_size)]
    return [round(sum(abs(a - b) for a, b in zip(first, second)) / frame_size, 2)
            for first, second in zip(samples, samples[1:])]


def read_timeline(manifest):
    start = 0
    timeline = {}
    for shot in manifest['shots']:
        ident = shot['id']
        length = shot['frames']
        if not re.fullmatch(r'[\w-]+', ident, flags=re.ASCII) or ident in timeline:
            raise ValueError(f'Invalid or repeated shot ID: {ident!r}')
        if type(length) is not int or length < 1:
            raise ValueError(f'Invalid shot length for {ident}: {length!r}')
        timeline[ident] = (start, start + length, shot.get('transition', {}))
        start += length
    if start != manifest['totalFrames']:
        raise ValueError('Shot lengths do not add up to the declared number of frames.')
    return timeline


def review_camera(video, manifest, timeline, output):
    windows = []
    for shot, (start, end, transition) in timeline.items():
        if transition.get('type') != 'camera' or start == 0:
            continue
        overlap = transition.get('frames')
        if type(overlap) is not int or not 0 < overlap < end - start:
            raise ValueError(f'{shot} needs an explicit camera transition length inside its shot.')
        points = [start - overlap, start - overlap // 2, start - 1, start,
                  start + overlap // 3, start + (2 * overlap) // 3,
                  start + overlap, start + 2 * overlap - 1]
        frames = sorted({max(0, min(end - 1, frame)) for frame in points})
        sheet = output / f'camera-{shot}.jpg'
        render_review_strip(video, frames, sheet)
        windows.append({
            'incoming_shot': shot, 'direction': transition.get('direction'),
            'blend': transition.get('blend'), 'cut_frame': start,
            'overlap_frames': overlap, 'strip': sheet.name, 'sample_frames': frames,
            'sample_times_seconds': [round(frame / manifest['fps'], 4) for frame in frames],
            'adjacent_sample_mean_luminance_difference': activity_samples(video, 160, 90, frames),
        })
    return windows


def read_handoffs(path, total_frames):
    specs = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(specs, list):
        raise ValueError('Handoff specs must be a JSON array.')
    windows = []
    used_ids = set()
    for index, spec in enumerate(specs, 1):
        if not isinstance(spec, dict) or spec.keys() - {'id', 'from', 'peak', 'to', 'samples'}:
            raise ValueError(f'Handoff {index} needs the keys id, from, peak, to, and optional samples.')
        ident = spec.get('id')
        if not isinstance(ident, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', ident):
            raise ValueError(f'Invalid handoff ID at entry {index}: {ident!r}.')
        if ident.lower() in used_ids:
            raise ValueError(f'Repeated handoff ID: {ident!r}.')
        used_ids.add(ident.lower())
        start, peak, stop = (spec.get(key) for key in ('from', 'peak', 'to'))
        if (any(type(frame) is not int for frame in (start, peak, stop))
                or not 0 <= start <= peak < stop <= total_frames):
            raise ValueError(f'Handoff {ident!r} needs integer frames with 0 <= from <= peak < to <= {total_frames}.')
        samples = spec.get('samples', [])
        if not isinstance(samples, list) or any(type(frame) is not int or not start <= frame < stop for frame in samples):
            raise ValueError(f'Handoff {ident!r} samples must be an array of integer frames in [{start}, {stop}).')
        anchors = (start, (start + peak) // 2, peak - 1, peak, peak + 1, (peak + stop - 1) // 2, stop - 1)
        frames = sorted({frame for frame in (*anchors, *samples) if start <= frame < stop})
        windows.append((ident, start, peak, stop, frames))
    return windows


def review_handoffs(video, fps, windows, output):
    checked = []
    for ident, start, peak, stop, frames in windows:
        sheet = output / f'handoff-{ident}.jpg'
        render_review_strip(video, frames, sheet)
        checked.append({
            'id': ident, 'from_frame': start, 'peak_frame': peak, 'to_frame_exclusive': stop,
            'strip': sheet.name, 'sample_frames': frames,
            'sample_times_seconds': [round(frame / fps, 4) for frame in frames],
            'adjacent_sample_mean_luminance_difference': activity_samples(video, 160, 90, frames),
        })
    return checked


def pixel_box(normalized, width, height):
    if not isinstance(normalized, list) or len(normalized) != 4:
        raise ValueError('A sign box must be [x, y, width, height] as normalized fractions.')
    if any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in normalized):
        raise ValueError('A sign box must have four finite coordinates.')
    x, y, w, h = normalized
    if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > 1.000001 or y + h > 1.000001:
        raise ValueError(f'A sign box is outside the film frame: {normalized!r}')
    left, top = round(x * width), round(y * height)
    right, bottom = min(width, round((x + w) * width)), min(height, round((y + h) * height))
    if right <= left or bottom <= top:
        raise ValueError(f'A sign box is smaller than one video pixel: {normalized!r}')
    return left, top, right - left, bottom - top


def review_signs(video, timeline, width, height, specs, output):
    checked = []
    for index, sign in enumerate(specs, 1):
        shot = sign['shot']
        start, end, _ = timeline[shot]
        readings = []
        for sample_index, sample in enumerate(sign['samples'], 1):
            offset = sample['frame']
            if type(offset) is not int or not 0 <= offset < end - start:
                raise ValueError(f'Invalid sign sample frame for {shot}: {offset!r}')
            frame = start + offset
            stem = f'sign-{index:02d}-{shot}-{sample_index:02d}-f{frame:04d}'
            full = output / f'{stem}-full.png'
            crop = output / f'{stem}-crop.png'
            x, y, w, h = pixel_box(sample['box'], width, height)
            capture(video, frame_selector([frame]), full)
            capture(video, f'{frame_selector([frame])},crop={w}:{h}:{x}:{y}:exact=1', crop)
            readings.append({'frame': frame, 'box_px': [x, y, w, h], 'full': full.name, 'crop': crop.name})
        checked.append({'shot': shot, 'expected': sign['expected'], 'samples': readings})
    return checked


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video', type=Path, required=True)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--signs', type=Path, help='Optional JSON array of sign checks using shot-relative frame numbers.')
    parser.add_argument('--handoffs', type=Path,
                        help='Optional JSON array with id, from (inclusive), peak (occlusion peak or cut), '
                             'to (exclusive), and optional extra samples. All frame numbers are absolute and zero-based.')
    args = parser.parse_args()
    manifest = json.loads(args.project.read_text(encoding='utf-8-sig'))
    timeline = read_timeline(manifest)
    actual = media_info(args.video)
    actual_shape = (actual['width'], actual['height'], Fraction(actual['avg_frame_rate']), int(actual['nb_frames']))
    expected = (manifest['width'], manifest['height'], manifest['fps'], manifest['totalFrames'])
    if actual_shape != expected:
        raise ValueError(f'Verify the decoder metadata before review. Actual {actual_shape}, expected {expected}.')
    specs = json.loads(args.signs.read_text(encoding='utf-8-sig')) if args.signs else []
    if args.handoffs:
        try:
            handoffs = read_handoffs(args.handoffs, manifest['totalFrames'])
        except (OSError, ValueError) as exc:
            parser.error(f'--handoffs {args.handoffs}: {exc}')
    args.out.mkdir(parents=True, exist_ok=True)
    report = {
        'video': str(args.video), 'fps': manifest['fps'],
        'camera_windows': review_camera(args.video, manifest, timeline, args.out),
        'sign_checks': review_signs(args.video, timeline, actual['width'], actual['height'], specs, args.out),
    }
    handoff_summary = ''
    if args.handoffs:
        report['handoff_windows'] = review_handoffs(args.video, manifest['fps'], handoffs, args.out)
        handoff_summary = f', {len(report["handoff_windows"])} baked handoffs'
    path = args.out / 'camera-and-sign-review.json'
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'{len(report["camera_windows"])} camera windows{handoff_summary}, '
          f'{len(report["sign_checks"])} signs. Review strips and native crops: {path}')


if __name__ == '__main__':
    main()
