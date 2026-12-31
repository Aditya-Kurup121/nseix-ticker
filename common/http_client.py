"""HTTPS requests with a timeout and a short retry. Certificate checking always stays on."""
import importlib
import logging
import ssl
import time

import requests
from requests.adapters import HTTPAdapter

log = logging.getLogger(__name__)
REFUSED = (401, 403, 407, 429, 451)            # asking again straight away will not help


class _Adapter(HTTPAdapter):
    def __init__(self, context):
        self._context = context
        super().__init__()

    def init_poolmanager(self, *args, **kw):
        return super().init_poolmanager(*args, ssl_context=self._context, **kw)

    def proxy_manager_for(self, *args, **kw):
        return super().proxy_manager_for(*args, ssl_context=self._context, **kw)


def _certificates(setting):
    """"system" = Windows checks the certificate (truststore, which comes inside pip); else a certificate file."""
    if setting == "certifi":
        return None
    if setting == "system":
        for name in ("truststore", "pip._vendor.truststore"):
            try:
                return importlib.import_module(name).SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            except Exception:  # noqa: BLE001 - not available in this Python
                continue
        return ssl.create_default_context()    # Windows' certificate list
    context = ssl.create_default_context()
    context.load_verify_locations(setting)
    return context


def make_session(http):
    session = requests.Session()
    session.headers.update({"User-Agent": http["user_agent"], "Accept": "application/json"})
    context = _certificates(http["certificates"])
    if context is not None:
        session.mount("https://", _Adapter(context))
    return session


def request(session, http, url, *, body=None, retries=None):
    """GET (or POST when there is a JSON body). Returns the response, or raises after the last try."""
    retries = http["max_retries"] if retries is None else retries
    for attempt in range(retries + 1):
        try:
            resp = session.request("POST" if body is not None else "GET", url, json=body,
                                   timeout=http["timeout_seconds"])
            if "zscaler" in (resp.headers.get("Server", "") + resp.text[:3000]).lower() and not resp.ok:
                raise requests.HTTPError(f"{resp.status_code}: blocked by the office web filter (Zscaler) - {url}",
                                         response=resp)
            resp.raise_for_status()
            return resp
        except requests.RequestException as err:
            code = err.response.status_code if err.response is not None else None
            if attempt == retries or code in REFUSED:
                raise
            log.warning("%s: %s - trying again", url, type(err).__name__)
            time.sleep(http["retry_wait_seconds"])
