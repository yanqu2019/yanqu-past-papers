"""Find verified question locations and prepare the source blocks for a topic PDF."""

import argparse
import json
from pathlib import Path

from online_library import fetch_papers, find_papers
from runtime import SUBJECTS, config, resource, write_json


def normalize(value):
    return ''.join(value.casefold().split())


def query(settings, subject, topic, first=None, last=None, group=None):
    index = json.loads(resource('references/topic-index.json').read_text(encoding='utf-8'))
    topics = index['subjects'].get(subject, {})
    topic = normalize(topic)
    selected = next((item for key, item in topics.items()
                     if topic in {normalize(name) for name in (key, item['label'], *item['aliases'])}), None)
    if selected is None:
        return {'status': 'unindexed', 'available_topics': [item['label'] for item in topics.values()]}
    titles = selected['coverage']
    start = first if first is not None else min(map(int, titles))
    end = last if last is not None else max(map(int, titles))
    if not 1900 <= start <= end <= 2200:
        raise ValueError('年份范围无效')
    requested = set(range(start, end + 1))
    if group is not None and (subject != 'english2' or group not in range(1, 5)):
        raise ValueError('篇章编号仅适用于英语二阅读 Text 1–4')

    current = {(entry['year'], entry['sha256']) for entry in
               find_papers(settings, [subject], kind='combined')}
    verified = {year for year in requested if (year, titles.get(str(year))) in current}
    missing_years = sorted(requested - verified)
    matches = [entry for entry in selected['items']
               if entry['year'] in verified and (group is None or entry.get('group') == group)]
    return {
        'status': 'partial' if missing_years else 'indexed',
        'topic': selected['label'],
        'scope': selected['scope'],
        'indexed_years': sorted(verified),
        'unverified_years': missing_years,
        'matches': [{**entry, 'sha256': titles[str(entry['year'])]} for entry in matches],
    }


def prepare(settings, subject, result, include_answers):
    if not result.get('matches'):
        raise ValueError('当前没有可用于组卷的已核对题目')
    if result['unverified_years']:
        raise ValueError('请求包含缺少或版本已变化的索引年份，请先补核对应原卷')
    originals = {}
    for entry in result['matches']:
        year = entry['year']
        if year in originals:
            continue
        rows = fetch_papers(settings, subject, year, kind='combined')
        matched = next((row for row in rows if row['sha256'] == entry['sha256']), None)
        if matched is None:
            raise ValueError(f'{year} 年原卷已变动，需重新核对逐题索引')
        originals[year] = (matched['file'], entry['sha256'])

    questions, answers, source_pages = [], [], {}
    for entry in result['matches']:
        file, digest = originals[entry['year']]
        pages = source_pages.setdefault((file, digest), set())
        numbers = str(entry['numbers'][0])
        heading = f"{entry['year']}年{SUBJECTS[subject]} · "
        if entry.get('group') is not None:
            heading += f"Text {entry['group']} · "
            numbers += f"–{entry['numbers'][-1]}"
        heading += f"第{numbers}题"
        sections = [(questions, entry['question_clips'])]
        if include_answers:
            sections.append((answers, entry['answer_clips']))
        for blocks, clips in sections:
            blocks.append({'type': 'h', 'text': heading})
            excerpt = {'type': 'source_clip', 'file': file, 'segments': [
                {'page': page, 'rect': rect} for page, *rect in clips
            ]}
            if subject == 'english2' and entry.get('group') is not None:
                excerpt['layout'] = 'reading'
            blocks.append(excerpt)
            pages.update(clip[0] for clip in clips)
        if include_answers and entry.get('answer_note'):
            answers.append({'type': 'p', 'text': entry['answer_note']})
    return {
        'kind': 'practice',
        'analysis_scope': 'topic',
        'include_answers': include_answers,
        'answers_include_source_explanations': include_answers,
        'sources': [{'file': file, 'sha256': digest, 'pages': sorted(pages)}
                    for (file, digest), pages in source_pages.items()],
        'questions': questions,
        'answers': answers,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--subject', choices=SUBJECTS, required=True)
    parser.add_argument('--topic', required=True)
    parser.add_argument('--from-year', type=int)
    parser.add_argument('--to-year', type=int)
    parser.add_argument('--group', type=int, help='English II reading passage 1–4')
    parser.add_argument('--prepare', type=Path, help='Write a PDF build input with verified excerpts')
    parser.add_argument('--questions-only', action='store_true')
    args = parser.parse_args()
    try:
        settings = config()
        result = query(settings, args.subject, args.topic, args.from_year, args.to_year, args.group)
        if args.prepare and result['status'] == 'indexed' and result['matches']:
            spec = prepare(settings, args.subject, result, not args.questions_only)
            write_json(args.prepare, spec)
            result['prepared_spec'] = str(args.prepare.resolve())
            result['sources'] = spec['sources']
        for entry in result.get('matches', []):
            entry['question_pages'] = sorted({row[0] for row in entry.pop('question_clips')})
            answer_pages = sorted({row[0] for row in entry.pop('answer_clips')})
            if args.questions_only:
                entry.pop('answer_note', None)
            else:
                entry['answer_pages'] = answer_pages
            entry.pop('sha256')
    except (OSError, ValueError) as error:
        parser.exit(1, f'逐题索引处理失败：{error}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
