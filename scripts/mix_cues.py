"""Build frame-matched stereo sound from a local cue list and optional music."""

import argparse
from array import array
from contextlib import ExitStack
from fractions import Fraction
import json
import math
from pathlib import Path, PureWindowsPath
import re
import subprocess
import sys
import tempfile


RATE = 48_000
CHANNELS = 2
PEAK_LIMIT_DBTP = -1.0


def ffmpeg(*args, stdin=None):
    result = subprocess.run(
        ['ffmpeg', '-hide_banner', '-nostdin', *map(str, args)],
        input=stdin, capture_output=True, check=False,
    )
    stderr = result.stderr.decode('utf-8', errors='replace')
    if result.returncode:
        raise ValueError(f'FFmpeg: {stderr.strip()}')
    return result.stdout, stderr


def number(value, field):
    if type(value) not in (int, float, str):
        raise ValueError(f'{field} must be a number or a rational string.')
    try:
        return Fraction(str(value))
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f'{field} must be a finite number.') from exc


def seconds(value, field):
    duration = number(value, field)
    if duration < 0:
        raise ValueError(f'{field} must be nonnegative.')
    return duration


def sample_index(time):
    return math.floor(time * RATE + Fraction(1, 2))


def position(item, frame_key, seconds_key, fps, *, optional=False):
    if frame_key in item and seconds_key in item:
        raise ValueError(f'Choose either {frame_key} or {seconds_key}.')
    if frame_key in item:
        frame = item[frame_key]
        if type(frame) is not int or frame < 0:
            raise ValueError(f'{frame_key} must be a nonnegative integer.')
        return Fraction(frame, 1) / fps
    if seconds_key in item:
        return seconds(item[seconds_key], seconds_key)
    if optional:
        return None
    raise ValueError(f'Set {frame_key} or {seconds_key}.')


def gain(db):
    return 10 ** (float(db) / 20)


def ease(t):
    return t * t * (3 - 2 * t)


def relative_media(base, item):
    name = item.get('path')
    if (not isinstance(name, str) or not name.strip()
            or Path(name).is_absolute() or PureWindowsPath(name).drive):
        raise ValueError('Each audio path must be relative to the manifest.')
    path = (base / name).resolve(strict=True)
    if not path.is_file():
        raise ValueError(f'Audio source is not a file: {path}')
    return path


def pcm_bytes(pcm):
    if sys.byteorder == 'little':
        return pcm.tobytes()
    copy = pcm[:]
    copy.byteswap()
    return copy.tobytes()


def decode(path, start, maximum):
    raw, _ = ffmpeg(
        '-v', 'error', '-xerror', '-i', path, '-map', '0:a:0', '-vn',
        '-af', f'aresample={RATE},atrim=start_sample={start}:end_sample={start + maximum}',
        '-ar', RATE, '-ac', CHANNELS, '-c:a', 'pcm_f32le', '-f', 'f32le', 'pipe:1',
    )
    pcm = array('f')
    pcm.frombytes(raw)
    if sys.byteorder != 'little':
        pcm.byteswap()
    if not pcm:
        raise ValueError(f'No samples at source sample {start} in {path}.')
    return pcm


def source_start(item):
    return sample_index(seconds(item.get('source_start_seconds', 0), 'source_start_seconds'))


def window(item, key):
    return sample_index(seconds(item.get(key, 0), key))


