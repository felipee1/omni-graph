import ipaddress
import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from omni.envs import SourceIndexer, ToolError
from omni.extract.common import Counter
from omni.extract.configs import extract_openapi
from omni.extract.markdown import extract_markdown
from omni.reconcile import Source
from omni.records import Extraction
from omni.scan import FileStat

MAX_BYTES = 10_000_000
TIMEOUT_S = 30
REDIRECTS = 5
FAILURES = 3
LOCAL_SUFFIXES = {".md", ".markdown", ".txt", ".html", ".htm", ".json", ".yaml", ".yml"}
ALLOW_PRIVATE = "OMNI_FETCH_ALLOW_PRIVATE"
EXTERNAL = Source(None, "external", Path("."), "")


@dataclass
class Fetched:
    status: int
    data: bytes = b""
    content_type: str = ""
    etag: str = ""
    last_modified: str = ""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any) -> None:
        return None


class ExternalIndexer(SourceIndexer):
    pending: Extraction

    def extract(self, source: Source, locator: str, stat: FileStat) -> Extraction:
        return self.pending


def public(host: str, port: int) -> None:
    if os.environ.get(ALLOW_PRIVATE) == "1":
        return
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as error:
        raise ToolError("fetch_failed", f"cannot resolve {host}: {error}") from error
    for info in infos:
        address = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        mapped = address.ipv4_mapped if isinstance(address, ipaddress.IPv6Address) else None
        if not (mapped or address).is_global:
            raise ToolError("fetch_blocked", f"{host} resolves to {address}, which is not a public address")


def bounded(stream: Any, declared: str | None) -> bytes:
    data = b"" if int(declared or 0) > MAX_BYTES else stream.read(MAX_BYTES + 1)
    if int(declared or 0) > MAX_BYTES or len(data) > MAX_BYTES:
        raise ToolError("payload_too_large", f"the source is larger than {MAX_BYTES // 1_000_000} MB")
    return bytes(data)


def http_get(url: str, known: dict[str, Any]) -> Fetched:
    headers = {"User-Agent": "omni-graph/1.1"} | ({"If-None-Match": known["etag"]} if known.get("etag") else {})
    headers |= {"If-Modified-Since": known["last_modified"]} if known.get("last_modified") else {}
    opener = urllib.request.build_opener(NoRedirect)
    for _ in range(REDIRECTS + 1):
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ToolError("fetch_blocked", f"only http and https URLs can be fetched: {url}")
        public(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
        try:
            with opener.open(urllib.request.Request(url, headers=headers), timeout=TIMEOUT_S) as response:
                return Fetched(200, bounded(response, response.headers.get("Content-Length")), response.headers.get_content_type(),
                               response.headers.get("ETag", ""), response.headers.get("Last-Modified", ""))
        except urllib.error.HTTPError as error:
            if error.code == 304:
                return Fetched(304)
            if error.code in {301, 302, 303, 307, 308} and error.headers.get("Location"):
                url = urllib.parse.urljoin(url, error.headers["Location"])
                continue
            raise ToolError("fetch_failed", f"{url} answered HTTP {error.code}") from error
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise ToolError("fetch_failed", f"{url}: {error}") from error
    raise ToolError("fetch_failed", f"more than {REDIRECTS} redirects from {url}")


def is_url(source: str) -> bool:
    return "://" in source


def local_path(source: str) -> Path:
    path = Path(source).expanduser()
    if not path.is_absolute() or path.suffix.lower() not in LOCAL_SUFFIXES:
        raise ToolError("fetch_blocked", f"local sources must be absolute paths to {', '.join(sorted(LOCAL_SUFFIXES))} files")
    return path


def load(source: str, known: dict[str, Any]) -> Fetched:
    if is_url(source):
        return http_get(source, known)
    path = local_path(source)
    if not path.is_file():
        raise ToolError("fetch_failed", f"{path} is not a file")
    with path.open("rb") as stream:
        return Fetched(200, bounded(stream, str(path.stat().st_size)))


def kind_of(source: str, fetched: Fetched, given: str | None) -> str:
    suffix = Path(urllib.parse.urlsplit(source).path if is_url(source) else source).suffix.lower()
    if given:
        return given
    if suffix in {".json", ".yaml", ".yml"} or "json" in fetched.content_type or "yaml" in fetched.content_type:
        return "openapi"
    if suffix in {".html", ".htm"} or "html" in fetched.content_type or fetched.data.lstrip()[:1] == b"<":
        return "html"
    return "markdown"


def resolved(spec: dict[str, Any]) -> dict[str, Any]:
    import jsonref

    try:
        return dict(jsonref.replace_refs(spec, proxies=False, lazy_load=False))
    except (RecursionError, jsonref.JsonRefError):
        return spec


def parsed(name: str, text: str) -> Any:
    import yaml

    try:
        return json.loads(text)
    except ValueError:
        pass
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ToolError("unsupported_format", f"{name} is neither JSON nor YAML") from error


def extraction(name: str, kind: str, data: bytes, count: Counter) -> Extraction:
    text, display = data.decode("utf-8", errors="replace"), f"external:{name}"
    if kind == "openapi":
        spec = parsed(name, text)
        if not isinstance(spec, dict) or not {"openapi", "swagger"} & set(spec):
            raise ToolError("unsupported_format", f"{name} is not an OpenAPI document")
        return extract_openapi("external", name, display, text, resolved(spec), count)
    if kind == "html":
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import trafilatura
        text = trafilatura.extract(text, output_format="markdown", include_formatting=True, favor_recall=True) or ""
    return extract_markdown(display, text, count)
