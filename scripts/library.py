"""Find and fetch server papers, then render explicitly selected PDF pages."""
import argparse,hashlib,json
from pathlib import Path
from urllib.error import HTTPError, URLError
from runtime import SUBJECTS, config, resource, workdir, write_json

ALIASES = {name: code for code, name in SUBJECTS.items()}
ALIASES.update({'数一': 'math1', '数二': 'math2', '数三': 'math3'})

def identify(name):
    normalized=name.replace('（','').replace('）','').replace('(','').replace(')','')
    for token,subject in ALIASES.items():
        if token in normalized:return subject
    return None

def fingerprint(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def read_pages(file,pages,outdir=None,text_only=True):
    import fitz
    path=resource(file)
    if not path.is_file():raise FileNotFoundError(path)
    doc=fitz.open(path)
    if doc.is_encrypted and not doc.authenticate(''):raise ValueError('PDF requires a non-empty password; request a readable authorized copy')
    numbers=[]
    for term in pages.split(','):
        if '-' in term:
            a,b=map(int,term.split('-',1));numbers.extend(range(a,b+1))
        else:numbers.append(int(term))
    if not numbers or any(n<1 or n>len(doc) for n in numbers):raise ValueError('Page numbers must be 1-based and inside this PDF')
    dest=Path(outdir).resolve() if outdir else workdir()/'reads'/fingerprint(path)[:12];dest.mkdir(parents=True,exist_ok=True);result=[]
    for n in dict.fromkeys(numbers):
        pg=doc[n-1];txt=pg.get_text();t=dest/f'page-{n:03}.txt';t.write_text(txt,encoding='utf-8')
        image = None
        if not text_only:
            image = dest/f'page-{n:03}.png'
            pg.get_pixmap(matrix=fitz.Matrix(1.7,1.7),alpha=False).save(image)
        result.append({'pdf_page':n,'text_file':str(t),'image_file':str(image) if image else None,'text_layer_present':bool(txt.strip()),'ocr_performed':False,'next_action':'use reference text, verified index or text-only OCR if needed' if text_only else 'inspect rendered page during maintenance'})
    doc.close();write_json(dest/'read_manifest.json',{'source':str(path),'sha256':fingerprint(path),'pages':result});return result

def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest='cmd', required=True)
    index = sub.add_parser('index', help='Show the online paper inventory')
    index.set_defaults(subject=None, year=None, kind=None)
    coverage = sub.add_parser('coverage', help='Show available subjects and years')
    coverage.add_argument('--family', choices=['english', 'math'])
    coverage.add_argument('--year', type=int)
    find = sub.add_parser('find', help='Find server paper metadata without downloading PDFs')
    find.add_argument('--subject', choices=list(SUBJECTS))
    find.add_argument('--year', type=int)
    find.add_argument('--kind', choices=['questions', 'answers', 'combined'])
    remote = sub.add_parser('fetch', help='Download matching files from the configured online library')
    remote.add_argument('--subject', choices=list(SUBJECTS), required=True)
    remote.add_argument('--year', type=int, required=True)
    remote.add_argument('--kind', choices=['questions','answers','combined'])
    remote.add_argument('--with-analysis', action='store_true', help='Return any reusable factual analysis for the combined paper')
    read = sub.add_parser('read')
    read.add_argument('--file', required=True)
    read.add_argument('--pages', required=True)
    read.add_argument('--out-dir')
    reading = read.add_mutually_exclusive_group()
    reading.add_argument('--text-only', dest='text_only', action='store_true', default=True, help='Extract selected text without rendering page images (default)')
    reading.add_argument('--render', dest='text_only', action='store_false', help='Also render page images for maintenance diagnostics')
    args = p.parse_args()
    if args.cmd == 'read':
        result = read_pages(args.file, args.pages, args.out_dir, args.text_only)
    else:
        from online_library import fetch_papers, find_papers, paper_analysis_for

        try:
            settings = config()
            if args.cmd == 'fetch':
                result = []
                for entry in fetch_papers(settings, args.subject, args.year, args.kind):
                    row = {key: entry[key] for key in ('subject', 'year', 'kind', 'file', 'sha256')}
                    if args.with_analysis and entry['kind'] == 'combined':
                        row['paper_analysis'] = paper_analysis_for(entry)
                        row['delivery_state'] = 'needs_plan' if row['paper_analysis'] else 'needs_analysis_and_plan'
                    result.append(row)
            elif args.cmd == 'coverage':
                subjects = tuple(code for code in SUBJECTS if args.family is None or code.startswith(args.family))
                years = {code: set() for code in subjects}
                for entry in find_papers(settings, subjects, args.year):
                    years[entry['subject']].add(entry['year'])
                result = [{'subject': code, 'label': SUBJECTS[code], 'years': sorted(available)}
                          for code, available in years.items() if available]
            else:
                subjects = (args.subject,) if args.subject else tuple(SUBJECTS)
                result = find_papers(settings, subjects, args.year, args.kind)
                if args.cmd == 'index':
                    result = {'source': 'online', 'papers': result}
        except HTTPError as error:
            status = '暂未找到对应资料' if error.code == 404 else f'暂时无法获取资料（HTTP {error.code}）'
            p.exit(1, f'{status}。\n')
        except (URLError, TimeoutError):
            p.exit(1, '暂时无法连接资料来源，请稍后重试。\n')
        except (OSError, ValueError) as error:
            p.exit(1, f'在线题库读取失败：{error}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))
if __name__=='__main__':main()
