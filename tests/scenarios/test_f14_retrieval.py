from pathlib import Path
from typing import Any

import pytest

from tests.conftest import MODELS, Env

FRAMES = '''class FrameError(Exception):
    pass


def pack_header(level, payload):
    if level > 9:
        raise ValueError("unsupported compression level for the frame header")
    return bytes([level]) + payload


def decode_frame(blob):
    if blob[:2] != b"FR":
        raise FrameError("bad header magic")
    return blob[2:]


def drain(items):
    watermark = "spool exceeded the watermark before flushing"
    if len(items) > 4096:
        items = items[:4096]
    return bytes(items), watermark
'''
TESTS = '''from codec.frames import pack_header


def test_pack_header_rejects_unsupported_compression_level():
    try:
        pack_header(12, b"")
    except ValueError as error:
        assert "unsupported compression level" in str(error)
'''
TEMPLATE = "## Bug report\n\nDescribe the error, for example an unsupported compression level, and paste the traceback.\n"
PROSE = ("Our nightly export job started misbehaving after we upgraded the deployment last week, and several people on the "
         "team noticed that dashboards load slowly while the queue keeps growing. ")


def build(base: Path) -> Env:
    repo = base / "repos" / "codec"
    (repo / "codec").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / ".github").mkdir()
    (repo / "codec" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "codec" / "frames.py").write_text(FRAMES, encoding="utf-8")
    (repo / "tests" / "test_frames.py").write_text(TESTS, encoding="utf-8")
    (repo / ".github" / "ISSUE_TEMPLATE.md").write_text(TEMPLATE, encoding="utf-8")
    (base / "home").mkdir()
    (base / "home" / "config.toml").write_text(f'profile = "en"\nmodels_dir = "{MODELS.as_posix()}"\n', encoding="utf-8")
    env = Env(base)
    env.service.add([repo], "codec")
    return env


@pytest.fixture(scope="module")
def codec(tmp_path_factory: pytest.TempPathFactory) -> Env:
    return build(tmp_path_factory.mktemp("codec"))


def search(env: Env, query: str) -> dict[str, Any]:
    return env.tool("omni_search", workspace="codec", query=query, limit=50)


def titles(result: dict[str, Any]) -> list[str]:
    return [str(i["title"]) for i in result["items"]]


def test_UC39_strings_in_function_bodies_survive_the_reranker_on_undocumented_functions(codec: Env) -> None:
    found = search(codec, "spool exceeded the watermark before flushing")["items"]
    assert "drain" in [str(i["title"]) for i in found[:3]]
    assert "watermark" not in str(codec.sql("SELECT c.text FROM chunks c JOIN nodes n ON n.current_rev = c.revision_id"
                                            " WHERE n.title = 'drain'", env="codec")[0][0])


def test_UC39_tests_and_templates_do_not_crowd_out_production_code_unless_asked(codec: Env) -> None:
    bug = search(codec, "Saving crashes with an error: unsupported compression level for the frame header")
    paths = [str(i["path"]) for i in bug["items"]]
    assert bug["items"][0]["title"] == "pack_header"
    assert all(not p.startswith(("codec/tests/", "codec/.github/")) for p in paths[:1])
    asked = search(codec, "which tests cover the unsupported compression level check in pack_header")
    assert any(str(i["path"]).startswith("codec/tests/") for i in asked["items"][:3])
    assert "pack_header" in titles(asked)
    assert codec.sql("SELECT 1 FROM edges e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst WHERE e.predicate = 'calls'"
                     " AND s.title = 'test_pack_header_rejects_unsupported_compression_level' AND d.title = 'pack_header'", env="codec")


def test_UC39_a_long_query_keeps_the_traceback_at_its_end(codec: Env) -> None:
    trace = ('\nTraceback (most recent call last):\n  File "codec/frames.py", line 17, in decode_frame\n'
             '    raise FrameError("bad header magic")\ncodec.frames.FrameError: bad header magic\n')
    query = (PROSE * 30)[:4000 - len(trace)] + trace
    assert len(query) == 4000
    assert "decode_frame" in titles(search(codec, query))[:3]
