"""安全回归：URL 校验必须接线、zip 恢复必须做严格路径归属判断。"""
import ast
import inspect
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest

from mp import download as dl
from mp.config import ConfigBackup


class TestUrlValidation:
    @pytest.mark.parametrize("url", [
        "file:///etc/passwd",
        "ftp://example.com/x",
        "https:///no-host",
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/x",
        "http://[::1]/x",
    ])
    def test_rejects_unsafe_urls(self, url):
        with pytest.raises(ValueError):
            dl._validate_url_scheme(url)

    @pytest.mark.parametrize("url", [
        "https://example.com/song.mp3",
        "http://cdn.example.com/a/b?x=1",
    ])
    def test_accepts_normal_http_urls(self, url):
        assert dl._validate_url_scheme(url) == url

    def test_validation_is_actually_called_by_download_flow(self):
        """防止再次出现「定义了校验函数却没人调用」。"""
        tree = ast.parse(inspect.getsource(dl.download_song_interactive))
        called = {
            n.func.id for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        }
        assert "_validate_url_scheme" in called


class TestConfigRestore:
    def test_rejects_sibling_similar_directory(self, tmp_path):
        config_dir = tmp_path / "mp"
        config_dir.mkdir()
        zip_path = tmp_path / "evil.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("../mp-evil/pwned.txt", "PWNED")

        with patch("mp.config.CONFIG_DIR", config_dir), \
             patch("builtins.print", lambda *a, **k: None):
            assert ConfigBackup.restore(zip_path) is False

    def test_accepts_normal_backup(self, tmp_path):
        config_dir = tmp_path / "mp"
        config_dir.mkdir()
        zip_path = tmp_path / "ok.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("config.json", '{"volume": 80}')

        with patch("mp.config.CONFIG_DIR", config_dir), \
             patch("builtins.print", lambda *a, **k: None):
            assert ConfigBackup.restore(zip_path) is True
        assert (config_dir / "config.json").read_text(encoding="utf-8") == '{"volume": 80}'
