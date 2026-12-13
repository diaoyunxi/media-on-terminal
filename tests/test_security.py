"""安全回归：URL 校验必须接线、zip 恢复必须做严格路径归属判断。"""
import socket
import zipfile
from unittest.mock import patch

import pytest

from mp import download as dl
from mp.config import ConfigBackup


def _fake_getaddrinfo_public(host, port, *args, **kwargs):
    """模拟域名解析到公网地址，避免测试依赖真实 DNS/网络。"""
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]


def _fake_getaddrinfo_private(host, port, *args, **kwargs):
    """模拟域名解析到回环地址，用于验证 DNS 解析后的私网检查。"""
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 0))]


class TestUrlValidation:
    @pytest.mark.parametrize("url", [
        "file:///etc/passwd",
        "ftp://example.com/x",
        "https:///no-host",
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/x",
        "http://[::1]/x",
        "http://100.64.0.1/x",          # CGNAT 共享地址（评论③）
    ])
    def test_rejects_unsafe_urls(self, url):
        with pytest.raises(ValueError):
            dl._validate_url_scheme(url)

    @pytest.mark.parametrize("url", [
        "https://example.com/song.mp3",
        "http://cdn.example.com/a/b?x=1",
    ])
    def test_accepts_normal_http_urls(self, url):
        with patch.object(dl.socket, "getaddrinfo", _fake_getaddrinfo_public):
            assert dl._validate_url_scheme(url) == url

    def test_rejects_hostname_resolving_to_private(self):
        """评论①：域名解析到私网地址必须拒绝，不能因不是 IP 字面量就放行。"""
        with patch.object(dl.socket, "getaddrinfo", _fake_getaddrinfo_private):
            with pytest.raises(ValueError):
                dl._validate_url_scheme("http://evil.example.com/x")

    def test_rejects_unresolvable_hostname(self):
        def _fail(*args, **kwargs):
            raise socket.gaierror("no such host")
        with patch.object(dl.socket, "getaddrinfo", _fail):
            with pytest.raises(ValueError):
                dl._validate_url_scheme("http://no-such-host.invalid/x")

    @pytest.mark.parametrize("bad", [
        "file:///etc/passwd",
        "http://127.0.0.1:8000/x",
        "http://169.254.169.254/latest/meta-data/",
    ])
    def test_preview_rejects_before_popen(self, bad):
        """评论⑧⑨⑩：试听路径必须在启动 ffplay 前拒绝不安全 URL。

        独立于下载路径断言：即使下载路径校验仍在，preview 路径缺失校验
        也会让本测试失败。
        """
        with patch.object(dl.subprocess, "Popen") as popen:
            result = dl._preview_play(bad, "title")
        assert result == "q"
        popen.assert_not_called()

    @pytest.mark.parametrize("bad", [
        "file:///etc/passwd",
        "http://127.0.0.1:8000/x",
        "http://169.254.169.254/latest/meta-data/",
    ])
    def test_download_rejects_before_request(self, bad, tmp_path):
        """评论⑧⑨⑩：下载路径必须在发起网络请求前拒绝不安全 URL。

        独立于试听路径断言：即使 preview 路径校验仍在，下载路径缺失校验
        也会让本测试失败。
        """
        with patch.object(dl, "_safe_opener") as opener:
            ok = dl._download_url_to_file(bad, tmp_path / "x.bin")
        assert ok is False
        opener.open.assert_not_called()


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
