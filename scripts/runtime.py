"""Portable resource and work-directory resolution. No installation-time side effects."""
from pathlib import Path
import json,os,re
ROOT=Path(__file__).resolve().parent.parent
SUBJECTS = {
    'politics': '政治', 'english1': '英语一', 'english2': '英语二',
    'math1': '数学一', 'math2': '数学二', 'math3': '数学三',
}

def config():
    value=json.loads((ROOT/'config.json').read_text(encoding='utf-8'))
    custom=os.environ.get('YANQU_CONFIG')
    if custom:
        value.update(json.loads(Path(custom).expanduser().read_text(encoding='utf-8')))
    elif value.get('package_flavor') == 'external-library':
        value.update(workspace_resources())
    return value

def workspace_resources():
    """Resolve project resource paths against the project config, not the skill."""
    current = Path.cwd()
    for directory in (current, *current.parents):
        config_path = directory / 'yanqu-resources.json'
        if not config_path.is_file():
            continue
        settings = json.loads(config_path.read_text(encoding='utf-8'))
        resolved = {}
        if settings.get('font'):
            resolved['font'] = str((directory / Path(settings['font']).expanduser()).resolve())
        for key in ('header_template', 'watermark', 'qr', 'logo'):
            if settings.get(key):
                resolved[key] = str((directory / Path(settings[key]).expanduser()).resolve())
        if 'library_base_url' in settings:
            resolved['library_base_url'] = settings['library_base_url']
        return resolved
    return {}

def resource(path):
    p=Path(path).expanduser()
    return p.resolve() if p.is_absolute() else (ROOT / p).resolve()

def workdir():
    return Path(os.environ.get('YANQU_WORK_DIR',str(Path.cwd()/'.yanqu-work'))).expanduser().resolve()

def write_json(path,obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');tmp.replace(path)

def session_path(session):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}',session):raise ValueError('session-id must use letters, digits, hyphens or underscores')
    return workdir()/'sessions'/(session+'.json')
