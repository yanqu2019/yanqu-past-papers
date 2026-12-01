"""Download and verify papers from configured HTTPS sources."""

import hashlib
from io import BytesIO
import json
import os
import re
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPBasicAuthHandler, HTTPPasswordMgrWithDefaultRealm
from urllib.request import HTTPRedirectHandler, Request, build_opener

from runtime import SUBJECTS, resource, workdir


ASSET_EXTENSIONS = {'font': 'ttf', 'header_template': 'png', 'watermark': 'png', 'qr': 'png', 'logo': 'png'}
MAX_OBJECT_BYTES = 128 * 1024 * 1024
MAX_CATALOG_BYTES = 2 * 1024 * 1024
DOWNLOADED = 'downloaded_not_verified_against_question'


class DirectHTTPS(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def base_url(settings):
    return os.environ.get('YANQU_LIBRARY_URL', settings.get('library_base_url', '')).strip().rstrip('/')


def validate_base_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username is not None
            or parsed.query or parsed.fragment or any(char.isspace() for char in url)):
        raise ValueError('在线题库需要由维护方提供直接可访问的 HTTPS 目录地址')
    return url


def bundled_papers():
    manifest = resource('references/cos-papers.json')
    if not manifest.is_file():
        return []
    papers = json.loads(manifest.read_bytes())
    return [
        {**entry, 'subject': subject, 'year': int(year), 'kind': 'combined'}
        for subject, years in papers.items()
        if subject in SUBJECTS
        for year, entry in years.items()
    ]


def matching_papers(papers, subjects, year=None, kind=None):
    return [
        entry for entry in papers
        if entry.get('subject') in subjects
        and (year is None or entry.get('year') == year)
        and (kind is None or entry.get('kind') in (kind, 'combined'))
    ]


def cached_object(entry, extension, open_file):
    digest = entry.get('sha256', '')
    total = entry.get('bytes')
    if (not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest)
            or type(total) is not int or not 0 < total <= MAX_OBJECT_BYTES):
        raise ValueError('在线题库目录中的文件指纹或大小无效')
    name = f'{digest}.{extension}'
    destination = workdir() / 'online-library' / name
    if destination.is_file() and destination.stat().st_size == total:
        with destination.open('rb') as cached:
            checksum = hashlib.sha256()
            for block in iter(lambda: cached.read(1024 * 1024), b''):
                checksum.update(block)
        if checksum.hexdigest() == digest:
            return destination

    destination.parent.mkdir(parents=True, exist_ok=True)
    checksum = hashlib.sha256()
    received = 0
    temporary = NamedTemporaryFile(dir=destination.parent, delete=False)
    try:
        with temporary, open_file(name) as response:
            for block in iter(lambda: response.read(1024 * 1024), b''):
                received += len(block)
                if received > total:
                    raise ValueError('下载大小超过题库目录记录')
                checksum.update(block)
                temporary.write(block)
        if received != total or checksum.hexdigest() != digest:
            raise ValueError('下载文件与题库目录的大小或 SHA-256 不匹配')
        os.replace(temporary.name, destination)
    finally:
        if os.path.exists(temporary.name):
            os.unlink(temporary.name)
    return destination


class OnlineLibrary:
    def __init__(self, url, section=None):
        self.url = validate_base_url(url)
        username = os.environ.get('YANQU_LIBRARY_USER', '')
        password = os.environ.get('YANQU_LIBRARY_PASSWORD', '')
        handlers = [DirectHTTPS()]
        if username and password:
            if ':' in username or not username.isascii() or not password.isascii():
                raise ValueError('题库账号与密码须使用 ASCII 字符，且用户名不能包含冒号')
            credentials = HTTPPasswordMgrWithDefaultRealm()
            credentials.add_password(None, self.url, username, password)
            handlers.append(HTTPBasicAuthHandler(credentials))
        self.opener = build_opener(*handlers)
        if section and not re.fullmatch(r'[a-z][a-z0-9-]*', section):
            raise ValueError('题库科目路径无效')
        self.section = section
        try:
            self.catalog = self.read_catalog()
        except HTTPError as error:
            if not section or error.code != 404:
                raise
            error.close()
            self.section = None
            self.catalog = self.read_catalog()

    def read_catalog(self):
        with self.open('catalog.json', timeout=30) as response:
            data = response.read(MAX_CATALOG_BYTES + 1)
        if len(data) > MAX_CATALOG_BYTES:
            raise ValueError('题库目录文件超出大小限制')
        catalog = json.loads(data)
        if (not isinstance(catalog, dict) or catalog.get('version') != 1
                or not isinstance(catalog.get('papers'), list)
                or not all(isinstance(entry, dict) for entry in catalog['papers'])
                or not isinstance(catalog.get('assets', {}), dict)):
            raise ValueError('在线题库目录格式不受支持')
        return catalog

    def open(self, path, timeout):
        prefix = f'{self.url}/{self.section}' if self.section else self.url
        request = Request(f'{prefix}/{path}')
        return self.opener.open(request, timeout=timeout)

    def object(self, entry, extension):
        return cached_object(entry, extension, lambda name: self.open(f'objects/{name}', timeout=45))

    def fetch(self, subject, year, kind=None):
        entries = matching_papers(self.catalog['papers'], (subject,), year, kind)
        return [{**entry, 'file': str(self.object(entry, 'pdf')), 'read_status': DOWNLOADED}
                for entry in entries]


