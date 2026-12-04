import pytest
from functools import partial
from compre_copilot.cache import cached_call as cache_request

cached_call = partial(cache_request, embedding_model="fake-embedding")


def test_persistent_hit_and_model_isolation(tmp_path):
    db = tmp_path / "cache.sqlite"
    request = {"input": "example", "model": "one"}
    assert cached_call(db, "embedding", request, lambda: [1]) == [1]
    assert cached_call(db, "embedding", dict(reversed(request.items())), lambda: pytest.fail("miss")) == [1]
    assert cached_call(db, "embedding", {**request, "model": "two"}, lambda: [2]) == [2]


def test_failed_call_can_retry(tmp_path):
    db = tmp_path / "cache.sqlite"
    with pytest.raises(ValueError):
        cached_call(db, "answer", {}, lambda: int("invalid"))
    assert cached_call(db, "answer", {}, lambda: "ok") == "ok"
