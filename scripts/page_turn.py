"""Render a textured right-hand page turn as a silent 1080p60 timeline patch."""

import argparse
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import cv2
import numpy as np


W, H, FPS = 1920, 1080, 60
REFERENCE_CUT, REFERENCE_END = 28, 48
PX, PY = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
UV = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float32)

# Gutter top, fore edge top, fore edge bottom, gutter bottom. Coordinates
# start on the actual frame and the page stays pinned until the camera leans in.
POSES = {
    0: [[599, 684], [824, 648], [1182, 776], [887, 863]],
    6: [[595, 683], [827, 626], [1169, 742], [887, 863]],
    12: [[578, 669], [828, 534], [1204, 647], [888, 880]],
    18: [[530, 624], [877, 342], [1362, 534], [897, 935]],
    22: [[391, 482], [1014, 34], [1761, 473], [901, 1114]],
    25: [[54, 154], [1445, -515], [2275, 632], [541, 1495]],
    28: [[-535, -330], [2150, -860], [2720, 1370], [-545, 1810]],
    29: [[-610, -370], [2030, -740], [2620, 1500], [-720, 1830]],
    32: [[-760, -460], [1340, -626], [2060, 1440], [-900, 1670]],
    36: [[-1080, -520], [635, -561], [1410, 1350], [-1200, 1460]],
    40: [[-1400, -440], [-146, -419], [560, 1170], [-1410, 1340]],
    44: [[-1560, -290], [-710, -315], [-121, 1110], [-1510, 1170]],
}
cv2.setNumThreads(2)


