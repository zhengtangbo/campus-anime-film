"""Animate the water or reflected light inside one measured polygon of a plate."""

import argparse
import json
from pathlib import Path
import subprocess

import cv2
import numpy as np


def water_patch(image, polygon):
    height, width = image.shape[:2]
    points = np.rint(np.asarray(polygon) * [width - 1, height - 1]).astype(np.int32)
    left, top, box_width, box_height = cv2.boundingRect(points)
    region = np.s_[top:top + box_height, left:left + box_width]
    outline = np.zeros((box_height, box_width), np.uint8)
    cv2.fillPoly(outline, [points - [left, top]], 255)
    # Give shoreline contact a soft inner boundary so nearby pavement and signs stay still.
    fade = cv2.distanceTransform(outline, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    weight = np.clip(fade / max(6, min(box_height, box_width) * 0.075), 0, 1)
    x, y = np.meshgrid(np.arange(box_width, dtype=np.float32), np.arange(box_height, dtype=np.float32))
    return region, image[region].copy(), weight, x, y


def render(source, target, fps, frames, polygon, strength):
    data = np.fromfile(source, dtype=np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f'Cannot open {source}')
    height, width = image.shape[:2]
    region, original, weight, x, y = water_patch(image, polygon)
    # Flow is stronger at near depth. The two wave trains travel at different rates.
    depth = 0.45 + 0.55 * (y / max(1, y.shape[0] - 1)) ** 0.7
    source_map = 0.057 * y + 0.014 * x
    ripples = 0.118 * y - 0.006 * x
    highlights = np.maximum(original.astype(np.float32) - 128, 0)
    encoded = np.empty_like(image)
    encoded[:] = image
    target.parent.mkdir(parents=True, exist_ok=True)
    command = ['ffmpeg', '-v', 'error', '-nostdin', '-n', '-f', 'rawvideo', '-pix_fmt', 'bgr24',
               '-s', f'{width}x{height}', '-framerate', str(fps), '-i', '-', '-an', '-c:v', 'libx264',
               '-preset', 'fast', '-crf', '15', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(target)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as ffmpeg:
        try:
            for frame in range(frames):
                seconds = frame / fps
                phase_a = np.sin(source_map - 7.4 * seconds)
                phase_b = np.sin(ripples + 5.0 * seconds)
                dx = strength * depth * weight * (phase_a * 0.71 + phase_b * 0.29)
                dy = strength * 0.27 * depth * weight * phase_b
                moved = cv2.remap(original, x + dx, y + dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
                shine = (weight * depth * (phase_a + phase_b) * 0.031)[..., None] * highlights
                encoded[region] = np.clip(moved + shine, 0, 255).astype(np.uint8)
                ffmpeg.stdin.write(memoryview(encoded))
        finally:
            ffmpeg.stdin.close()
        if ffmpeg.wait() != 0:
            raise RuntimeError('FFmpeg could not encode the water plate.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('target', type=Path)
    parser.add_argument('--polygon', type=json.loads, required=True, help='JSON array of normalized [x,y] points')
    parser.add_argument('--fps', type=int, default=60)
    parser.add_argument('--frames', type=int, required=True)
    parser.add_argument('--strength', type=float, default=3.2, help='Displacement bound in source pixels')
    args = parser.parse_args()
    if args.fps < 1 or args.frames < 1 or not 0 < args.strength <= 12:
        parser.error('Positive fps and frame count and a strength of 0–12 pixels are required.')
    try:
        polygon = np.asarray(args.polygon, dtype=float)
    except ValueError as error:
        parser.error(str(error))
    if polygon.ndim != 2 or polygon.shape[1] != 2 or len(polygon) < 3 or not np.all((polygon >= 0) & (polygon <= 1)):
        parser.error('The polygon must contain at least three normalized [x,y] points.')
    if cv2.contourArea(polygon.astype(np.float32)) <= 0:
        parser.error('The polygon must enclose a positive area.')
    render(args.source, args.target, args.fps, args.frames, polygon, args.strength)


if __name__ == '__main__':
    main()
