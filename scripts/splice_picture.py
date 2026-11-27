"""Replace frame ranges of a silent CFR H.264 master, copying unaffected GOPs."""

import argparse
from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory


@dataclass(frozen=True)
class Picture:
    path: Path
    rate: Fraction
    time_base: Fraction
    size: tuple[int, int]
    frames: int
    keys: tuple[int, ...]


@dataclass(frozen=True)
class Edit:
    start: int
    end: int
    path: Path


def run(*args):
    return subprocess.check_output([str(arg) for arg in args])


def ffmpeg(*args):
    run('ffmpeg', '-v', 'error', '-nostdin', '-y', *args)


def probe(path, allow_start_offset=False):
    data = json.loads(run('ffprobe', '-v', 'error', '-show_entries',
                          'stream=codec_name,codec_type,width,height,pix_fmt,avg_frame_rate,time_base'
                          ':packet=pts,flags', '-of', 'json', path))
    streams = data['streams']
    if len(streams) != 1 or streams[0]['codec_name'] != 'h264' or streams[0]['pix_fmt'] != 'yuv420p':
        raise ValueError(f'Expected one silent H.264 yuv420p video stream: {path}')
    stream = streams[0]
    rate, time_base = Fraction(stream['avg_frame_rate']), Fraction(stream['time_base'])
    in_order = sorted((int(packet['pts']), packet['flags']) for packet in data['packets'])
    offset = in_order[0][0] if in_order and allow_start_offset else 0
    if not in_order or any((pts - offset) * time_base * rate != number
                           for number, (pts, _) in enumerate(in_order)):
        raise ValueError(f'Expected an exact, zero-based constant-rate frame timeline: {path}')
    keys = tuple(number for number, (_, flags) in enumerate(in_order) if 'K' in flags)
    if not keys or keys[0] != 0 or time_base.numerator != 1:
        raise ValueError(f'Expected a leading keyframe and standard MP4 time base: {path}')
    return Picture(path, rate, time_base, (stream['width'], stream['height']), len(in_order), keys)


def splice_group(base, start, end, edits, scratch, output):
    inputs = ['-i', base.path]
    graph, labels = [], []

    def add_slice(input_number, first, last):
        label = f'part{len(labels)}'
        graph.append(f'[{input_number}:v]trim=start_frame={first}:end_frame={last},'
                     f'setpts=PTS-STARTPTS,setsar=1[{label}]')
        labels.append(f'[{label}]')

    cursor = start
    for input_number, edit in enumerate(edits, start=1):
        if edit.start > cursor:
            add_slice(0, cursor - start, edit.start - start)
        inputs.extend(('-i', edit.path))
        add_slice(input_number, 0, edit.end - edit.start)
        cursor = edit.end
    if cursor < end:
        add_slice(0, cursor - start, end - start)
    graph.append(''.join(labels) + f'concat=n={len(labels)}:v=1:a=0[v]')
    rate = f'{base.rate.numerator}/{base.rate.denominator}'
    timescale = base.time_base.denominator
    ffmpeg(*inputs, '-filter_complex', ';'.join(graph), '-map', '[v]', '-an', '-r', rate,
           '-c:v', 'libx264', '-preset', 'fast', '-crf', '15', '-threads', '6',
           '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709',
           '-color_trc', 'bt709', '-video_track_timescale', timescale, scratch / output)
    if probe(scratch / output).frames != end - start:
        raise ValueError(f'Re-encoding changed the frame count at {start}:{end}.')


def splice(base_path, edits, output):
    if output.exists():
        raise FileExistsError(output)
    base = probe(base_path)
    edits = sorted(edits, key=lambda edit: edit.start)
    groups = []
    boundary = 0
    for edit in edits:
        if not boundary <= edit.start < edit.end <= base.frames:
            raise ValueError(f'Invalid or overlapping frame range: {edit.start}:{edit.end}')
        patch = probe(edit.path)
        if (patch.frames, patch.size, patch.rate) != (edit.end - edit.start, base.size, base.rate):
            raise ValueError(f'Patch frame count, size or rate differs from the master: {edit.path}')
        start = max(key for key in base.keys if key <= edit.start)
        end = next((key for key in base.keys if key >= edit.end), base.frames)
        if groups and start < groups[-1][1]:
            previous_start, _, previous_edits = groups.pop()
            groups.append((previous_start, end, [*previous_edits, edit]))
        else:
            groups.append((start, end, [edit]))
        boundary = edit.end
    if not groups:
        raise ValueError('Provide at least one replacement.')
    cuts = sorted({0, base.frames, *(value for start, end, _ in groups for value in (start, end))})
    matched = {(start, end): patches for start, end, patches in groups}
    output.parent.mkdir(parents=True, exist_ok=True)

    def microseconds(frame):
        return round(Fraction(frame * 1_000_000) / base.rate)

    with TemporaryDirectory(prefix='campus-splice-', dir=output.parent) as temporary:
        scratch = Path(temporary)
        if len(cuts) == 2:
            shutil.copyfile(base.path, scratch / 'source-0.mp4')
        else:
            seconds = ','.join(f'{microseconds(frame) / 1_000_000:.6f}' for frame in cuts[1:-1])
            ffmpeg('-i', base.path, '-c', 'copy', '-f', 'segment', '-segment_times', seconds,
                   '-segment_time_delta', f'{float(1 / (4 * base.rate)):.9f}',
                   '-segment_format_options', f'avoid_negative_ts=disabled:video_track_timescale={base.time_base.denominator}',
                   '-reset_timestamps', 1, scratch / 'source-%d.mp4')
        playlist = ['ffconcat version 1.0']
        for number, (start, end) in enumerate(zip(cuts, cuts[1:])):
            source = f'source-{number}.mp4'
            section = probe(scratch / source, allow_start_offset=True)
            if section.frames != end - start:
                raise ValueError(f'Stream-copy split missed the keyframe at {start}:{end}.')
            patches = matched.get((start, end))
            if patches:
                source = f'edited-{number}.mp4'
                splice_group(section, start, end, patches, scratch, source)
            playlist.extend((f'file {source}',
                             f'duration {(microseconds(end) - microseconds(start)) / 1_000_000:.6f}'))
        listing = scratch / 'picture.ffconcat'
        listing.write_text('\n'.join(playlist) + '\n', encoding='utf-8')
        master = scratch / 'picture.mp4'
        ffmpeg('-f', 'concat', '-i', listing, '-c', 'copy', '-movflags', '+faststart', master)
        final = probe(master)
        if (final.frames, final.size, final.rate) != (base.frames, base.size, base.rate):
            raise ValueError('Edited master geometry or frame count changed.')
        master.rename(output)
    print(json.dumps({'frames': base.frames, 'fps': str(base.rate),
                      'encoded_frame_ranges': [[first, last] for first, last, _ in groups],
                      'replacement_frame_ranges': [[edit.start, edit.end] for edit in edits]}))


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--base', required=True, type=Path)
    cli.add_argument('--patch', required=True, nargs=3, action='append',
                     metavar=('FIRST', 'END_EXCLUSIVE', 'CLIP'))
    cli.add_argument('--output', required=True, type=Path)
    args = cli.parse_args()
    splice(args.base.resolve(), [Edit(int(first), int(last), Path(path).resolve())
                                 for first, last, path in args.patch], args.output.resolve())
