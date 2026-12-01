"""Reuse objective analysis for the same source PDF, excluding the study plan."""
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from analysis_depth import flatten_blocks, inspect
from runtime import workdir

SCHEMA = 1
MAX_BYTES = 512 * 1024


def cache_path(digest):
    if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError('原卷指纹无效')
    return workdir() / 'paper-analysis' / f'{digest}.json'


def read(path, digest):
    try:
        with Path(path).open('rb') as file:
            data = file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            return None
        record = json.loads(data)
        if (record['version'] != SCHEMA or record['paper_sha256'] != digest
                or record['analysis_format'] != 'grounded'):
            return None
        if any(not isinstance(record['coverage'].get(key), str) or not record['coverage'][key].strip()
               for key in ('reviewed_scope', 'unreviewed_scope', 'gaps', 'count_basis')):
            return None
        report = inspect({**record, 'kind': 'combined_paper', 'detail_level': 'detailed'},
                         paper_facts_only=True)
        return record if report['passed'] else None
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return None


def load(digest):
    return read(cache_path(digest), digest)


def store(record):
    path = cache_path(record['paper_sha256'])
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            json.dump(record, file, ensure_ascii=False)
            file.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    return path


def from_spec(spec):
    if (spec.get('kind') != 'combined_paper' or spec.get('analysis_format') != 'grounded'
            or spec.get('detail_level', 'detailed') != 'detailed'):
        raise ValueError('复用仅支持完整的 grounded 整卷分析')
    return {
        'version': SCHEMA,
        'paper_sha256': spec['combined_source']['sha256'],
        'analysis_format': 'grounded',
        'coverage': spec['coverage'],
        'modules': [module for module in spec['modules'] if module['id'] != 'weekly_plan'],
    }


def plan_basis(record):
    findings = {}
    for module in record['modules']:
        if module['id'] in {'chapters', 'memory', 'application', 'traps'}:
            finding = next(block for block in flatten_blocks(module['blocks'])
                           if block.get('type') == 'finding')
            findings[module['id']] = {key: finding[key] for key in ('conclusion', 'evidence', 'source_pages')}
    return findings
