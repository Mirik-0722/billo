"""Compressed answers.

Odoo itself sends its scripts, styles and JSON uncompressed and leaves compression to a
proxy. A shop server is often opened straight over the local network, with no proxy: the
first opening of Billo is then about 14 MB instead of 3 MB. So the answers are compressed
here; behind a proxy nothing changes (it passes a compressed answer on as it is).
"""
import gzip
import logging
import threading
from collections import OrderedDict

from odoo import models
from odoo.http import request

COMPRESSIBLE = {
    "text/html", "text/css", "text/plain", "text/xml", "text/csv", "text/javascript",
    "application/javascript", "application/json", "application/xml", "application/manifest+json",
    "image/svg+xml",
}
MIN_SIZE = 1024
MAX_SIZE = 32 * 1024 * 1024
# Asset bundles never change under their address: compress each once, keep the result.
CACHE_BYTES = 48 * 1024 * 1024
_logger = logging.getLogger(__name__)
_cache = OrderedDict()
_cache_size = 0
_cache_lock = threading.Lock()


def _cache_get(key):
    with _cache_lock:
        data = _cache.get(key)
        if data is not None:
            _cache.move_to_end(key)
        return data


def _cache_put(key, data):
    global _cache_size
    if len(data) > CACHE_BYTES // 4:
        return
    with _cache_lock:
        if key in _cache:
            return
        _cache[key] = data
        _cache_size += len(data)
        while _cache_size > CACHE_BYTES:
            _, old = _cache.popitem(last=False)
            _cache_size -= len(old)


def _body(response):
    """The whole body, also of a file sent straight from the disk."""
    source = response.response
    response.direct_passthrough = False
    data = response.get_data()
    if hasattr(source, "close"):
        source.close()
    return data


def compress(httprequest, response):
    """Gzip ``response`` in place when the browser accepts it and it is worth it."""
    if httprequest.method not in ("GET", "POST") or response.status_code != 200:
        return
    if "gzip" not in httprequest.headers.get("Accept-Encoding", "").lower() or httprequest.headers.get("Range"):
        return
    if response.headers.get("Content-Encoding") or response.mimetype not in COMPRESSIBLE:
        return
    if getattr(response, "is_qweb", False):
        response.flatten()
    length = response.content_length
    if response.is_streamed and not response.direct_passthrough:
        return  # a generator: its size is unknown and it may be endless
    if length is not None and not MIN_SIZE <= length <= MAX_SIZE:
        return
    immutable = bool(response.cache_control.immutable)
    key = (request.db, httprequest.path, length) if immutable and length else None
    packed = _cache_get(key) if key else None
    if packed is None:
        data = _body(response)
        if len(data) < MIN_SIZE:
            response.set_data(data)
            return
        packed = gzip.compress(data, compresslevel=6 if immutable else 4)
        if key:
            _cache_put(key, packed)
    else:
        source = response.response
        response.direct_passthrough = False
        if hasattr(source, "close"):
            source.close()
    response.set_data(packed)
    response.headers["Content-Encoding"] = "gzip"
    response.headers["Content-Length"] = str(len(packed))
    response.headers.add("Vary", "Accept-Encoding")


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    @classmethod
    def _post_dispatch(cls, response):
        super()._post_dispatch(response)
        try:
            compress(request.httprequest, response)
        except Exception:  # noqa: BLE001 - an uncompressed answer is always better than none
            _logger.warning("answer not compressed: %s", request.httprequest.path, exc_info=True)
