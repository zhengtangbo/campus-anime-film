"""Verify that the primary shots in a rendered film plan use distinct material."""

import argparse
import hashlib
import itertools
import json
from pathlib import Path
import subprocess


def visual_hash(asset):
    sample = subprocess.run(
        ['ffmpeg', '-v', 'error', '-i', str(asset), '-an', '-frames:v', '1',
         '-vf', 'scale=9:8,format=gray', '-f', 'rawvideo', '-'],
        stdout=subprocess.PIPE, check=True,
    ).stdout
    if len(sample) != 72:
        raise ValueError(f'Cannot sample image: {asset}')
    value = 0
    for y, x in itertools.product(range(8), range(8)):
        index = y * 9 + x
        value = (value << 1) | (sample[index] > sample[index + 1])
    return value


def overlapping(a, b):
    if a['span'] is None or b['span'] is None:
        return True
    return max(a['span'][0], b['span'][0]) < min(a['span'][1], b['span'][1])


def audit(plan, asset_root):
    entries = []
    for shot in plan['shots']:
        asset = (asset_root / shot['src']).resolve(strict=True)
        if not asset.is_relative_to(asset_root) or not asset.is_file():
            raise ValueError(f'Shot {shot["id"]} is outside the asset directory or is not a file.')
        is_video = shot.get('media', 'image') == 'video'
        source = shot.get('sourceStart', 0)
        entries.append(dict(id=shot['id'], asset=shot['src'],
                            sha256=hashlib.sha256(asset.read_bytes()).hexdigest(),
                            image_hash=None if is_video else visual_hash(asset),
                            span=[source, source + shot['frames']] if is_video else None))

    duplicates = []
    similar = []
    for a, b in itertools.combinations(entries, 2):
        ids = [a['id'], b['id']]
        if a['sha256'] == b['sha256'] and overlapping(a, b):
            duplicates.append(ids)
        elif a['image_hash'] is not None and b['image_hash'] is not None:
            distance = (a['image_hash'] ^ b['image_hash']).bit_count()
            if distance <= 5:
                similar.append({'shots': ids, 'difference_bits': distance})
    return {'shot_count': len(entries), 'exact_duplicate_pairs': duplicates,
            'similar_image_pairs_for_review': similar, 'shots': entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    plan = json.loads(args.project.read_text(encoding='utf-8-sig'))
    report = audit(plan, args.assets.resolve(strict=True))
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in report.items() if key != 'shots'}, ensure_ascii=False))
    return 1 if report['exact_duplicate_pairs'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