def ramp(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def sample_pose(frame, quad):
    steps = np.array(list(POSES), dtype=float)
    nodes = np.array(tuple(POSES.values()), dtype=float).reshape(-1, 8)
    # Monotonic Hermite tangents keep adjacent curves joined without overshoot.
    velocities = np.diff(nodes, axis=0) / np.diff(steps)[:, None]
    tangents = np.zeros_like(nodes)
    for i, (before, after) in enumerate(zip(velocities, velocities[1:]), start=1):
        same = before * after > 0
        tangents[i, same] = 2 / (1 / before[same] + 1 / after[same])
    right = max(1, min(len(steps) - 1, int(np.searchsorted(steps, frame, side='right'))))
    left = right - 1
    span = steps[right] - steps[left]
    t = np.clip((frame - steps[left]) / span, 0, 1)
    basis = 2 * t ** 3 - 3 * t ** 2 + 1
    slope_left = t ** 3 - 2 * t ** 2 + t
    slope_right = t ** 3 - t ** 2
    projected = (basis * nodes[left] + (1 - basis) * nodes[right]
                 + span * (slope_left * tangents[left] + slope_right * tangents[right])
                 ).reshape(4, 2)
    # Keep the source spine pinned early, then join the lens-filling pose.
    initial = nodes[0].reshape(4, 2)
    approach = float(ramp((frame - 10) / 18))
    return (projected + (1 - approach) * (quad - initial)).astype(np.float32)


def read_picture(base, index, count):
    start_time = f'{index / FPS:.9f}'
    command = ['ffmpeg', '-v', 'error', '-nostdin', '-ss', start_time, '-i', str(base),
               '-frames:v', str(count), '-an', '-vf', 'scale=in_color_matrix=bt709:out_range=full,format=rgb24',
               '-threads', '2', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-']
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        with process.stdout:
            for _ in range(count):
                data = process.stdout.read(W * H * 3)
                if len(data) != W * H * 3:
                    raise ValueError('Missing baseline frame')
                yield np.frombuffer(data, dtype=np.uint8).reshape(H, W, 3)
        if process.wait():
            raise RuntimeError('Reading the source shot failed')


def paper_texture(book, quad):
    width, height = 512, 400
    # Stay inside the actual page for the texture mask. Keep the oblique lines
    # and the warm paper tint present in the surrounding established shot.
    inset = np.array([[.035, .03], [.96, .03], [.96, .90], [.035, .90]], dtype=np.float32)
    to_screen = cv2.getPerspectiveTransform(UV, quad)
    source = cv2.perspectiveTransform(inset[None, :, :], to_screen)[0]
    target = (UV * (width - 1, height - 1)).astype(np.float32)
    matrix = cv2.getPerspectiveTransform(source, target)
    return cv2.warpPerspective(book, matrix, (width, height), flags=cv2.INTER_LINEAR)


def leaning_camera(picture, phase, quad):
    if phase >= REFERENCE_CUT:
        return picture
    p = float(ramp((phase - 10) / 18))
    zoom = 1 + .30 * p
    x, y = (quad.mean(axis=0) - (W / 2, H / 2)).clip((-65, -78), (65, 78))
    aim_x, aim_y = W / 2 + x * p, H / 2 + y * p
    mx, my = (aim_x + (PX - W / 2) / zoom, aim_y + (PY - H / 2) / zoom)
    return cv2.remap(picture, mx.astype(np.float32), my.astype(np.float32),
                     cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def page_over(picture, texture, index, quad):
    points = sample_pose(index, quad)
    if not cv2.isContourConvex(points):
        raise ValueError('The measured page shape folds over during this trajectory. Refine the quad.')
    x0 = max(0, int(points[:, 0].min()) - 110)
    y0 = max(0, int(points[:, 1].min()) - 110)
    x1 = min(W, int(points[:, 0].max()) + 110)
    y1 = min(H, int(points[:, 1].max()) + 110)
    if x0 >= x1 or y0 >= y1:
        return picture
    area = (slice(y0, y1), slice(x0, x1))
    x, y = PX[area], PY[area]
    mat = cv2.getPerspectiveTransform(points, UV).astype(np.float32)
    denominator = mat[2, 0] * x + mat[2, 1] * y + mat[2, 2]
    denominator = np.where(np.abs(denominator) > 1e-5, denominator, 1e-5)
    u0 = (mat[0, 0] * x + mat[0, 1] * y + mat[0, 2]) / denominator
    v0 = (mat[1, 0] * x + mat[1, 1] * y + mat[1, 2]) / denominator
    near = float(ramp((index - 12) / 15) * (1 - ramp((index - 33) / 12)))
    curl = .043 + .071 * near
    stem = np.sin(np.pi * np.clip(v0, 0, 1))
    u = u0 + curl * np.clip(u0, 0, 1) ** 1.7 * stem
    v = v0 + .048 * np.sin(np.pi * np.clip(u0, 0, 1)) * (1 - 2 * np.clip(v0, 0, 1))
    # A curled top side catches the warm window. Paper below the crease
    # remains a little darker. The approaching surface goes out of focus.
    unit_alpha = np.minimum.reduce([u, 1 - u, v, 1 - v])
    alpha = ramp((unit_alpha + .003) / (.012 + .010 * near))
    alpha *= float(ramp(index / 5))
    layer = cv2.remap(texture, (u * (texture.shape[1] - 1)).astype(np.float32),
                      (v * (texture.shape[0] - 1)).astype(np.float32), cv2.INTER_LINEAR,
                      borderMode=cv2.BORDER_REPLICATE)
    if near > .15:
        layer = cv2.GaussianBlur(layer, (0, 0), .8 + 4.1 * near)
    crease = np.clip(.17 + .21 * np.exp(-((u - .70) / .22) ** 2) - .07 * np.clip(v, 0, 1), .05, .45)
    tint = (.22 + .45 * near) * crease
    shaded = layer.astype(np.float32) * (1 - tint[:, :, None]) + np.array(
        [250, 236, 209], dtype=np.float32) * tint[:, :, None]
    result = picture.copy()
    region = result[area]
    if index < REFERENCE_CUT:
        # Subtle penumbra under the lifting edge before the page approaches.
        cast = cv2.GaussianBlur(alpha, (0, 0), 10)
        cast = np.roll(cast, 10, axis=0)
        cast[:10] = 0
        region[:] = np.uint8(region * (1 - cast[:, :, None] * .12 * (1 - near)))
    region[:] = np.rint(region * (1 - alpha[:, :, None]) + shaded * alpha[:, :, None]).astype(np.uint8)
    return result


def probe(path):
    result = subprocess.run([
        'ffprobe', '-v', 'error', '-select_streams', 'v:0',
        '-show_entries', 'stream=codec_name,width,height,avg_frame_rate,r_frame_rate,time_base,nb_frames',
        '-of', 'json', str(path)], check=True, capture_output=True, text=True)
    streams = json.loads(result.stdout)['streams']
    if not streams:
        raise ValueError(f'No video stream: {path}')
    stream = streams[0]
    if (stream['width'], stream['height']) != (W, H) or any(
            Fraction(stream[key]) != FPS for key in ('avg_frame_rate', 'r_frame_rate')):
        raise ValueError(f'Expected a {W}x{H} video at constant {FPS} fps.')
    return stream


def measured_quad(path):
    points = np.asarray(json.loads(path.read_text(encoding='utf-8-sig')), dtype=np.float32)
    if points.shape != (4, 2) or not np.isfinite(points).all() or (points < 0).any() or (points > 1).any():
        raise ValueError('Expected four normalized [x, y] points between 0 and 1.')
    points *= (W, H)
    if not cv2.isContourConvex(points) or cv2.contourArea(points, oriented=True) <= 400:
        raise ValueError('Corners must form a convex page, clockwise starting at the gutter top.')
    return points


def phase_for(frame, start, cut, end):
    if frame < cut:
        return REFERENCE_CUT * (frame - start) / (cut - start)
    return REFERENCE_CUT + (REFERENCE_END - REFERENCE_CUT) * (frame - cut) / (end - cut)


def render(base, dest, quad, start, cut, end):
    command = ['ffmpeg', '-v', 'error', '-nostdin', '-n', '-f', 'rawvideo',
               '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-an',
               '-vf', 'scale=out_color_matrix=bt709,format=yuv420p', '-c:v', 'libx264',
               '-preset', 'fast', '-crf', '15', '-threads', '4', '-colorspace', 'bt709',
               '-color_primaries', 'bt709', '-color_trc', 'bt709', '-video_track_timescale', '90000',
               str(dest)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
        with process.stdin:
            for frame, rgb in enumerate(read_picture(base, start, end - start), start=start):
                phase = phase_for(frame, start, cut, end)
                if frame == start:
                    texture = paper_texture(rgb, quad)
                if 0 < phase < 44:
                    rgb = leaning_camera(rgb, phase, quad)
                    rgb = page_over(rgb, texture, phase, quad)
                process.stdin.write(rgb.tobytes())
        if process.wait():
            raise RuntimeError('Page turn export failed')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', required=True, type=Path, help='1080p60 timeline with a cut from book to next shot.')
    parser.add_argument('--output', required=True, type=Path, help='New silent MP4 insert.')
    parser.add_argument('--quad', required=True, type=Path, help='JSON array of [x,y] normalized corners from start frame: gutter top, fore-edge top, fore-edge bottom, gutter bottom.')
    parser.add_argument('--start', required=True, type=int, help='First zero-based frame of affected range.')
    parser.add_argument('--cut', required=True, type=int, help='First frame of the incoming scene.')
    parser.add_argument('--end', required=True, type=int, help='Exclusive end frame of affected range.')
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        if output.suffix.lower() != '.mp4' or output.exists():
            raise ValueError('Output must be a new .mp4 file.')
        info = probe(args.base)
        if (not 0 <= args.start < args.cut < args.end <= int(info['nb_frames'])
                or args.cut - args.start < 8 or args.end - args.cut < 6):
            raise ValueError('Expected at least 8 frames to the cut and 6 after it, within the timeline.')
        quad = measured_quad(args.quad)
        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix='campus-page-', dir=output.parent) as directory:
            clip = Path(directory) / 'page-turn.mp4'
            render(args.base, clip, quad, args.start, args.cut, args.end)
            result = probe(clip)
            if result['codec_name'] != 'h264' or int(result['nb_frames']) != args.end - args.start:
                raise ValueError('Page turn export did not produce the required frame count.')
            with clip.open('rb') as source, output.open('xb') as target:
                shutil.copyfileobj(source, target)
        print(f'{args.start} {args.end} {output}')
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
