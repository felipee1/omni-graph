import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import MODELS, ROOT, Env

POLYGLOT = ROOT / "fixtures" / "polyglot"
STALENESS = [
    ("orders-svc:internal/store/store.go#Store.Find", "orders-svc/internal/store/store.go",
     ("\treturn s.rows[id], nil\n", "\t// look the row up\n\treturn s.rows[id] , nil\n"), ("s.rows[id] , nil", "s.rows[\"default\"] , nil")),
    ("billing:src/main/java/com/acme/billing/InvoiceRepository.java#InvoiceRepository.find",
     "billing/src/main/java/com/acme/billing/InvoiceRepository.java",
     ("        return rows.get(id);\n", "        // cached lookup\n        return rows.get( id );\n"), ("rows.get( id )", "rows.remove( id )")),
    ("shipping:src/main/kotlin/com/acme/shipping/Shipping.kt#Rates.price", "shipping/src/main/kotlin/com/acme/shipping/Shipping.kt",
     ("= shipment.weightGrams * 3L\n", "=\n        shipment.weightGrams * 3L // per gram\n"), ("* 3L //", "* 4L //")),
    ("ledger:Controllers/LedgerController.cs#Journal.Lookup", "ledger/Controllers/LedgerController.cs",
     ("=> new Entry(id, 0);", "=> new Entry(id,   0); // empty"), ("new Entry(id,   0)", "new Entry(id,   1)")),
    ("pricing:src/rates.cpp#Rates.rate", "pricing/src/rates.cpp",
     ("  return grams * 0.01;\n", "  // linear\n  return grams *   0.01;\n"), ("*   0.01", "*   0.02")),
    ("inventory:src/store.rs#Stock.level", "inventory/src/store.rs",
     ("        self.units\n", "        // current level\n        self.units\n"), ("        self.units\n", "        self.units + 1\n")),
]


def build_poly(base: Path) -> Env:
    names = sorted(p.name for p in POLYGLOT.iterdir() if p.is_dir())
    for name in names:
        shutil.copytree(POLYGLOT / name, base / "repos" / name)
    (base / "home").mkdir()
    (base / "home" / "config.toml").write_text(f'profile = "en"\nmodels_dir = "{MODELS.as_posix()}"\n', encoding="utf-8")
    env = Env(base)
    env.service.add([base / "repos" / name for name in names], "poly")
    return env


@pytest.fixture(scope="module")
def poly(tmp_path_factory: pytest.TempPathFactory) -> Env:
    return build_poly(tmp_path_factory.mktemp("polyglot"))


def edge(env: Env, src: str, predicate: str, dst: str) -> bool:
    return bool(env.sql("SELECT 1 FROM edges e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst WHERE s.canonical_key = ?"
                        " AND e.predicate = ? AND d.canonical_key = ? AND e.state = 'active'", src, predicate, dst, env="poly"))


def active_keys(env: Env, kind: str) -> set[str]:
    return {r[0] for r in env.sql("SELECT canonical_key FROM nodes WHERE state = 'active' AND kind = ?", kind, env="poly")}


def claim(env: Env, statement: str, anchor: str, session: str) -> str:
    draft = {"statement": statement, "anchors": [anchor]}
    proposal = env.call("omni_propose_knowledge", workspace="billing", draft=draft, session_id=session)
    result = env.call("omni_commit_knowledge", workspace="billing", proposal_id=proposal["proposal_id"], session_id=session,
                      ops=[{"op": "CREATE", "confirmed": False}])
    return str(result["results"][0]["id"])


def hidden_grammar(env: Env, module: str, *args: str) -> dict[str, object]:
    code = f"import sys; sys.modules[{module!r}] = None; from omni.cli import main; sys.exit(main({list(args)!r}))"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8",
                          env=dict(os.environ, OMNI_HOME=str(env.home)), timeout=300)
    assert done.returncode == 0, done.stderr
    return dict(json.loads(done.stdout))


def test_UC37_javascript_files_index_through_the_typescript_extractor(poly: Env) -> None:
    keys = active_keys(poly, "symbol")
    assert {"web-js:src/api.js#fetchOrders", "web-js:src/api.js#formatTotal", "web-js:src/app.jsx#OrdersPage",
            "web-js:lib/report.mjs#Report.render"} <= keys
    assert not any(k.startswith("web-js:lib/report.min.js") for k in keys)
    assert edge(poly, "web-js:src/app.jsx#OrdersPage", "calls", "web-js:src/api.js#fetchOrders")
    assert edge(poly, "web-js:lib/report.mjs#Report.render", "calls", "web-js:src/api.js#formatTotal")


