import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from omni.doctor import run_doctor
from omni.envs import ToolError
from omni.external import ALLOW_PRIVATE, http_get
from omni.ingest import ingest, refresh, run_ingest_job
from omni.schemas import IngestInput
from omni.tools import dispatch
from tests.conftest import Env

PAGE = ("<html><head><title>Payments guide</title></head><body><nav>Home | Pricing</nav><article><h1>Payments guide</h1>"
        "<p>Fees are &euro;5 &amp; refunds take 3&ndash;5 days for every merchant account in the sandbox.</p>"
        "<h2>Webhook signatures</h2><p>Every webhook carries a header named X-Pay-Signature that you must verify before"
        " trusting the payload body sent by the gateway.</p><h2>Retry schedule</h2><p>Failed webhook deliveries are retried"
        " with exponential backoff for up to 24 hours before the event is dropped for good.</p></article></body></html>")
SPEC = {"openapi": "3.0.3", "info": {"title": "Gateway", "version": "1"},
        "paths": {"/v1/charges": {"post": {"operationId": "createCharge", "summary": "Create a charge",
                                           "requestBody": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Charge"}}}}}},
                  "/v1/refunds/{id}": {"get": {"operationId": "getRefund", "summary": "Read a refund"}}},
        "components": {"schemas": {"Charge": {"type": "object", "properties": {"amount_cents": {"type": "integer"}, "currency": {"type": "string"}}}}}}


SPEC_YAML = """openapi: 3.0.3
info: {title: Gateway, version: "1"}
paths:
  /v1/charges:
    post:
      operationId: createCharge
      summary: Create a charge
      requestBody:
        content:
          application/json:
            schema: {$ref: "#/components/schemas/Charge"}
  /v1/refunds/{id}:
    get: {operationId: getRefund, summary: Read a refund}
components:
  schemas:
    Charge:
      type: object
      properties:
        amount_cents: {type: integer}
        currency: {type: string}
"""


class Site(ThreadingHTTPServer):
    pages: dict[str, tuple[int, str, str]]
    seen: list[dict[str, str]]


class Handler(BaseHTTPRequestHandler):
    server: Site

    def do_GET(self) -> None:
        self.server.seen.append(dict(self.headers))
        status, etag, body = self.server.pages.get(self.path, (404, "", "missing"))
        if etag and self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.end_headers()
            return
        if status in {301, 302}:
            self.send_response(status)
            self.send_header("Location", body)
            self.end_headers()
            return
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json" if self.path.endswith(".json") else "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        if etag:
            self.send_header("ETag", etag)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: Any) -> None:
        return


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Iterator[Site]:
    monkeypatch.setenv(ALLOW_PRIVATE, "1")
    server = Site(("127.0.0.1", 0), Handler)
    server.pages, server.seen = {"/guide.html": (200, '"v1"', PAGE), "/openapi.json": (200, "", json.dumps(SPEC))}, []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


def url(site: Site, path: str) -> str:
    return f"http://127.0.0.1:{site.server_address[1]}{path}"


def ingest_args(env: Env, name: str, source: str, **extra: Any) -> IngestInput:
    return IngestInput(name=name, source=source, workspace_path=str(env.repo()), **extra)


def sections(env: Env, prefix: str) -> dict[str, str]:
    return {r[0]: r[1] for r in env.sql("SELECT canonical_key, id FROM nodes WHERE canonical_key LIKE ? AND state = 'active'", prefix + "%")}


@pytest.mark.parametrize("target", ["http://127.0.0.1/", "http://localhost/", "http://169.254.169.254/latest/meta-data/",
                                    "http://10.0.0.1/", "http://[::1]/", "file:///etc/passwd", "ftp://example.com/x"])
def test_UC36_fetches_to_private_addresses_and_other_schemes_are_blocked(target: str) -> None:
    with pytest.raises(ToolError) as error:
        http_get(target, {})
    assert error.value.code == "fetch_blocked"


def test_UC36_every_redirect_is_checked_again(site: Site) -> None:
    site.pages["/moved"] = (302, "", "/guide.html")
    site.pages["/escape"] = (302, "", "file:///etc/passwd")
    assert b"X-Pay-Signature" in http_get(url(site, "/moved"), {}).data
    with pytest.raises(ToolError) as error:
        http_get(url(site, "/escape"), {})
    assert error.value.code == "fetch_blocked"


def test_UC36_a_web_page_is_ingested_by_a_job_and_answers_briefs(acme_copy: Env, site: Site) -> None:
    queued = dispatch(acme_copy.service, "omni_ingest_external", {"name": "payments-guide", "source": url(site, "/guide.html"),
                                                               "tags": ["vendor"], "workspace_path": str(acme_copy.repo())})
    assert queued["status"] == "queued" and acme_copy.sql("SELECT state FROM jobs WHERE id = ?", queued["job_id"])[0][0] == "open"
    assert run_ingest_job(acme_copy.service, "acme")
    jobs = acme_copy.tool("omni_review_queue", kind="jobs")
    assert any(queued["job_id"] in json.dumps(item) and "done" in json.dumps(item) for item in jobs["items"])
    brief = acme_copy.tool("omni_brief", query="how do I verify the X-Pay-Signature webhook header")
    assert any((i["key"] or "").startswith("doc:external:payments-guide#") for i in brief["items"])
    bodies = " ".join(r[0] for r in acme_copy.sql("SELECT r.body FROM nodes n JOIN node_revisions r ON r.id = n.current_rev"
                                                   " WHERE n.canonical_key LIKE 'doc:external:payments-guide%'"))
    assert "€5 & refunds take 3–5 days" in bodies and "&amp;" not in bodies and "Pricing" not in bodies
    assert run_doctor(acme_copy.service, "acme") == []
    assert acme_copy.cli("sync", "--env", "acme")["envs"]["acme"]["changed"] == 0
    assert sections(acme_copy, "doc:external:payments-guide#")


def test_UC36_an_openapi_spec_becomes_operation_sections_with_resolved_refs(acme_copy: Env, site: Site) -> None:
    result = acme_copy.cli("ingest", url(site, "/openapi.json"), "--name", "gateway", "--env", "acme")
    assert result["kind"] == "openapi" and result["nodes"] == 3
    found = sections(acme_copy, "external:gateway#")
    assert set(found) == {"external:gateway#POST /v1/charges", "external:gateway#GET /v1/refunds/{id}"}
    body = acme_copy.tool("omni_get", id="external:gateway#POST /v1/charges")["body"]
    assert "amount_cents" in body
    hits = acme_copy.tool("omni_search", query="create a charge on the payment gateway")["items"]
    assert "external:gateway#POST /v1/charges" in {i["key"] for i in hits}


def test_UC36_refresh_keeps_unchanged_sources_retires_removed_sections_and_drops_failing_ones(acme_copy: Env, site: Site) -> None:
    ingest(acme_copy.service, "acme", ingest_args(acme_copy, "payments-guide", url(site, "/guide.html")))
    before = sections(acme_copy, "doc:external:payments-guide#")
    counts = ("SELECT (SELECT COUNT(*) FROM node_revisions), (SELECT COUNT(*) FROM chunks), (SELECT COUNT(*) FROM chunk_vectors),"
              " (SELECT value FROM meta WHERE key = 'vector_epoch')")
    written = tuple(acme_copy.sql(counts)[0])
    assert refresh(acme_copy.service, "acme")["not_modified"] == 1
    assert site.seen[-1].get("If-None-Match") == '"v1"' and tuple(acme_copy.sql(counts)[0]) == written
    changed = PAGE.replace("<h2>Retry schedule</h2>", "<h2>Idempotency keys</h2><p>Send an Idempotency-Key header on every charge so a"
                           " retried request never charges the customer twice.</p><h2>Retry schedule</h2>")
    site.pages["/guide.html"] = (200, '"v2"', changed.replace("<h2>Webhook signatures</h2>", "<h2>Signed webhooks</h2>"))
    assert refresh(acme_copy.service, "acme")["updated"] == 1
    after = sections(acme_copy, "doc:external:payments-guide#")
    retry = next(k for k in before if k.endswith("Retry schedule"))
    assert after[retry] == before[retry]
    assert not any(k.endswith("Webhook signatures") for k in after) and any(k.endswith("Idempotency keys") for k in after)
    site.pages["/guide.html"] = (500, "", "down")
    assert [refresh(acme_copy.service, "acme")[k] for k in ("failed", "failed", "removed")] == [1, 1, 1]
    assert sections(acme_copy, "doc:external:payments-guide") == {}
    assert acme_copy.sql("SELECT COUNT(*) FROM chunks c JOIN nodes n ON n.current_rev = c.revision_id"
                         " WHERE n.canonical_key LIKE 'doc:external:%'")[0][0] == 0
    assert run_doctor(acme_copy.service, "acme") == []


def test_UC36_a_local_file_with_a_ttl_disappears_when_it_expires(acme_copy: Env, tmp_path: Path) -> None:
    notes = tmp_path / "vendor-notes.md"
    notes.write_text("# Vendor notes\n\n## Quota\n\nThe geocoding vendor allows 50 requests per second per API key.\n", encoding="utf-8")
    result = ingest(acme_copy.service, "acme", ingest_args(acme_copy, "vendor-notes", str(notes), ttl_hours=1))
    assert result["locator"] == "external:vendor-notes" and result["expires_at"]
    query = "how many requests per second does the geocoding vendor allow"
    assert any((i["key"] or "").startswith("doc:external:vendor-notes") for i in acme_copy.tool("omni_search", query=query)["items"])
    acme_copy.advance(1)
    assert not any((i["key"] or "").startswith("doc:external:vendor-notes") for i in acme_copy.tool("omni_search", query=query)["items"])
    assert refresh(acme_copy.service, "acme")["expired"] == 1
    assert acme_copy.sql("SELECT state FROM extraction_units WHERE locator = 'external:vendor-notes'")[0][0] == "deleted"
    assert run_doctor(acme_copy.service, "acme") == []


def test_UC36_a_yaml_openapi_spec_is_ingested_like_json(acme_copy: Env, tmp_path: Path) -> None:
    spec = tmp_path / "gateway.yaml"
    spec.write_text(SPEC_YAML, encoding="utf-8")
    result = ingest(acme_copy.service, "acme", ingest_args(acme_copy, "gateway-yaml", str(spec)))
    assert result["kind"] == "openapi" and result["nodes"] == 3
    assert set(sections(acme_copy, "external:gateway-yaml#")) == {"external:gateway-yaml#POST /v1/charges", "external:gateway-yaml#GET /v1/refunds/{id}"}
    assert "amount_cents" in acme_copy.tool("omni_get", id="external:gateway-yaml#POST /v1/charges")["body"]
