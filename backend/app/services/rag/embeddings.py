from dataclasses import dataclass
from functools import lru_cache
import hashlib
import logging
import math
from pathlib import Path
import re

from app.core.config import get_settings

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 384
TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", re.IGNORECASE)


@dataclass
class EmbeddingBatch:
    vectors: list[list[float]]
    provider_mode: str
    model_name: str
    dimension: int = EMBEDDING_DIM


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return [0.0] * len(vec)
    return [v / norm for v in vec]


def _deterministic_projection_vector(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Deterministic 384-d n-gram/token projection fallback when HuggingFace model is unavailable locally."""
    vec = [0.0] * dim
    lowered = text.lower().strip()
    if not lowered:
        return vec

    features: list[tuple[str, float]] = []
    tokens = TOKEN_RE.findall(lowered)
    for tok in tokens:
        features.append((f"w:{tok}", 2.0))
        if len(tok) > 5 and tok.endswith("ing"):
            features.append((f"w:{tok[:-3]}", 1.5))
        elif len(tok) > 4 and tok.endswith("ed"):
            features.append((f"w:{tok[:-2]}", 1.2))
            features.append((f"w:{tok[:-1]}", 1.2))
        elif len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
            features.append((f"w:{tok[:-1]}", 1.5))
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                features.append((f"c3:{tok[i:i+3]}", 0.6))

    for i in range(len(tokens) - 1):
        features.append((f"bg:{tokens[i]}_{tokens[i+1]}", 1.4))

    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign * weight

    return _l2_normalize(vec)


def _is_hf_model_cached(model_name: str) -> bool:
    cache_dir_name = "models--" + model_name.replace("/", "--")
    hub_dir = Path.home() / ".cache" / "huggingface" / "hub" / cache_dir_name
    return hub_dir.is_dir()


class EmbeddingService:
    """Embedding adapter preferring SentenceTransformers with explicit deterministic fallback."""

    def __init__(
        self,
        model_name: str,
        provider_setting: str = "auto",
        allow_download: bool = False,
    ) -> None:
        self.model_name = model_name
        self.provider_setting = provider_setting
        self.allow_download = allow_download
        self._st_model = None
        self._load_attempted = False
        self._provider_mode = "uninitialized"

    def _ensure_model(self) -> None:
        if self._load_attempted:
            return
        self._load_attempted = True

        if self.provider_setting == "deterministic_fallback":
            self._provider_mode = "deterministic_local_fallback"
            return

        if (
            self.provider_setting == "auto"
            and not self.allow_download
            and not _is_hf_model_cached(self.model_name)
        ):
            self._provider_mode = "deterministic_local_fallback"
            logger.info(
                "SentenceTransformer model '%s' not found in local HuggingFace cache; "
                "using explicit deterministic_local_fallback",
                self.model_name,
            )
            return

        try:
            from sentence_transformers import SentenceTransformer

            self._st_model = SentenceTransformer(
                self.model_name,
                local_files_only=not self.allow_download,
            )
            self._provider_mode = "sentence_transformers"
            logger.info("Loaded SentenceTransformer model: %s", self.model_name)
        except Exception as exc:  # noqa: BLE001
            self._st_model = None
            self._provider_mode = "deterministic_local_fallback"
            logger.warning(
                "SentenceTransformer (%s) failed to load (%s); using explicit deterministic_local_fallback",
                self.model_name,
                exc,
            )

    @property
    def provider_mode(self) -> str:
        self._ensure_model()
        return self._provider_mode

    def embed_texts(self, texts: list[str]) -> EmbeddingBatch:
        self._ensure_model()
        if self._st_model is not None and texts:
            raw_vectors = self._st_model.encode(
                texts, normalize_embeddings=True, show_progress_bar=False
            )
            vectors = [[float(x) for x in row] for row in raw_vectors.tolist()]
            return EmbeddingBatch(
                vectors=vectors,
                provider_mode="sentence_transformers",
                model_name=self.model_name,
                dimension=len(vectors[0]) if vectors else EMBEDDING_DIM,
            )

        vectors = [_deterministic_projection_vector(t, EMBEDDING_DIM) for t in texts]
        return EmbeddingBatch(
            vectors=vectors,
            provider_mode="deterministic_local_fallback",
            model_name="deterministic-ngram-384",
            dimension=EMBEDDING_DIM,
        )


@lru_cache
def get_embedding_service() -> EmbeddingService:
    settings = get_settings()
    return EmbeddingService(
        model_name=settings.EMBEDDING_MODEL,
        provider_setting=settings.EMBEDDING_PROVIDER,
        allow_download=settings.EMBEDDING_ALLOW_DOWNLOAD,
    )
