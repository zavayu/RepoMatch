"""Build and serve a local embedding index for a repository snapshot"""

import argparse
import hashlib
import logging
import os
import re
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = PROJECT_ROOT / "data/repositories.jsonl"
# Pin the model revision and weights so indexing and search use the same encoder
MODEL = "BAAI/bge-small-en-v1.5"
MODEL_SOURCE = "Qdrant/bge-small-en-v1.5-onnx-Q"
MODEL_REVISION = "aa8f8b060edb00e03bfdd08813a2949946c8ba55"
MODEL_SHA256 = "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431"
MODEL_FILES = (
    "model_optimized.onnx", "config.json", "tokenizer.json",
    "tokenizer_config.json", "special_tokens_map.json",
)
# BGE expects this instruction on search queries and embeds repository text as-is
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
DIMENSIONS = 384
# Bump when the embedded text or model inputs change
INDEX_VERSION = 1
logger = logging.getLogger(__name__)


def document_text(name, description, topics, readme):
    # Strip code blocks, badges, and markup so the excerpt focuses on project prose
    readme = re.sub(r"```[\s\S]*?```|<!--[\s\S]*?-->", " ", readme[:7000])
    readme = re.sub(r"!?\[[^\]]*\]\([^)]*\)|<[^>\n]*>|https?://\S+", " ", readme)
    excerpt = " ".join(readme.split())[:700]
    # Embed the project name without its owner and split hyphenated or underscored names
    project = name.rsplit("/", 1)[-1].replace("-", " ").replace("_", " ")
    return " ".join((project, description, " ".join(map(str, topics)), excerpt)).strip() or name


def file_digest(path):
    # Hash the file without loading the whole snapshot or model into memory
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def artifact_paths(dataset):
    root = Path(os.environ.get("REPOMATCH_SEMANTIC_DIR", PROJECT_ROOT / "data/working/semantic"))
    # Give each snapshot its own index while sharing the pinned model across snapshots
    index = root / f"v{INDEX_VERSION}-{MODEL_REVISION[:12]}-{file_digest(dataset)}.npz"
    return root / f"model-{MODEL_REVISION[:12]}", index


def load_model(model_dir):
    # Defer importing the inference runtime until an index needs it
    from fastembed import TextEmbedding

    if not all((model_dir / name).is_file() for name in MODEL_FILES):
        raise ValueError(f"Embedding model files are missing in {model_dir}. Run python -m repomatch.semantic.")
    if file_digest(model_dir / MODEL_FILES[0]) != MODEL_SHA256:
        raise ValueError(f"Unexpected embedding model weights in {model_dir}.")
    # Load the downloaded model once with two CPU threads
    return TextEmbedding(MODEL, specific_model_path=str(model_dir), threads=2)


def download_model(model_dir):
    model_dir.mkdir(parents=True, exist_ok=True)
    if not (model_dir / MODEL_FILES[0]).is_file():
        print(f"Downloading {MODEL}...", flush=True)
    base_url = f"https://huggingface.co/{MODEL_SOURCE}/resolve/{MODEL_REVISION}"
    # Reuse existing files so a retry can pick up after an interrupted download
    for name in MODEL_FILES:
        target = model_dir / name
        if target.is_file():
            continue
        temporary_path = None
        try:
            # Write to a temporary file so a partial download cannot look complete
            with urlopen(f"{base_url}/{name}?download=true", timeout=30) as source:
                with NamedTemporaryFile(dir=model_dir, delete=False) as temporary:
                    temporary_path = Path(temporary.name)
                    copyfileobj(source, temporary)
            # Check the weights before putting them at the path the loader uses
            if name == MODEL_FILES[0] and file_digest(temporary_path) != MODEL_SHA256:
                raise ValueError("Downloaded embedding model failed checksum verification.")
            temporary_path.replace(target)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)


def normalize(vectors):
    # Scale each vector to unit length so a dot product gives cosine similarity
    vectors = np.asarray(vectors, dtype=np.float32)
    return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), 1e-12)


class SemanticIndex:
    def __init__(self, model, vectors, names):
        self.model = model
        self.vectors = vectors
        self.names = names

    @classmethod
    def load(cls, dataset, repos):
        model_dir, index_path = artifact_paths(dataset)
        # Let the caller use BM25 when no index exists for this snapshot
        if not index_path.is_file():
            logger.info("No semantic index for %s. Run python -m repomatch.semantic to build it.", dataset)
            return None

        names = [repo["name"] for repo in repos]
        # Confirm each vector row belongs to the repository at the same position
        with np.load(index_path, allow_pickle=False) as index:
            vectors = index["vectors"]
            if index["names"].tolist() != names or vectors.shape != (len(names), DIMENSIONS):
                raise ValueError(f"Embedding index does not match {dataset}. Rebuild it with python -m repomatch.semantic.")
        if vectors.dtype != np.float32 or not np.isfinite(vectors).all():
            raise ValueError(f"Invalid embedding vectors in {index_path}. Rebuild the index.")
        return cls(load_model(model_dir), vectors, names)

    def nearest(self, query, *, limit, minimum_similarity):
        # Embed the query once and compare it with every precomputed repository vector
        vector = next(self.model.embed([QUERY_PREFIX + query], batch_size=1))
        similarities = self.vectors @ normalize(vector)
        # Apply the cutoff and break score ties consistently by repository name
        candidates = sorted(
            (int(i) for i in np.flatnonzero(similarities > minimum_similarity)),
            key=lambda i: (-similarities[i], self.names[i]),
        )[:limit]
        return {i: float(similarities[i]) for i in candidates}


def write_index(index_path, repos, vectors):
    # Replace the index only after the new archive has been written in full
    with NamedTemporaryFile(dir=index_path.parent, suffix=".npz", delete=False) as temporary:
        temp_path = Path(temporary.name)
    try:
        np.savez(temp_path, names=[repo["name"] for repo in repos], vectors=vectors)
        temp_path.replace(index_path)
    finally:
        temp_path.unlink(missing_ok=True)


def main():
    from dotenv import load_dotenv
    from repomatch.recommender import load_repositories

    # Read the same dataset configuration as the API and let an explicit path override it
    load_dotenv(PROJECT_ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=os.environ.get("REPOMATCH_DATASET", str(DEFAULT_DATASET)))
    dataset = parser.parse_args().dataset
    model_dir, index_path = artifact_paths(dataset)
    download_model(model_dir)
    model = load_model(model_dir)
    repos = load_repositories(dataset)
    # Embed documents in batches and save the normalized vectors in repository order
    documents = [repo["semantic_text"] for repo in repos]
    print(f"Embedding {len(documents):,} repositories from {dataset}...", flush=True)
    vectors = normalize(list(model.embed(documents, batch_size=24)))
    write_index(index_path, repos, vectors)
    print(f"Saved {index_path}")


if __name__ == "__main__":
    main()