def find_papers(settings, subjects, year=None, kind=None):
    subjects = tuple(subject for subject in subjects if subject in SUBJECTS)
    url = base_url(settings)
    if not url:
        return matching_papers(bundled_papers(), subjects, year, kind)

    rows = []
    for subject in subjects:
        try:
            library = OnlineLibrary(url, section=subject)
        except HTTPError as error:
            if error.code != 404:
                raise
            error.close()
            continue
        rows.extend(matching_papers(library.catalog['papers'], (subject,), year, kind))
    return rows


def fetch_papers(settings, subject, year, kind=None):
    if subject not in SUBJECTS:
        return []
    url = base_url(settings)
    if url:
        return OnlineLibrary(url, section=subject).fetch(subject, year, kind)

    entries = matching_papers(bundled_papers(), (subject,), year, kind)
    if not entries:
        return []

    entry, = entries
    request = Request(validate_base_url(entry['source_url']))
    opener = build_opener(DirectHTTPS())
    path = cached_object(entry, 'pdf', lambda _: opener.open(request, timeout=45))
    return [{**entry, 'file': str(path), 'read_status': DOWNLOADED}]


def paper_analysis_for(entry):
    from paper_analysis import MAX_BYTES, cache_path, load, plan_basis, read, store

    digest = entry['sha256']
    record = load(digest)
    remote = entry.get('analysis')
    if record is None and isinstance(remote, dict):
        try:
            if type(remote['bytes']) is int and 0 < remote['bytes'] <= MAX_BYTES:
                request = Request(validate_base_url(remote['source_url']))
                opener = build_opener(DirectHTTPS())
                downloaded = cached_object(remote, 'json', lambda _: opener.open(request, timeout=3))
                record = read(downloaded, digest)
                if record is not None:
                    store(record)
        except (OSError, ValueError, KeyError):
            return None
    if record is not None:
        return {'file': str(cache_path(digest)), 'plan_basis': plan_basis(record)}
    return None


def bundled_font_available(settings):
    entry = settings.get('bundled_font', {})
    parts = entry.get('parts', [])
    return bool(parts) and all(resource(part).is_file() for part in parts)


def prepare_pdf_assets(settings, keys, *, allow_runtime_font=False):
    resolved = dict(settings)
    if ('font' in keys and not resource(settings['font']).is_file()
            and bundled_font_available(settings)):
        entry = settings['bundled_font']
        def open_bundled_font(_):
            return BytesIO(b''.join(resource(part).read_bytes() for part in entry['parts']))
        resolved['font'] = str(cached_object(entry, 'ttf', open_bundled_font))
    missing = [key for key in keys if not resource(resolved[key]).is_file()]
    if not missing:
        return resolved
    url = base_url(settings)
    if not url:
        required = [key for key in missing if key != 'font' or not allow_runtime_font]
        if required:
            raise ValueError(f"缺少 PDF 素材：{', '.join(required)}。请接入在线题库或配置本地素材路径。")
        return resolved
    library = OnlineLibrary(url, section='branding')
    assets = library.catalog.get('assets', {})
    for key in missing:
        if key not in assets:
            if key == 'font' and allow_runtime_font:
                continue
            raise ValueError(f'在线题库缺少 PDF 素材 {key}')
        resolved[key] = str(library.object(assets[key], ASSET_EXTENSIONS[key]))
    return resolved
