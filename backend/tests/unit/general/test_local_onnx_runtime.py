from __future__ import annotations

from pathlib import Path

import pytest

from app.core.averqel_home import get_averqel_home
from app.ingestion.services.processing.ocr_service import OcrService
from app.local_vector.onnx_runtime import (
    get_local_onnx_runtime_status,
    install_local_onnx_model,
    is_onnx_model_dir_ready,
    is_ppocrv5_model_ready,
    resolve_onnx_model_file,
)
from app.providers.services.capabilities.builtin_local_models import (
    BUILTIN_EMBEDDING_DIMENSION,
    BUILTIN_EMBEDDING_MODEL_ID,
    BUILTIN_RERANKER_MODEL_ID,
    get_builtin_embedding_dimension,
)

pytestmark = pytest.mark.unit_no_db


def test_builtin_local_models_use_single_qwen3_onnx_pair() -> None:
    assert BUILTIN_EMBEDDING_MODEL_ID == "Qwen/Qwen3-Embedding-0.6B"
    assert BUILTIN_RERANKER_MODEL_ID == "Qwen/Qwen3-Reranker-0.6B"
    assert (
        get_builtin_embedding_dimension(BUILTIN_EMBEDDING_MODEL_ID) == BUILTIN_EMBEDDING_DIMENSION
    )
    assert get_builtin_embedding_dimension("BAAI/bge-small-en-v1.5") is None


