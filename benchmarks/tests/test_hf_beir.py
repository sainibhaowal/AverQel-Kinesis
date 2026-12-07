from __future__ import annotations

from benchmarks.hf_beir import load_beir_streaming


def test_loader_pins_revisions_and_streams_corpus(monkeypatch) -> None:
    calls = []

    def fake_load_dataset(path, name, *, split, revision, streaming):
        calls.append((path, name, split, revision, streaming))
        rows = {
            ("BeIR/nfcorpus", "corpus"): [{"_id": "d1", "title": "T", "text": "body"}],
            ("BeIR/nfcorpus", "queries"): [{"_id": "q1", "text": "question"}],
            ("BeIR/nfcorpus-qrels", "default"): [
                {"query-id": "q1", "corpus-id": "d1", "score": 2},
                {"query-id": "q2", "corpus-id": "unused", "score": 1},
            ],
        }
        return iter(rows[(path, name)])

    import datasets

    monkeypatch.setattr(datasets, "load_dataset", fake_load_dataset)
    data = load_beir_streaming("nfcorpus")

    assert list(data.documents) == [{"_id": "d1", "title": "T", "text": "body"}]
    assert data.queries == {"q1": "question"}
    assert data.qrels == {"q1": {"d1": 2}}
    assert all(call[-1] is True for call in calls)
    assert all(len(call[3]) == 40 for call in calls)
