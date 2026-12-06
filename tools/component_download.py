"""Bounded HTTPS downloads with pinned sizes/hashes and strict range responses."""
import hashlib
import os
import struct
import urllib.parse
import urllib.request
import zipfile
import zlib
from pathlib import Path


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(8 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def allowed(url):
    parsed = urllib.parse.urlsplit(url)
    return parsed.scheme == 'https' and not parsed.username and not parsed.password and parsed.port in (None, 443) and (
        parsed.hostname in ('github.com', 'updates.cdn-apple.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com'))


class CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, file, code, message, headers, newurl):
        need(allowed(newurl), 'Download redirected outside approved HTTPS hosts')
        return super().redirect_request(request, file, code, message, headers, newurl)


def open_checked(url, *, start=None, end=None, total=None, opener=None):
    need(allowed(url), 'Unapproved download URL')
    headers = {'Accept-Encoding': 'identity', 'User-Agent': 'hakios-kingkong9-component-preview'}
    if start is not None:
        need(isinstance(total, int) and 0 <= start <= end < total, 'Invalid requested range')
        headers['Range'] = f'bytes={start}-{end}'
    response = (opener or urllib.request.build_opener(CheckedRedirect()).open)(
        urllib.request.Request(url, headers=headers), timeout=60)
    try:
        need(allowed(response.geturl()), 'Unapproved final download URL')
        need(response.headers.get('Content-Encoding', 'identity') == 'identity', 'Encoded download response')
        if start is not None:
            need(response.status == 206 and response.headers.get('Content-Range') == f'bytes {start}-{end}/{total}',
                 'Server did not honor the exact byte range')
            length = response.headers.get('Content-Length')
            need(length is None or int(length) == end - start + 1, 'Unexpected range length')
        else:
            need(response.status == 200, 'Unexpected download status')
        return response
    except BaseException:
        response.close()
        raise


def exact_range(url, start, count, total, opener=None):
    need(0 < count <= 65536, 'Oversized ZIP header request')
    with open_checked(url, start=start, end=start + count - 1, total=total, opener=opener) as response:
        data = response.read(count + 1)
        need(len(data) == count, 'Truncated/oversized ZIP header response')
        return data


def cached(path, record):
    if not path.exists():
        return False
    need(path.is_file() and not path.is_symlink() and path.stat().st_size == record['bytes'] and
         digest(path) == record['sha256'], 'Cached component hash/size mismatch: ' + path.name)
    return True


def fetch_file(url, record, path, *, offline=False, opener=None):
    path = Path(path)
    if cached(path, record): return path
    need(not offline, 'Offline cache is missing ' + path.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + '.part')
    need(not partial.is_symlink(), 'Redirected partial download')
    with open_checked(url, opener=opener) as response, partial.open('wb') as output:
        remaining = record['bytes']
        while remaining:
            chunk = response.read(min(8 << 20, remaining))
            need(bool(chunk), 'Truncated download')
            output.write(chunk); remaining -= len(chunk)
        need(not response.read(1), 'Download exceeds pinned size')
        output.flush(); os.fsync(output.fileno())
    need(digest(partial) == record['sha256'], 'Downloaded component checksum mismatch')
    partial.replace(path)
    return path


def fetch_member(archive, record, path, *, offline=False, opener=None):
    path = Path(path)
    if cached(path, record): return path
    need(not offline, 'Offline cache is missing ' + path.name)
    url, total = archive['url'], archive['archive_bytes']
    at = record['zip_header_offset']
    header = exact_range(url, at, 30, total, opener)
    need(header[:4] == b'PK\x03\x04', 'Invalid ZIP member header')
    flags, method = struct.unpack_from('<HH', header, 6)
    name_length, extra_length = struct.unpack_from('<HH', header, 26)
    need(not flags & 1 and method == record['method'] and method in (0, 8), 'Unsupported ZIP member encoding')
    tail = exact_range(url, at + 30, name_length + extra_length, total, opener)
    need(tail[:name_length].decode('utf-8') == record['member'], 'Unexpected ZIP member name')
    start = at + 30 + len(tail); compressed = record['compressed_bytes']
    need(0 < compressed and start + compressed <= total and record['bytes'] > 0, 'ZIP member outside archive')
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + '.part')
    need(not partial.is_symlink(), 'Redirected partial download')
    have = partial.stat().st_size if method == 0 and partial.exists() else 0
    need(have <= record['bytes'], 'Oversized partial member')
    if method == 0:
        need(compressed == record['bytes'], 'Stored ZIP member size mismatch')
    inflater = zlib.decompressobj(-15) if method == 8 else None
    if have < record['bytes']:
        offset = have if method == 0 else 0
        with open_checked(url, start=start + offset, end=start + compressed - 1, total=total, opener=opener) as response, \
                partial.open('ab' if have else 'wb') as output:
            remaining = compressed - offset; written = have
            while remaining:
                chunk = response.read(min(1 << 20, remaining))
                need(bool(chunk), 'Truncated ZIP member transfer')
                remaining -= len(chunk)
                data = inflater.decompress(chunk, record['bytes'] - written + 1) if inflater else chunk
                need(written + len(data) <= record['bytes'] and (not inflater or not inflater.unconsumed_tail), 'Inflated data exceeds pinned size')
                output.write(data); written += len(data)
            need(not response.read(1), 'ZIP member transfer exceeds range')
            need(not inflater or inflater.eof and not inflater.unused_data, 'Incomplete/trailing deflate stream')
            need(written == record['bytes'], 'Inflated ZIP member size mismatch')
            output.flush(); os.fsync(output.fileno())
    need(digest(partial) == record['sha256'], 'Apple image checksum mismatch')
    partial.replace(path)
    return path


def read_kit(path):
    """Read content-addressed blobs; never extract archive-controlled paths."""
    import json
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        need(len(names) == len(set(names)) and len(names) <= 500, 'Duplicate/excess kit entries')
        metadata = archive.getinfo('manifest.json')
        need(metadata.file_size <= 1 << 20, 'Oversized kit manifest')
        manifest = json.loads(archive.read(metadata))
        need(manifest['schema'] == 1, 'Unsupported component kit')
        blobs = {}
        total = 0
        for info in archive.infolist():
            if info.filename.startswith('blobs/'):
                name = info.filename[6:]
                need(len(name) == 64 and all(c in '0123456789abcdef' for c in name), 'Invalid kit blob name')
                total += info.file_size
                need(info.file_size <= 32 << 20 and total <= 128 << 20, 'Oversized kit blob data')
                data = archive.read(info)
                need(hashlib.sha256(data).hexdigest() == name, 'Kit blob hash mismatch')
                blobs[name] = data
            else:
                need(info.filename == 'manifest.json' or info.filename == 'NOTICE.txt' or
                     info.filename.startswith('LICENSES/') and '/' not in info.filename[9:], 'Unexpected kit entry')
        return manifest, blobs