def apply_ducks(pcm, items, fps, count):
    events = []
    for item in items:
        anchor = sample_index(position(item, 'anchor_frame', 'anchor_seconds', fps))
        if anchor >= count:
            raise ValueError(f'Duck anchor sample {anchor} is outside the mix.')
        amount = number(item['amount_db'], 'amount_db')
        if amount > 0:
            raise ValueError('Duck amount_db must be zero or negative.')
        attack = window(item, 'attack_seconds')
        hold = window(item, 'hold_seconds')
        release = window(item, 'release_seconds')
        first, last = anchor - attack, anchor + hold + release
        if last <= first:
            raise ValueError('A duck needs an attack, hold or release duration.')
        db = float(amount)
        for sample in range(max(0, first), min(last, len(pcm) // CHANNELS)):
            if sample < anchor:
                level = ease((sample - first) / attack)
            elif sample >= anchor + hold:
                level = 1 - ease((sample - anchor - hold) / release)
            else:
                level = 1.0
            factor = gain(db * level)
            pcm[CHANNELS * sample] *= factor
            pcm[CHANNELS * sample + 1] *= factor
        events.append({'anchor_sample': anchor, 'amount_db': db, 'attack_samples': attack,
                       'hold_samples': hold, 'release_samples': release})
    return events


def add_cue(mix, item, fps, count, path):
    start_time = position(item, 'start_frame', 'start_seconds', fps)
    duration = position(item, 'duration_frames', 'duration_seconds', fps, optional=True)
    start = sample_index(start_time)
    requested = sample_index(start_time + duration) - start if duration is not None else None
    available = count - start
    if available <= 0 or requested == 0 or (requested is not None and requested > available):
        raise ValueError(f'Cue {item.get("name", item["path"])} extends beyond the mix or is empty.')
    source = source_start(item)
    clip = decode(path, source, requested if requested is not None else available)
    length = len(clip) // CHANNELS
    if requested is not None and requested != length:
        raise ValueError(f'Cue {item.get("name", item["path"])} needs {requested} samples; source supplies {length}.')
    fade_in = window(item, 'fade_in_seconds')
    fade_out = window(item, 'fade_out_seconds')
    db = number(item.get('gain_db', 0), 'gain_db')
    volume = gain(db)
    for sample in range(length):
        factor = volume
        if sample < fade_in:
            factor *= ease(sample / fade_in)
        if length - 1 - sample < fade_out:
            factor *= ease((length - 1 - sample) / fade_out)
        read, write = CHANNELS * sample, CHANNELS * (start + sample)
        mix[write] += clip[read] * factor
        mix[write + 1] += clip[read + 1] * factor
    return {
        'name': item.get('name', item['path']), 'path': item['path'],
        'start_sample': start, 'end_sample': start + length, 'source_start_sample': source,
        'gain_db': float(db), 'fade_in_samples': fade_in, 'fade_out_samples': fade_out,
    }


def render_manifest(manifest_path, output, destinations):
    with manifest_path.open(encoding='utf-8-sig') as source:
        manifest = json.load(source)
    frames, fps = manifest['video_frames'], number(manifest['fps'], 'fps')
    if type(frames) is not int or frames <= 0 or fps <= 0:
        raise ValueError('Set positive fps and a positive integer video_frames.')
    samples = sample_index(Fraction(frames, 1) / fps)
    if samples < 1:
        raise ValueError('The specified picture has no whole audio samples.')
    bgm = manifest.get('bgm')
    cues = manifest.get('cues', [])
    ducks = manifest.get('ducks', [])
    if not isinstance(cues, list) or not isinstance(ducks, list):
        raise ValueError('cues and ducks must be JSON arrays.')
    if bgm is None and ducks:
        raise ValueError('Music ducks need a bgm source.')
    assets = [bgm, *cues] if bgm is not None else cues
    paths = [relative_media(manifest_path.parent, item) for item in assets]
    if set(paths).intersection(destinations):
        raise ValueError('Audio inputs and outputs must be distinct.')

    music_info, duck_info = None, []
    mix = array('f', [0]) * (CHANNELS * samples)
    if bgm is not None:
        start = source_start(bgm)
        music = decode(paths[0], start, samples)
        volume_db = number(bgm.get('gain_db', 0), 'bgm.gain_db')
        duck_info = apply_ducks(music, ducks, fps, samples)
        volume = gain(volume_db)
        mix[:len(music)] = music if volume == 1 else array('f', (x * volume for x in music))
        music_info = {'path': bgm['path'], 'timeline_start_sample': 0, 'source_start_sample': start,
                      'gain_db': float(volume_db), 'source_samples_used': len(music) // CHANNELS}
    cue_paths = paths[1:] if bgm is not None else paths
    cue_info = [add_cue(mix, item, fps, samples, path) for item, path in zip(cues, cue_paths)]
    if any(not math.isfinite(sample) for sample in mix):
        raise ValueError('The mix contains invalid samples.')
    peak = max(max(mix), -min(mix))
    if peak >= 1:
        raise ValueError('The mix reaches digital clipping. Lower BGM or cue gain and render again.')
    ffmpeg('-v', 'error', '-f', 'f32le', '-ar', RATE, '-ac', CHANNELS, '-i', 'pipe:0',
           '-c:a', 'pcm_s24le', '-f', 'wav', '-y', output, stdin=pcm_bytes(mix))
    decoded, _ = ffmpeg('-v', 'error', '-xerror', '-i', output, '-map', '0:a:0',
                        '-ar', RATE, '-ac', CHANNELS, '-f', 'f32le', 'pipe:1')
    if len(decoded) != samples * CHANNELS * mix.itemsize:
        raise ValueError('Decoded WAV length does not match the exact timeline sample count.')
    _, measured = ffmpeg('-nostats', '-i', output, '-af', 'ebur128=peak=true', '-f', 'null', '-')
    summary = measured.rsplit('Summary:', 1)[-1]
    match = re.search(r'Peak:\s*(-inf|[+-]?\d+(?:\.\d+)?)\s+dBFS', summary)
    if match is None:
        raise ValueError('Could not verify true peak using FFmpeg ebur128.')
    true_peak = float(match[1])
    if true_peak > PEAK_LIMIT_DBTP:
        raise ValueError(f'Mix true peak is {true_peak:g} dBTP, above {PEAK_LIMIT_DBTP:g} dBTP. Lower track gain.')
    return {
        'video_frames': frames, 'fps': str(fps), 'video_duration_seconds_exact': str(Fraction(frames, 1) / fps),
        'sample_rate': RATE, 'channels': CHANNELS, 'bit_depth': 24, 'output_samples': samples,
        'audio_duration_seconds_exact': str(Fraction(samples, RATE)),
        'sample_peak_dbfs': round(20 * math.log10(peak), 2) if peak else None,
        'true_peak_dbtp': true_peak if math.isfinite(true_peak) else None,
        'true_peak_limit_dbtp': PEAK_LIMIT_DBTP, 'full_decode_verified': True,
        'bgm': music_info, 'ducks': duck_info, 'cues': cue_info,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--overwrite', action='store_true')
    args = parser.parse_args()
    try:
        manifest = args.manifest.resolve(strict=True)
        output = args.output.resolve()
        report = args.report.resolve() if args.report else None
        products = (output, report) if report else (output,)
        if output.suffix.lower() != '.wav' or (report and report.suffix.lower() != '.json'):
            raise ValueError('Use .wav for --output and .json for --report.')
        if output == report or manifest in products:
            raise ValueError('The manifest, WAV and report must have distinct paths.')
        with ExitStack() as stack:
            staged = {}
            for path in products:
                if path.exists() and (not args.overwrite or not path.is_file()):
                    raise ValueError(f'Output already exists: {path}')
                path.parent.mkdir(parents=True, exist_ok=True)
                directory = stack.enter_context(tempfile.TemporaryDirectory(prefix='.mix-', dir=path.parent))
                staged[path] = Path(directory, path.name)
            qa = render_manifest(manifest, staged[output], products)
            if report:
                staged[report].write_text(json.dumps(qa, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            for path, temp in staged.items():
                if path.exists() and not args.overwrite:
                    raise ValueError(f'Output already exists: {path}')
                temp.replace(path)
        print(f'{output} | {qa["output_samples"]} samples at {RATE} Hz | {qa["true_peak_dbtp"]} dBTP')
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
