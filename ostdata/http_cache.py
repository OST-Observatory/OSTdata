"""
Conditional GET (ETag / Last-Modified) for API responses.

- The ETag contains the deployed code version: responses gain fields with new releases (e.g. the
  filters of a run), and a 304 must not keep serving a cached response without them.
- Stable hash (SHA-1) instead of hash(): Python randomises str hashes per process, so every Gunicorn
  worker produced another ETag.
- Cache-Control: no-cache unless a response sets its own policy. Without it, browsers treat a response
  with Last-Modified as fresh for 10 % of its age (weeks for old runs) and do not even ask the server.
"""
from __future__ import annotations

import functools
import hashlib
import os
import time
from pathlib import Path

from django.conf import settings
from django.utils.http import http_date


@functools.lru_cache(maxsize=1)
def api_version() -> str:
    """API_CACHE_VERSION, else the git commit of the deployed code, else the process start time."""
    explicit = os.environ.get('API_CACHE_VERSION', '').strip()
    if explicit:
        return explicit
    git = Path(settings.BASE_DIR) / '.git'
    try:
        head = (git / 'HEAD').read_text().strip()
        if not head.startswith('ref: '):
            return head[:12]
        ref = head[5:]
        if (git / ref).is_file():
            return (git / ref).read_text().strip()[:12]
        for line in (git / 'packed-refs').read_text().splitlines():
            if line.endswith(f' {ref}'):
                return line.split()[0][:12]
    except OSError:
        pass
    return f'start-{int(time.time())}'


def make_etag(*parts) -> str:
    """Weak ETag over the code version and the given parts (counts, latest change times, query)."""
    signature = '|'.join([api_version(), *(str(part) for part in parts)])
    return f'W/"{hashlib.sha1(signature.encode()).hexdigest()[:20]}"'


def not_modified(request, etag) -> bool:
    return bool(etag) and request.META.get('HTTP_IF_NONE_MATCH') == etag


def apply_cache_headers(response, etag=None, last_modified=None, public_seconds=None):
    """ETag/Last-Modified plus Cache-Control: public with max-age (anonymous lists) or no-cache."""
    if etag:
        response['ETag'] = etag
    if last_modified:
        response['Last-Modified'] = http_date(int(last_modified.timestamp()))
    response['Cache-Control'] = f'public, max-age={public_seconds}' if public_seconds else 'no-cache'
    return response
