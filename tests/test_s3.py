"""Tests for the S3 and CloudFront client. No network: a fake store stands in."""

import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from botocore.stub import ANY, Stubber

from fire_exposure import s3
from fire_exposure.s3 import (
    INVALIDATION_PATHS,
    BotoStore,
    SyncError,
    cache_control_for,
    content_type_for,
    invalidate,
    sync_tree,
)


class FakeStore:
    """In-memory ObjectStore that records every call."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str, str]] = {}
        self.calls: list[tuple[str, Any]] = []

    def list_etags(self, bucket: str) -> dict[str, str]:
        self.calls.append(("list", bucket))
        return {k: hashlib.md5(v[0]).hexdigest() for k, v in self.objects.items()}

    def put_object(
        self,
        bucket: str,
        key: str,
        body: bytes,
        *,
        content_type: str,
        cache_control: str,
    ) -> None:
        self.calls.append(("put", key))
        self.objects[key] = (body, content_type, cache_control)

    def delete_objects(self, bucket: str, keys: Sequence[str]) -> None:
        self.calls.append(("delete", tuple(keys)))
        for key in keys:
            self.objects.pop(key, None)

    def create_invalidation(
        self, distribution_id: str, paths: Sequence[str], caller_reference: str
    ) -> None:
        self.calls.append(
            ("invalidate", (distribution_id, tuple(paths), caller_reference))
        )

    def modifying_calls(self) -> list[tuple[str, Any]]:
        return [c for c in self.calls if c[0] in {"put", "delete", "invalidate"}]


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def site(tmp_path: Path) -> Path:
    write(tmp_path, "index.html", "<html>one</html>")
    write(tmp_path, "status.json", '{"date": "2026-12-01"}')
    write(tmp_path, "data/exposure_latest.csv", "a,b\n1,2\n")
    return tmp_path


def test_first_sync_uploads_everything(site: Path) -> None:
    store = FakeStore()
    result = sync_tree(store, "bucket", site)
    assert result.uploaded == (
        "data/exposure_latest.csv",
        "index.html",
        "status.json",
    )
    assert result.unchanged == ()
    assert result.deleted == ()
    assert set(store.objects) == set(result.uploaded)


def test_resync_identical_bytes_is_a_no_op(site: Path) -> None:
    store = FakeStore()
    sync_tree(store, "bucket", site)
    store.calls.clear()
    result = sync_tree(store, "bucket", site)
    assert result.uploaded == ()
    assert result.deleted == ()
    assert result.unchanged == (
        "data/exposure_latest.csv",
        "index.html",
        "status.json",
    )
    assert store.modifying_calls() == []


def test_changed_file_is_the_only_upload(site: Path) -> None:
    store = FakeStore()
    sync_tree(store, "bucket", site)
    store.calls.clear()
    write(site, "index.html", "<html>two</html>")
    result = sync_tree(store, "bucket", site)
    assert result.uploaded == ("index.html",)
    assert result.deleted == ()
    assert store.calls.count(("put", "index.html")) == 1
    assert [c for c in store.calls if c[0] == "put"] == [("put", "index.html")]


def test_locally_removed_file_is_deleted_and_unchanged_key_stays(site: Path) -> None:
    store = FakeStore()
    sync_tree(store, "bucket", site)
    (site / "status.json").unlink()
    result = sync_tree(store, "bucket", site)
    assert result.deleted == ("status.json",)
    assert "status.json" not in store.objects
    assert "index.html" in store.objects
    assert result.unchanged == ("data/exposure_latest.csv", "index.html")


def test_uploads_precede_deletes(site: Path) -> None:
    store = FakeStore()
    store.objects["stale.html"] = (b"old", "text/html; charset=utf-8", "x")
    sync_tree(store, "bucket", site)
    kinds = [c[0] for c in store.calls if c[0] in {"put", "delete"}]
    assert kinds == ["put", "put", "put", "delete"]
    assert "stale.html" not in store.objects


@pytest.mark.parametrize("populate", [False, True])
def test_empty_or_indexless_tree_is_refused_before_any_call(
    tmp_path: Path, populate: bool
) -> None:
    if populate:
        write(tmp_path, "status.json", "{}")
    store = FakeStore()
    store.objects["index.html"] = (b"live", "text/html; charset=utf-8", "x")
    with pytest.raises(SyncError):
        sync_tree(store, "bucket", tmp_path)
    assert store.calls == []
    assert "index.html" in store.objects


def test_unknown_extension_raises(site: Path) -> None:
    write(site, "notes.txt", "hello")
    store = FakeStore()
    with pytest.raises(ValueError):
        sync_tree(store, "bucket", site)
    assert store.modifying_calls() == []


def test_unexpected_path_raises_before_any_modification(site: Path) -> None:
    write(site, "other/page.html", "<html></html>")
    store = FakeStore()
    with pytest.raises(ValueError):
        sync_tree(store, "bucket", site)
    assert store.modifying_calls() == []


@pytest.mark.parametrize(
    ("rel", "content_type", "cache_control"),
    [
        ("index.html", "text/html; charset=utf-8", "public, max-age=60"),
        ("status.json", "application/json", "public, max-age=60"),
        ("status.html", "text/html; charset=utf-8", "public, max-age=60"),
        ("data/exposure_latest.csv", "text/csv; charset=utf-8", "public, max-age=60"),
        ("data/exposure_latest.geojson", "application/geo+json", "public, max-age=60"),
        ("data/buffers_latest.geojson", "application/geo+json", "public, max-age=60"),
        ("data/postal_areas.geojson", "application/geo+json", "public, max-age=60"),
        (
            "data/history/2026-12-01.csv",
            "text/csv; charset=utf-8",
            "public, max-age=3600",
        ),
    ],
)
def test_headers_recorded_per_path(
    tmp_path: Path, rel: str, content_type: str, cache_control: str
) -> None:
    write(tmp_path, "index.html", "<html></html>")
    write(tmp_path, rel, "x")
    store = FakeStore()
    sync_tree(store, "bucket", tmp_path)
    _, recorded_type, recorded_cache = store.objects[rel]
    assert recorded_type == content_type
    assert recorded_cache == cache_control
    assert content_type_for(rel) == content_type
    assert cache_control_for(rel) == cache_control


def test_content_type_unknown_extension_raises() -> None:
    with pytest.raises(ValueError):
        content_type_for("data/file.xyz")


def test_cache_control_unexpected_path_raises() -> None:
    with pytest.raises(ValueError):
        cache_control_for("data/history/notes.json")
    with pytest.raises(ValueError):
        cache_control_for("misc/index.html")


EXPECTED_INVALIDATION_PATHS = (
    "/index.html",
    "/status.*",
    "/data/*_latest.*",
    "/data/postal_areas.geojson",
)


def test_invalidate_passes_exactly_the_four_paths() -> None:
    store = FakeStore()
    invalidate(store, "DIST123", caller_reference="ref-1")
    assert store.calls == [
        (
            "invalidate",
            (
                "DIST123",
                EXPECTED_INVALIDATION_PATHS,
                "ref-1",
            ),
        )
    ]
    assert INVALIDATION_PATHS == EXPECTED_INVALIDATION_PATHS


class RecordingSession:
    instances: list["RecordingSession"] = []

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.clients: list[str] = []
        RecordingSession.instances.append(self)

    def client(self, name: str, **kwargs: Any) -> object:
        self.clients.append(name)
        return object()


def test_botostore_uses_only_explicit_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    RecordingSession.instances.clear()
    monkeypatch.setattr(s3.boto3.session, "Session", RecordingSession)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAOTHEROTHER")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "other-secret")
    monkeypatch.setenv("AWS_PROFILE", "someprofile")
    BotoStore(
        access_key_id="AKIAFAKEFAKE",
        secret_access_key="not-a-secret",
        region="ap-southeast-2",
    )
    (session,) = RecordingSession.instances
    assert session.kwargs == {
        "aws_access_key_id": "AKIAFAKEFAKE",
        "aws_secret_access_key": "not-a-secret",
        "region_name": "ap-southeast-2",
    }
    assert sorted(session.clients) == ["cloudfront", "s3"]


def test_botostore_repr_hides_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(s3.boto3.session, "Session", RecordingSession)
    store = BotoStore(
        access_key_id="AKIAFAKEFAKE",
        secret_access_key="not-a-secret",
        region="ap-southeast-2",
    )
    text = repr(store) + str(store)
    assert "AKIAFAKEFAKE" not in text
    assert "not-a-secret" not in text


BUCKET = "example-site-bucket"


def real_store() -> tuple[BotoStore, Stubber, Stubber]:
    """A BotoStore on real boto3 clients, with both clients stubbed (no network)."""
    store = BotoStore(
        access_key_id="AKIAFAKEFAKE",
        secret_access_key="not-a-secret",
        region="ap-southeast-2",
    )
    s3_stub = Stubber(store._s3)
    cf_stub = Stubber(store._cloudfront)
    s3_stub.activate()
    cf_stub.activate()
    return store, s3_stub, cf_stub


def test_botostore_list_etags_paginates_and_strips_quotes() -> None:
    store, s3_stub, _ = real_store()
    s3_stub.add_response(
        "list_objects_v2",
        {
            "IsTruncated": True,
            "NextContinuationToken": "tok",
            "Contents": [{"Key": "index.html", "ETag": '"aaa"'}],
        },
        {"Bucket": BUCKET},
    )
    s3_stub.add_response(
        "list_objects_v2",
        {
            "IsTruncated": False,
            "Contents": [{"Key": "status.json", "ETag": '"bbb"'}],
        },
        {"Bucket": BUCKET, "ContinuationToken": "tok"},
    )
    assert store.list_etags(BUCKET) == {"index.html": "aaa", "status.json": "bbb"}
    s3_stub.assert_no_pending_responses()


def test_botostore_list_etags_empty_bucket_has_no_contents() -> None:
    store, s3_stub, _ = real_store()
    s3_stub.add_response("list_objects_v2", {"IsTruncated": False}, {"Bucket": BUCKET})
    assert store.list_etags(BUCKET) == {}


def test_botostore_delete_objects_batches_at_1000_keys() -> None:
    store, s3_stub, _ = real_store()
    keys = [f"data/history/{n:05d}.csv" for n in range(2001)]
    for start, stop in ((0, 1000), (1000, 2000), (2000, 2001)):
        s3_stub.add_response(
            "delete_objects",
            {},
            {
                "Bucket": BUCKET,
                "Delete": {
                    "Objects": [{"Key": key} for key in keys[start:stop]],
                    "Quiet": True,
                },
            },
        )
    store.delete_objects(BUCKET, keys)
    s3_stub.assert_no_pending_responses()


def test_botostore_delete_objects_with_no_keys_makes_no_call() -> None:
    store, s3_stub, _ = real_store()
    store.delete_objects(BUCKET, [])
    s3_stub.assert_no_pending_responses()


def test_botostore_delete_objects_errors_raise() -> None:
    store, s3_stub, _ = real_store()
    s3_stub.add_response(
        "delete_objects",
        {"Errors": [{"Key": "a.csv", "Code": "AccessDenied", "Message": "no"}]},
        {
            "Bucket": BUCKET,
            "Delete": {"Objects": [{"Key": "a.csv"}], "Quiet": True},
        },
    )
    with pytest.raises(RuntimeError, match="1 object"):
        store.delete_objects(BUCKET, ["a.csv"])


def test_botostore_create_invalidation_request_body() -> None:
    store, _, cf_stub = real_store()
    cf_stub.add_response(
        "create_invalidation",
        {},
        {
            "DistributionId": "DIST123",
            "InvalidationBatch": {
                "Paths": {
                    "Quantity": 4,
                    "Items": list(EXPECTED_INVALIDATION_PATHS),
                },
                "CallerReference": "ref-1",
            },
        },
    )
    invalidate(store, "DIST123", caller_reference="ref-1")
    cf_stub.assert_no_pending_responses()


def test_botostore_upload_file_streams_the_file_with_one_put(tmp_path: Path) -> None:
    store, s3_stub, _ = real_store()
    path = tmp_path / "a.csv"
    path.write_text("a,b\n1,2\n")
    s3_stub.add_response(
        "put_object",
        {},
        {"Bucket": BUCKET, "Key": "raw/firms/a.csv", "Body": ANY},
    )
    store.upload_file(BUCKET, "raw/firms/a.csv", path)
    s3_stub.assert_no_pending_responses()
