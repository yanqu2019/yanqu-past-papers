"""Stage an explicitly selected collection for separate HTTPS hosting."""

import argparse
import json
import re
import shutil
from pathlib import Path

from library import fingerprint, identify
from online_library import ASSET_EXTENSIONS, MAX_CATALOG_BYTES, MAX_OBJECT_BYTES
from runtime import SUBJECTS


def stage_object(source, output, extension, catalog_only=False):
    size = source.stat().st_size
    if not 0 < size <= MAX_OBJECT_BYTES:
        raise ValueError(f'文件大小超出范围：{source}')
    digest = fingerprint(source)
    destination = output / 'objects' / f'{digest}.{extension}'
    if not catalog_only and (not destination.is_file() or fingerprint(destination) != digest):
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    return {'bytes': size, 'sha256': digest}


def write_catalog(output, papers, assets):
    payload = json.dumps({'version': 1, 'papers': list(papers), 'assets': assets}, ensure_ascii=False).encode('utf-8')
    if len(payload) > MAX_CATALOG_BYTES:
        raise ValueError('目录超出发布大小限制')
    output.mkdir(parents=True, exist_ok=True)
    (output / 'catalog.json').write_bytes(payload)


def prepare(papers, assets, output, catalog_only=False):
    if not papers.is_dir():
        raise ValueError('题库目录不存在')
    if output == papers or papers in output.parents:
        raise ValueError('输出必须位于题库目录之外')

    candidates = []
    for source in sorted(papers.rglob('*.pdf')):
        subject = identify(source.name)
        year = re.search(r'20\d{2}', source.name)
        if subject is None or year is None:
            raise ValueError(f'文件名须含可识别的科目和年份：{source.name}')
        if '真题及参考答案' in source.name:
            kind = 'combined'
        else:
            kind = 'answers' if '参考答案' in source.name else 'questions'
        candidates.append((source, subject, int(year.group()), kind))
    if not candidates:
        raise ValueError('题库目录中没有 PDF')

    asset_paths = {key: assets / filename for key, filename in {
        'font': 'NotoSansSC-Regular.ttf', 'header_template': 'original-header.png',
        'watermark': 'watermark.png', 'qr': 'group-qr.png', 'logo': 'logo.png',
    }.items()} if assets is not None else {}
    missing = [str(path) for path in asset_paths.values() if not path.is_file()]
    if missing:
        raise ValueError('找不到排版素材：' + ', '.join(missing))

    sections = {subject: {} for subject in SUBJECTS}
    for source, subject, year, kind in candidates:
        meta = stage_object(source, output / subject, 'pdf', catalog_only=catalog_only)
        row = {'subject': subject, 'year': year, 'kind': kind, 'filename': source.name, **meta}
        sections[subject].setdefault((year, kind, meta['sha256']), row)
    for subject, rows in sections.items():
        write_catalog(output / subject, rows.values(), {})
    if asset_paths:
        branding = output / 'branding'
        asset_entries = {key: stage_object(path, branding, ASSET_EXTENSIONS[key]) for key, path in asset_paths.items()}
        write_catalog(branding, [], asset_entries)
    return sum(len(rows) for rows in sections.values())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--papers', type=Path, required=True, help='Directory containing only materials selected for distribution')
    parser.add_argument('--assets', type=Path, help='Directory with NotoSansSC-Regular.ttf, original-header.png, watermark.png, group-qr.png and logo.png')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--catalog-only', action='store_true', help='Index papers without copying PDFs already hosted in COS')
    args = parser.parse_args()
    try:
        count = prepare(args.papers.resolve(), args.assets.resolve() if args.assets else None,
                        args.out.resolve(), catalog_only=args.catalog_only)
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')
    print(f'已在本地生成题库目录，共 {count} 份题源。')