def test_UC37_six_languages_yield_symbols_calls_and_imports(poly: Env) -> None:
    assert {"orders-svc:internal/store/store.go#Store", "orders-svc:internal/store/store.go#Store.Find", "orders-svc:internal/store/store.go#Finder",
            "billing:src/main/java/com/acme/billing/InvoiceRepository.java#InvoiceRepository.Invoice",
            "shipping:src/main/kotlin/com/acme/shipping/Shipping.kt#Rates", "shipping:src/main/kotlin/com/acme/shipping/Shipping.kt#slug",
            "ledger:Controllers/LedgerController.cs#Entry", "ledger:Controllers/LedgerController.cs#Journal.Total",
            "pricing:include/pricing/rates.hpp#Rates", "pricing:src/rates.cpp#Rates.rate",
            "inventory:src/store.rs#Reserve", "inventory:src/store.rs#Stock.reserve"} <= active_keys(poly, "symbol")
    assert edge(poly, "orders-svc:cmd/server/main.go#listOrders", "calls", "orders-svc:internal/store/store.go#New")
    assert edge(poly, "billing:src/main/java/com/acme/billing/BillingController.java#BillingController.getInvoice", "calls",
                "billing:src/main/java/com/acme/billing/InvoiceRepository.java#InvoiceRepository.find")
    assert edge(poly, "ledger:Controllers/LedgerController.cs#LedgerController.Get", "calls", "ledger:Controllers/LedgerController.cs#Journal.Lookup")
    assert edge(poly, "pricing:src/rates.cpp", "imports", "pricing:include/pricing/rates.hpp")
    assert edge(poly, "inventory:src/main.rs", "imports", "inventory:src/store.rs")
    assert edge(poly, "orders-svc:internal/grpcserver/server.go", "imports", "orders-svc:internal/store/store.go")


def test_UC37_formatting_keeps_claims_and_logic_edits_stale_them_in_every_language(tmp_path: Path) -> None:
    env = build_poly(tmp_path)
    claims = {anchor: claim(env, f"Claim {index}: {anchor.split('#')[1]} is part of the {path.split('/')[0]} public surface.", anchor,
                            f"s-{index}") for index, (anchor, path, _, _) in enumerate(STALENESS)}
    for _, path, (old, new), _ in STALENESS:
        env.edit(path, old, new)
    env.service.sync("poly")
    assert {env.call("omni_get", workspace="billing", id=c)["state"] for c in claims.values()} <= {"proposed", "active"}
    for _, path, _, (old, new) in STALENESS:
        env.edit(path, old, new)
    env.service.sync("poly")
    assert {a: env.call("omni_get", workspace="billing", id=c)["state"] for a, c in claims.items()} == dict.fromkeys(claims, "stale")


def test_UC37_a_missing_grammar_is_skipped_and_reported(tmp_path: Path) -> None:
    env = build_poly(tmp_path)
    shutil.copytree(POLYGLOT / "inventory", tmp_path / "repos" / "inventory-copy")
    hidden_grammar(env, "tree_sitter_rust", "add", str(tmp_path / "repos" / "inventory-copy"), "--env", "norust")
    assert not env.sql("SELECT 1 FROM nodes WHERE canonical_key LIKE 'inventory-copy:src/%.rs%'", env="norust")
    doctor = hidden_grammar(env, "tree_sitter_rust", "doctor", "--env", "norust")
    assert doctor["grammars"] == {"go": True, "java": True, "kotlin": True, "csharp": True, "cpp": True, "rust": False}


def test_UC38_openapi_operations_are_contracts_that_code_links_to(poly: Env) -> None:
    contracts = active_keys(poly, "contract")
    assert {"http:GET:/v1/orders", "http:POST:/v1/refunds/{}", "http:GET:/v1/orders/{}/notes"} <= contracts
    assert edge(poly, "orders-svc:openapi.yaml#GET /v1/orders", "specifies", "http:GET:/v1/orders")
    assert edge(poly, "orders-svc:openapi.yaml#POST /v1/refunds/{refundId}", "specifies", "http:POST:/v1/refunds/{}")
    assert edge(poly, "web-js:src/api.js#refund", "consumes", "http:POST:/v1/refunds/{}")
    assert not poly.sql("SELECT 1 FROM edges e JOIN nodes d ON d.id = e.dst WHERE e.predicate = 'specifies' AND d.canonical_key LIKE '%loyalty%'", env="poly")