def test_onnx_model_dir_detection_and_targeted_install(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("AVERQEL_HOME", str(tmp_path / "averqel-home"))
    get_averqel_home.cache_clear()

    model_dir = tmp_path / "sample-model"
    model_dir.mkdir()
    assert not is_onnx_model_dir_ready(model_dir)
    (model_dir / "config.json").write_text("{}", encoding="utf-8")
    (model_dir / "tokenizer.json").write_text("{}", encoding="utf-8")
    (model_dir / "onnx").mkdir()
    (model_dir / "onnx" / "model_quantized.onnx").write_bytes(b"onnx-bytes")
    assert resolve_onnx_model_file(model_dir) == model_dir / "onnx" / "model_quantized.onnx"
    assert is_onnx_model_dir_ready(model_dir)
    from app.providers.services.adapters.sentence_transformers_provider import (
        SentenceTransformersEmbeddingProvider,
    )

    assert SentenceTransformersEmbeddingProvider._is_loadable_model_dir(model_dir)

    downloaded: list[tuple[str, Path]] = []

    def fake_download(model_id: str, target_dir: Path) -> None:
        downloaded.append((model_id, target_dir))
        (target_dir / "onnx").mkdir(parents=True, exist_ok=True)
        (target_dir / "config.json").write_text("{}", encoding="utf-8")
        (target_dir / "tokenizer.json").write_text("{}", encoding="utf-8")
        (target_dir / "onnx" / "model_quantized.onnx").write_bytes(b"onnx-bytes")

    monkeypatch.setattr("app.local_vector.onnx_runtime._download_model_files", fake_download)
    try:
        install_local_onnx_model("embedding")
        assert [item[0] for item in downloaded] == [
            BUILTIN_EMBEDDING_MODEL_ID,
        ]
        install_local_onnx_model("embedding")
        assert len(downloaded) == 1
        install_local_onnx_model("reranker")
        assert len(downloaded) == 2
    finally:
        get_averqel_home.cache_clear()


def test_ocr_service_reads_rapidocr_line_tuples() -> None:
    texts, scores = OcrService._extract_rapidocr_result(
        [
            [[[0, 0], [10, 0], [10, 10], [0, 10]], "Invoice Total", 0.98],
            [[[0, 20], [10, 20], [10, 30], [0, 30]], "$120.00", 0.95],
        ]
    )
    assert texts == ["Invoice Total", "$120.00"]
    assert scores == [0.98, 0.95]


def test_ocr_service_uses_configured_language_and_cpu_ppocrv5(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys
    from types import ModuleType, SimpleNamespace

    from app.core.config import get_settings

    rapidocr_module = ModuleType("rapidocr")
    rapidocr_module.EngineType = SimpleNamespace(ONNXRUNTIME=SimpleNamespace(value="onnxruntime"))
    rapidocr_module.LangDet = SimpleNamespace(MULTI=SimpleNamespace(value="multi"))
    rapidocr_module.ModelType = SimpleNamespace(MOBILE=SimpleNamespace(value="mobile"))
    rapidocr_module.OCRVersion = SimpleNamespace(PPOCRV5=SimpleNamespace(value="PP-OCRv5"))
    monkeypatch.setitem(sys.modules, "rapidocr", rapidocr_module)

    settings = get_settings().model_copy(update={"ocr_languages": ["deu"]})
    service = OcrService(settings)
    captured: dict[str, object] = {}

    class FakeRapidOCR:
        def __init__(self, *, params: dict[str, object]) -> None:
            captured.update(params)

    service._get_rapidocr(FakeRapidOCR)
    assert captured["Det.engine_type"].value == "onnxruntime"
    assert captured["Rec.engine_type"].value == "onnxruntime"
    assert captured["Det.lang_type"].value == "multi"
    assert captured["Det.ocr_version"].value == "PP-OCRv5"
    assert captured["Rec.ocr_version"].value == "PP-OCRv5"
    assert captured["Cls.ocr_version"].value == "PP-OCRv5"
    assert captured["Rec.lang_type"] == "german"
    assert Path(str(captured["Global.model_root_dir"])).name == "ppocrv5"


def test_ppocrv5_readiness_requires_detector_and_recognizer(tmp_path: Path) -> None:
    assert not is_ppocrv5_model_ready(tmp_path)
    (tmp_path / "ch_PP-OCRv5_det_mobile.onnx").write_bytes(b"detector")
    assert not is_ppocrv5_model_ready(tmp_path)
    (tmp_path / "en_PP-OCRv5_rec_mobile.onnx").write_bytes(b"recognizer")
    assert is_ppocrv5_model_ready(tmp_path)


def test_ocr_install_warms_cpu_ppocrv5_and_updates_readiness(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import sys
    from importlib.machinery import ModuleSpec
    from types import ModuleType, SimpleNamespace

    from app.core.config import get_settings

    monkeypatch.setenv("AVERQEL_HOME", str(tmp_path / "averqel-home"))
    get_averqel_home.cache_clear()
    rapidocr_module = ModuleType("rapidocr")
    rapidocr_module.__spec__ = ModuleSpec("rapidocr", loader=None)
    rapidocr_module.EngineType = SimpleNamespace(ONNXRUNTIME="onnxruntime")
    rapidocr_module.LangDet = SimpleNamespace(MULTI="multi")
    rapidocr_module.ModelType = SimpleNamespace(MOBILE="mobile")
    rapidocr_module.OCRVersion = SimpleNamespace(PPOCRV5="PP-OCRv5")

    class FakeRapidOCR:
        def __init__(self, *, params: dict[str, object]) -> None:
            self.model_root = Path(str(params["Global.model_root_dir"]))

        def __call__(self, _image: object, **kwargs: object) -> None:
            assert kwargs == {"use_det": True, "use_cls": False, "use_rec": True}
            self.model_root.mkdir(parents=True, exist_ok=True)
            (self.model_root / "ch_PP-OCRv5_det_mobile.onnx").write_bytes(b"detector")
            (self.model_root / "en_PP-OCRv5_rec_mobile.onnx").write_bytes(b"recognizer")

    rapidocr_module.RapidOCR = FakeRapidOCR
    monkeypatch.setitem(sys.modules, "rapidocr", rapidocr_module)
    try:
        initial = get_local_onnx_runtime_status()
        assert initial["ocr"]["ready"] is False
        assert initial["ocr"]["downloading"] is False

        installed = install_local_onnx_model("ocr", settings=get_settings())

        assert installed["ocr"]["ready"] is True
        assert installed["ocr"]["downloading"] is False
        assert installed["ocr"]["error"] is None
        assert installed["ocr"]["detail"] == "CPU ONNX (PP-OCRv5)"
    finally:
        get_averqel_home.cache_clear()


def test_local_onnx_install_request_accepts_ocr() -> None:
    from app.providers.api.providers import LocalOnnxInstallRequest

    assert LocalOnnxInstallRequest(kind="ocr").kind == "ocr"


def test_rapidocr_result_object_is_normalized() -> None:
    from types import SimpleNamespace

    lines = OcrService._rapidocr_lines(
        SimpleNamespace(txts=["A", "B"], scores=[0.8, 0.9], boxes=[[], []])
    )
    assert lines == [[[], "A", 0.8], [[], "B", 0.9]]
    tuple_lines = OcrService._rapidocr_lines(
        SimpleNamespace(txts=("A", "B"), scores=(0.8, 0.9), boxes=([], []))
    )
    assert tuple_lines == [[[], "A", 0.8], [[], "B", 0.9]]


def test_local_onnx_status_and_targeted_install(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("AVERQEL_HOME", str(tmp_path / "averqel-home"))
    get_averqel_home.cache_clear()

    def fake_download(model_id: str, target_dir: Path) -> None:
        (target_dir / "onnx").mkdir(parents=True, exist_ok=True)
        (target_dir / "config.json").write_text("{}", encoding="utf-8")
        (target_dir / "tokenizer.json").write_text("{}", encoding="utf-8")
        (target_dir / "onnx" / "model_quantized.onnx").write_bytes(b"onnx-bytes")

    monkeypatch.setattr("app.local_vector.onnx_runtime._download_model_files", fake_download)
    try:
        initial = get_local_onnx_runtime_status()
        assert initial["embedding"]["ready"] is False
        assert initial["reranker"]["ready"] is False

        after_embed = install_local_onnx_model("embedding")
        assert after_embed["embedding"]["ready"] is True
        assert after_embed["reranker"]["ready"] is False

        after_rerank = install_local_onnx_model("reranker")
        assert after_rerank["embedding"]["ready"] is True
        assert after_rerank["reranker"]["ready"] is True
    finally:
        get_averqel_home.cache_clear()


def test_onnx_reranker_micro_batching_preserves_causal_last_token_scores() -> None:
    from types import SimpleNamespace

    import numpy as np

    from app.local_vector.onnx_runtime import OnnxRerankerModel

    pad_id = 0
    no_id = 1
    yes_id = 2

    class _FakeEncoding:
        def __init__(self, ids: list[int]) -> None:
            self.ids = ids
            self.attention_mask = [1] * len(ids)

    class _FakeTokenizer:
        def encode(self, text: str) -> _FakeEncoding:
            # Vary token length based on document length so sorting & padding are exercised.
            if "DOC_LONG" in text:
                return _FakeEncoding([10, 11, 12, 13, 14, 15])
            if "DOC_MED" in text:
                return _FakeEncoding([10, 11, 12, 13])
            return _FakeEncoding([10, 11])

        def token_to_id(self, token: str) -> int | None:
            return {"<|endoftext|>": pad_id, "no": no_id, "yes": yes_id}.get(token)

    observed_batch_shapes: list[tuple[int, int]] = []

    class _FakeSession:
        def get_inputs(self) -> list[SimpleNamespace]:
            return [SimpleNamespace(name="input_ids"), SimpleNamespace(name="attention_mask")]

        def run(
            self,
            _outputs: object,
            feeds: dict[str, np.ndarray],
            **_kwargs: object,
        ) -> list[np.ndarray]:
            input_ids = feeds["input_ids"]
            attention_mask = feeds["attention_mask"]
            batch_size, seq_len = input_ids.shape
            observed_batch_shapes.append((batch_size, seq_len))

            logits = np.zeros((batch_size, seq_len, 4), dtype=np.float32)
            # Poison every padded slot with strongly inverted logits to prove we never read logits[:, -1] on padded rows.
            logits[:, :, no_id] = -10.0
            logits[:, :, yes_id] = 10.0

            lengths = attention_mask.sum(axis=1)
            for row in range(batch_size):
                last_pos = int(lengths[row]) - 1
                if lengths[row] == 2:
                    # DOC_SHORT -> high yes logit
                    logits[row, last_pos, no_id] = 0.0
                    logits[row, last_pos, yes_id] = 3.0
                elif lengths[row] == 4:
                    # DOC_MED -> low yes logit
                    logits[row, last_pos, no_id] = 3.0
                    logits[row, last_pos, yes_id] = 0.0
                else:
                    # DOC_LONG -> neutral logit
                    logits[row, last_pos, no_id] = 1.0
                    logits[row, last_pos, yes_id] = 1.0
            return [logits]

    model = OnnxRerankerModel.__new__(OnnxRerankerModel)
    model.session = _FakeSession()
    model.tokenizer = _FakeTokenizer()
    model.session_inputs = model.session.get_inputs()
    model._yes_token_id = yes_id
    model._no_token_id = no_id
    model._pad_token_id = pad_id

    pairs = [
        ("q", "DOC_LONG"),
        ("q", "DOC_SHORT"),
        ("q", "DOC_MED"),
    ]
    unbatched = model.predict(pairs, batch_size=1)
    observed_batch_shapes.clear()
    batched = model.predict(pairs, batch_size=2)

    assert observed_batch_shapes == [(2, 4), (1, 6)]
    assert batched == pytest.approx(unbatched, rel=1e-6)
    assert batched[1] > batched[2]
    assert batched[0] == pytest.approx(0.5, rel=1e-6)


def test_onnx_reranker_enforces_timeout_via_run_options() -> None:
    import time
    from types import SimpleNamespace

    import numpy as np

    from app.local_vector.onnx_runtime import OnnxRerankerModel

    class _SlowSession:
        def __init__(self) -> None:
            self.saw_terminate = False

        def get_inputs(self) -> list[SimpleNamespace]:
            return [SimpleNamespace(name="input_ids"), SimpleNamespace(name="attention_mask")]

        def run(
            self,
            _outputs: object,
            feeds: dict[str, np.ndarray],
            run_options: object | None = None,
        ) -> list[np.ndarray]:
            deadline = time.monotonic() + 0.3
            while time.monotonic() < deadline:
                if run_options is not None and getattr(run_options, "terminate", False):
                    self.saw_terminate = True
                    raise RuntimeError("terminated by run_options")
                time.sleep(0.01)
            batch_size, seq_len = feeds["input_ids"].shape
            return [np.zeros((batch_size, seq_len, 4), dtype=np.float32)]

    class _TinyTokenizer:
        def encode(self, _text: str) -> SimpleNamespace:
            return SimpleNamespace(ids=[10, 11], attention_mask=[1, 1])

        def token_to_id(self, token: str) -> int | None:
            return {"<|endoftext|>": 0, "no": 1, "yes": 2}.get(token)

    session = _SlowSession()
    model = OnnxRerankerModel.__new__(OnnxRerankerModel)
    model.session = session
    model.tokenizer = _TinyTokenizer()
    model.session_inputs = model.session.get_inputs()
    model._yes_token_id = 2
    model._no_token_id = 1
    model._pad_token_id = 0

    with pytest.raises(TimeoutError, match="timed out"):
        model.predict([("q", "doc")], batch_size=1, timeout_seconds=0.04)

    assert session.saw_terminate is True


def test_sentence_transformers_rerank_forwards_timeout_and_reranker_falls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import uuid

    from app.core.config import get_settings
    from app.documents.repositories.chunks import RetrievedChunkRow
    from app.providers.services.adapters.sentence_transformers_provider import (
        SentenceTransformersEmbeddingProvider,
    )
    from app.providers.services.core.types import (
        ProviderSelectionCandidate,
        ProviderSelectionResult,
        RerankRequest,
    )
    from app.query.services.retrieval.reranker_service import RerankerService

    captured: dict[str, object] = {}

    class _TimeoutModel:
        def predict(
            self,
            pairs: list[tuple[str, str]],
            *,
            timeout_seconds: float | None = None,
            show_progress_bar: bool = False,
        ) -> list[float]:
            captured["pairs"] = pairs
            captured["timeout_seconds"] = timeout_seconds
            captured["show_progress_bar"] = show_progress_bar
            raise TimeoutError("Local reranker inference timed out")

    monkeypatch.setattr(
        "app.providers.services.adapters.sentence_transformers_provider.local_model_inference_unsupported_reason",
        lambda: None,
    )
    monkeypatch.setattr(
        "app.local_vector.services.load_local_reranker_model",
        lambda _model, _settings: _TimeoutModel(),
    )

    settings = get_settings().model_copy(
        update={
            "reranking_enabled": True,
            "reranking_provider": "sentence-transformers",
            "reranking_timeout_seconds": 8,
        }
    )
    provider = SentenceTransformersEmbeddingProvider(local_runtime=True)
    provider.settings = settings
    with pytest.raises(TimeoutError):
        provider.rerank(
            RerankRequest(
                query="q",
                documents=["d1", "d2"],
                model="Qwen/Qwen3-Reranker-0.6B",
                top_n=2,
                timeout_seconds=8,
                provider_name="sentence-transformers",
            )
        )
    assert captured["timeout_seconds"] == 8
    assert captured["pairs"] == [("q", "d1"), ("q", "d2")]

    # Verify RerankerService cleanly falls back to first-stage order on TimeoutError.
    service = RerankerService(db=None, settings=settings)  # type: ignore[arg-type]
    monkeypatch.setattr(
        service.selection,
        "resolve_reranking",
        lambda **_kwargs: ProviderSelectionResult(
            feature_scope="reranking",
            candidates=[
                ProviderSelectionCandidate(
                    provider_type="sentence-transformers",
                    model_name="Qwen/Qwen3-Reranker-0.6B",
                    feature_scope="reranking",
                    source="env_fallback",
                )
            ],
        ),
    )
    chunks = [
        RetrievedChunkRow(
            document_id=uuid.uuid4(),
            chunk_id=uuid.uuid4(),
            filename="a.pdf",
            content="first",
            similarity_score=0.9,
            chunk_index=0,
        ),
        RetrievedChunkRow(
            document_id=uuid.uuid4(),
            chunk_id=uuid.uuid4(),
            filename="b.pdf",
            content="second",
            similarity_score=0.8,
            chunk_index=1,
        ),
    ]
    result = service.rerank_chunks(
        tenant_id=uuid.uuid4(),
        workspace_id=None,
        actor_user_id=None,
        query="q",
        chunks=chunks,
        top_n=2,
    )
    assert [c.content for c in result.chunks] == ["first", "second"]
    assert result.metadata.applied is False
    assert result.metadata.failure_reason == "TimeoutError"
