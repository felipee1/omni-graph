import hashlib
import urllib.request
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np
import onnxruntime as ort
from numpy.typing import NDArray
from tokenizers import Encoding, Tokenizer

Matrix = NDArray[np.float32]


@dataclass(frozen=True)
class ModelSpec:
    name: str
    repo: str
    revision: str
    onnx: str
    onnx_sha256: str
    tokenizer_sha256: str
    pooling: str = "cls"
    query_prefix: str = ""
    passage_prefix: str = ""


@dataclass(frozen=True)
class Profile:
    name: str
    embedder: ModelSpec
    reranker: ModelSpec


BGE_SMALL = ModelSpec(
    "bge-small-en-v1.5", "Xenova/bge-small-en-v1.5", "ea104dacec62c0de699686887e3f920caeb4f3e3",
    "onnx/model_quantized.onnx", "6c9c6101a956d62dfb5e7190c538226c0c5bb9cb27b651234b6df063ee7dbfe4",
    "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    query_prefix="Represent this sentence for searching relevant passages: ",
)
E5_SMALL = ModelSpec(
    "multilingual-e5-small", "Xenova/multilingual-e5-small", "761b726dd34fb83930e26aab4e9ac3899aa1fa78",
    "onnx/model_quantized.onnx", "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
    "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    pooling="mean", query_prefix="query: ", passage_prefix="passage: ",
)
MINILM_RERANK = ModelSpec(
    "ms-marco-MiniLM-L-6-v2", "Xenova/ms-marco-MiniLM-L-6-v2", "a09144355adeed5f58c8ed011d209bf8ee5a1fec",
    "onnx/model_quantized.onnx", "e9d8ebf845c413e981c175bfe49a3bfa9b3dcce2a3ba54875ee5df5a58639fbe",
    "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
)
MMARCO_RERANK = ModelSpec(
    "mmarco-mMiniLMv2-L12-H384-v1", "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", "1427fd652930e4ba29e8149678df786c240d8825",
    "onnx/model_quint8_avx2.onnx", "6c2513767fb63d008a4377bef7a7a3555433d9436342bb53e35a3a72ffc52d4b",
    "62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626",
)
PROFILES = {
    "en": Profile("en", BGE_SMALL, MINILM_RERANK),
    "multilingual": Profile("multilingual", E5_SMALL, MMARCO_RERANK),
}
MAX_TOKENS = 512


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch(spec: ModelSpec, models_dir: Path, remote: str, expected: str) -> Path:
    target = models_dir / spec.name / Path(remote).name
    if target.exists() and sha256(target) == expected:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    url = f"https://huggingface.co/{spec.repo}/resolve/{spec.revision}/{remote}"
    urllib.request.urlretrieve(url, partial)
    if sha256(partial) != expected:
        partial.unlink()
        raise ValueError(f"checksum mismatch for {spec.name}/{remote}")
    partial.replace(target)
    return target


def ensure(spec: ModelSpec, models_dir: Path) -> tuple[Path, Path]:
    model = fetch(spec, models_dir, spec.onnx, spec.onnx_sha256)
    tokenizer = fetch(spec, models_dir, "tokenizer.json", spec.tokenizer_sha256)
    return model, tokenizer


class OnnxModel:
    def __init__(self, spec: ModelSpec, models_dir: Path) -> None:
        model_path, tokenizer_path = ensure(spec, models_dir)
        self.spec = spec
        self.tokenizer = Tokenizer.from_file(str(tokenizer_path))
        self.tokenizer.enable_truncation(MAX_TOKENS)
        self.tokenizer.enable_padding()
        self.counter = Tokenizer.from_file(str(tokenizer_path))
        options = ort.SessionOptions()
        options.log_severity_level = 3
        self.session = ort.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}

    def run(self, encodings: list[Encoding]) -> tuple[Matrix, NDArray[np.int64]]:
        ids = np.array([e.ids for e in encodings], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encodings], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.array([e.type_ids for e in encodings], dtype=np.int64)
        output = self.session.run(None, feed)[0]
        return np.asarray(output, dtype=np.float32), mask


class Embedder(OnnxModel):
    def embed(self, texts: list[str], query: bool = False, batch: int = 32) -> Matrix:
        prefix = self.spec.query_prefix if query else self.spec.passage_prefix
        order = np.argsort([len(t) for t in texts], kind="stable")
        ordered = [prefix + texts[i] for i in order]
        parts = [self.embed_batch(ordered[i : i + batch]) for i in range(0, len(ordered), batch)]
        if not parts:
            return np.zeros((0, 384), dtype=np.float32)
        result = np.empty_like(np.vstack(parts))
        result[order] = np.vstack(parts)
        return result

    def embed_batch(self, texts: list[str]) -> Matrix:
        hidden, mask = self.run(self.tokenizer.encode_batch(texts))
        if self.spec.pooling == "mean":
            weights = mask[:, :, None].astype(np.float32)
            pooled: Matrix = np.asarray(
                (hidden * weights).sum(axis=1) / np.maximum(weights.sum(axis=1), 1.0), dtype=np.float32
            )
        else:
            pooled = hidden[:, 0, :]
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        return np.asarray(pooled / np.maximum(norms, 1e-12), dtype=np.float32)

    def count_tokens(self, text: str) -> int:
        return len(self.counter.encode(text, add_special_tokens=False).ids)


class Reranker(OnnxModel):
    def score(self, query: str, passages: list[str]) -> NDArray[np.float32]:
        if not passages:
            return np.zeros(0, dtype=np.float32)
        logits, _ = self.run(self.tokenizer.encode_batch([(query, p) for p in passages]))
        return np.asarray(logits.reshape(len(passages), -1)[:, 0], dtype=np.float32)


@cache
def embedder(profile: str, models_dir: Path) -> Embedder:
    return Embedder(PROFILES[profile].embedder, models_dir)


@cache
def reranker(profile: str, models_dir: Path) -> Reranker:
    return Reranker(PROFILES[profile].reranker, models_dir)
