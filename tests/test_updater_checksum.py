"""回归用例：Release 提供的 SHA256 校验文件必须真正参与下载内容校验。

运行：pytest tests/test_updater_checksum.py -q
"""
import hashlib
from unittest.mock import patch

import pytest

from mp import updater

GOOD = b"release-zip-content"
BAD = b"tampered-release-zip-content"
GOOD_HASH = hashlib.sha256(GOOD).hexdigest()


class _Resp:
    def __init__(self, text):
        self._text = text

    def read(self):
        return self._text.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _verify(content, checksum_text, asset_name="mp-releases.zip"):
    with patch.object(updater, "_safe_urlopen", lambda req, timeout=15: _Resp(checksum_text)):
        return updater._verify_download_sha256(
            content, "https://example.com/SHA256SUMS", asset_name
        )


@pytest.mark.parametrize("fname", [
    "mp-releases.zip",
    "*mp-releases.zip",
    "dist/mp-releases.zip",
])
def test_named_entry_accepts_correct_content(fname):
    assert _verify(GOOD, f"{GOOD_HASH}  {fname}") is True


@pytest.mark.parametrize("fname", [
    "mp-releases.zip",
    "*mp-releases.zip",
    "dist/mp-releases.zip",
])
def test_named_entry_rejects_tampered_content(fname):
    """校验文件里有对应条目时，哈希不符必须中止更新（不能静默降级）。"""
    assert _verify(BAD, f"{GOOD_HASH}  {fname}") is False


def test_single_line_hash_file_accepts_correct_content():
    assert _verify(GOOD, GOOD_HASH) is True


def test_single_line_hash_file_rejects_tampered_content():
    """mp.py.sha256 这类单 hash 校验文件：旧实现因 not asset_name 条件永远跳过。"""
    assert _verify(BAD, GOOD_HASH) is False


def test_unrelated_entry_still_degrades():
    """校验文件里没有本资产条目时保持原有降级行为。"""
    assert _verify(BAD, f"{GOOD_HASH}  some-other.zip") is True
