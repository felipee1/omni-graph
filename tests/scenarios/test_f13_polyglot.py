import shutil

import pytest

from tests.conftest import MODELS, ROOT, Env

POLYGLOT = ROOT / "fixtures" / "polyglot"


@pytest.fixture(scope="module")
def poly(tmp_path_factory: pytest.TempPathFactory) -> Env:
    base = tmp_path_factory.mktemp("polyglot")
    names = sorted(p.name for p in POLYGLOT.iterdir() if p.is_dir())
    for name in names:
        shutil.copytree(POLYGLOT / name, base / "repos" / name)
    (base / "home").mkdir()
    (base / "home" / "config.toml").write_text(f'profile = "en"\nmodels_dir = "{MODELS.as_posix()}"\n', encoding="utf-8")
    env = Env(base)
    env.service.add([base / "repos" / name for name in names], "poly")
    return env


def edge(env: Env, src: str, predicate: str, dst: str) -> bool:
    return bool(env.sql("SELECT 1 FROM edges e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst WHERE s.canonical_key = ?"
                        " AND e.predicate = ? AND d.canonical_key = ? AND e.state = 'active'", src, predicate, dst, env="poly"))


def test_UC37_javascript_files_index_through_the_typescript_extractor(poly: Env) -> None:
    keys = {r[0] for r in poly.sql("SELECT canonical_key FROM nodes WHERE state = 'active'", env="poly")}
    assert {"web-js:src/api.js#fetchOrders", "web-js:src/api.js#formatTotal", "web-js:src/app.jsx#OrdersPage",
            "web-js:lib/report.mjs#Report.render"} <= keys
    assert not any(k.startswith("web-js:lib/report.min.js") for k in keys)
    assert edge(poly, "web-js:src/app.jsx#OrdersPage", "calls", "web-js:src/api.js#fetchOrders")
    assert edge(poly, "web-js:lib/report.mjs#Report.render", "calls", "web-js:src/api.js#formatTotal")


def test_UC38_openapi_operations_are_contracts_that_code_links_to(poly: Env) -> None:
    contracts = {r[0] for r in poly.sql("SELECT canonical_key FROM nodes WHERE kind = 'contract' AND state = 'active'", env="poly")}
    assert {"http:GET:/v1/orders", "http:POST:/v1/refunds/{}"} <= contracts
    assert edge(poly, "orders-svc:openapi.yaml#GET /v1/orders", "specifies", "http:GET:/v1/orders")
    assert edge(poly, "orders-svc:openapi.yaml#POST /v1/refunds/{refundId}", "specifies", "http:POST:/v1/refunds/{}")
    assert edge(poly, "web-js:src/api.js#refund", "consumes", "http:POST:/v1/refunds/{}")
    assert not poly.sql("SELECT 1 FROM edges e JOIN nodes d ON d.id = e.dst WHERE e.predicate = 'specifies' AND d.canonical_key LIKE '%loyalty%'", env="poly")
    spec = poly.repo("orders-svc") / "openapi.yaml"
    text = spec.read_text(encoding="utf-8")
    spec.unlink()
    try:
        poly.service.sync("poly")
        left = {r[0] for r in poly.sql("SELECT canonical_key FROM nodes WHERE kind = 'contract' AND state = 'active'", env="poly")}
        assert "http:GET:/v1/orders" not in left
        assert "http:POST:/v1/refunds/{}" in left
    finally:
        spec.write_text(text, encoding="utf-8", newline="\n")
        poly.service.sync("poly")
