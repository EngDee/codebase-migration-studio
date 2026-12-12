"""Storage key isolation and local backend path safety."""
import pytest
from fastapi import HTTPException

from app.storage import LocalStorageBackend, _assert_key_in_org, open_download


def test_key_must_belong_to_org():
    with pytest.raises(HTTPException) as ei:
        _assert_key_in_org("org-a", "org-b/file.txt")
    assert ei.value.status_code == 403


def test_reject_path_traversal_segments():
    with pytest.raises(HTTPException):
        _assert_key_in_org("org-a", "org-a/../org-b/secret.txt")


def test_local_backend_roundtrip(tmp_path):
    backend = LocalStorageBackend(str(tmp_path))
    key = "org-a/doc1_hello.txt"
    backend.put_bytes("org-a", key, b"hello", "text/plain")
    assert backend.get_bytes("org-a", key) == b"hello"


def test_local_backend_blocks_other_org(tmp_path):
    backend = LocalStorageBackend(str(tmp_path))
    key = "org-a/doc1_hello.txt"
    backend.put_bytes("org-a", key, b"secret", "text/plain")
    with pytest.raises(HTTPException) as ei:
        backend.get_bytes("org-b", key)
    assert ei.value.status_code == 403
