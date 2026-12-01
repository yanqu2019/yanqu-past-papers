"""Reuse verified question and answer coordinates for identical original PDFs."""
import argparse
import json
import math
from pathlib import Path
from tempfile import NamedTemporaryFile

from library import fingerprint
from runtime import resource, workdir

RECORD_FIELDS = ('numbers', 'question_segments', 'answer_segments')


def valid_record(record, document):
    if not isinstance(record, dict):
        return False
    numbers = record.get('numbers')
    if (not isinstance(numbers, list) or not numbers or any(type(n) is not int or n < 1 for n in numbers)
            or numbers != sorted(set(numbers))):
        return False
    for key in ('question_segments', 'answer_segments'):
        segments = record.get(key)
        if not isinstance(segments, list) or not segments:
            return False
        for part in segments:
            if not isinstance(part, dict):
                return False
            page, rect = part.get('page'), part.get('rect')
            if (type(page) is not int or not 1 <= page <= len(document)
                    or not isinstance(rect, list) or len(rect) != 4
                    or any(type(c) not in (float, int) or not math.isfinite(c) for c in rect)):
                return False
            x0, y0, x1, y1 = rect
            bounds = document[page - 1].rect
            if not (0 <= x0 < x1 <= bounds.width and 0 <= y0 < y1 <= bounds.height):
                return False
    return True


def main():
    import fitz

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--file', required=True, help='Current PDF from the library')
    parser.add_argument('--sha256', required=True, help='Fingerprint returned with the current PDF')
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument('--numbers', nargs='+', type=int, help='Look up verified question numbers')
    operation.add_argument('--save', type=Path, help='Store verified question and answer coordinates from a JSON array')
    parser.add_argument('--questions-only', action='store_true', help='Return only question coordinates')
    args = parser.parse_args()
    source = resource(args.file)
    digest = fingerprint(source)
    if digest != args.sha256:
        parser.error('原卷指纹与本次取卷记录不一致，请重新取卷再核对受影响页')
    directory = workdir() / 'question-locations' / digest
    with fitz.open(source) as document:
        if document.is_encrypted and not document.authenticate(''):
            parser.error('无法打开原卷核对定位')
        if args.save:
            records = json.loads(args.save.read_bytes())
            if not isinstance(records, list) or not records or not all(valid_record(r, document) for r in records):
                parser.error('定位记录需包含同组题号、完整题面以及解析的有效原页坐标')
            directory.mkdir(parents=True, exist_ok=True)
            for record in records:
                name = '-'.join(map(str, record['numbers'])) + '.json'
                record = {key: record[key] for key in RECORD_FIELDS}
                record['paper_sha256'] = digest
                with NamedTemporaryFile(dir=directory, mode='w', encoding='utf-8', delete=False) as buffer:
                    temporary = Path(buffer.name)
                    try:
                        json.dump(record, buffer, ensure_ascii=False)
                        buffer.close()
                        temporary.replace(directory / name)
                    finally:
                        temporary.unlink(missing_ok=True)
            result = {'saved': len(records), 'sha256': digest}
        else:
            remaining = set(args.numbers)
            if any(number < 1 for number in remaining):
                parser.error('题号必须是正整数')
            matches = []
            paths = sorted(directory.glob('*.json'), key=lambda path: (-path.stem.count('-'), path.name))
            for path in paths:
                try:
                    record = json.loads(path.read_bytes())
                except (OSError, ValueError):
                    continue
                if (valid_record(record, document) and record.get('paper_sha256') == digest
                        and set(record['numbers']) <= remaining):
                    remaining.difference_update(record['numbers'])
                    keys = RECORD_FIELDS[:2] if args.questions_only else RECORD_FIELDS
                    matches.append({key: record[key] for key in keys})
            result = {'matches': matches, 'unverified_numbers': sorted(remaining), 'sha256': digest}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