def test_UC38_grpc_and_http_contracts_link_six_languages_without_decoys(poly: Env) -> None:
    get, cancel = "grpc:acme.orders.v1.Orders/GetOrder", "grpc:acme.orders.v1.Orders/CancelOrder"
    assert edge(poly, "orders-svc:proto/orders.proto#Orders.GetOrder", "specifies", get)
    assert edge(poly, "orders-svc:internal/grpcserver/server.go#server.GetOrder", "exposes", get)
    assert edge(poly, "pricing:src/cancel_service.cpp#CancelService.CancelOrder", "exposes", cancel)
    for consumer in ("billing:src/main/java/com/acme/billing/OrdersGateway.java#OrdersGateway.order", "ledger:OrdersReader.cs#OrdersReader.Read",
                     "inventory:src/main.rs#check_order"):
        assert edge(poly, consumer, "consumes", get)
    assert edge(poly, "shipping:src/main/kotlin/com/acme/shipping/Shipping.kt#OrdersCanceller.cancel", "consumes", cancel)
    routes = {("billing:src/main/java/com/acme/billing/BillingController.java#BillingController.getInvoice", "http:GET:/v1/invoices/{}"),
              ("billing:src/main/java/com/acme/billing/BillingController.java#BillingController.createInvoice", "http:POST:/v1/invoices"),
              ("ledger:Controllers/LedgerController.cs#LedgerController.Get", "http:GET:/v1/ledger/{}"),
              ("orders-svc:cmd/server/main.go#main", "http:GET:/v1/orders"),
              ("shipping:src/main/kotlin/com/acme/shipping/Shipping.kt#module", "http:GET:/v1/shipments/{}"),
              ("inventory:src/main.rs#app", "http:GET:/v1/stock/{}")}
    assert all(edge(poly, src, "exposes", dst) for src, dst in routes)
    assert edge(poly, "billing:src/main/java/com/acme/billing/OrdersGateway.java#OrdersGateway.orders", "consumes", "http:GET:/v1/orders")
    grpc = {k for k in active_keys(poly, "contract") if k.startswith("grpc:")}
    assert grpc == {get, cancel}
    linked = poly.sql("SELECT s.canonical_key, d.canonical_key FROM edges e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst"
                      " WHERE e.predicate = 'consumes' AND e.state = 'active' AND d.id IN (SELECT dst FROM edges WHERE predicate = 'exposes')", env="poly")
    assert {r[0].split("#")[1] for r in linked} == {"OrdersGateway.order", "OrdersGateway.orders", "OrdersReader.Read", "check_order", "OrdersCanceller.cancel"}


def test_UC38_deleting_the_spec_removes_spec_only_contracts(poly: Env) -> None:
    spec = poly.repo("orders-svc") / "openapi.yaml"
    text = spec.read_text(encoding="utf-8")
    spec.unlink()
    try:
        poly.service.sync("poly")
        left = active_keys(poly, "contract")
        assert "http:POST:/v1/refunds/{}" in left
        assert "http:GET:/v1/orders/{}/notes" not in left
        assert not poly.sql("SELECT 1 FROM edges WHERE predicate = 'specifies' AND state = 'active' AND src IN"
                            " (SELECT id FROM nodes WHERE canonical_key LIKE 'orders-svc:openapi.yaml%')", env="poly")
    finally:
        spec.write_text(text, encoding="utf-8", newline="\n")
        poly.service.sync("poly")


def test_UC41_impact_on_an_openapi_operation_lists_its_spec_section(poly: Env) -> None:
    report = poly.call("omni_impact", workspace="orders-svc", target="http:GET:/v1/orders", depth=1)
    assert {"path": "openapi.yaml", "title": "GET /v1/orders"} in [{k: s[k] for k in ("path", "title")} for s in report["schemas"]]
    assert all(d["path"] and "signature" in d for group in report["known"].values() for d in group)
