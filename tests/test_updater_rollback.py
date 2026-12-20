"""回归：自动更新替换 mp.py / mp/ 目录时，中途失败必须整体回滚。

_apply_zip_update 在 py_compile 全部通过后才开始替换，但原实现先直接
覆盖 mp.py，再重命名旧 mp/ 目录并复制新目录。若重命名或复制失败，
mp.py 已是新版而 mp/ 仍是旧版，形成"半更新"状态；os.rename 的异常甚至
不在 try 内，会直接抛给调用方。
"""
import shutil
import zipfile
from pathlib import Path

import pytest

from mp import updater


def _make_zip(path: Path) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mp.py", "NEW_MP_PY = 1\n")
        zf.writestr("mp/__init__.py", "NEW_PKG = 1\n")
        zf.writestr("install.sh", "#!/bin/sh\necho new\n")


def _install_root(tmp_path: Path) -> Path:
    root = tmp_path / "install"
    (root / "mp").mkdir(parents=True)
    (root / "mp.py").write_text("OLD_MP_PY = 1\n", encoding="utf-8")
    (root / "mp" / "__init__.py").write_text("OLD_PKG = 1\n", encoding="utf-8")
    (root / "install.sh").write_text("#!/bin/sh\necho old\n", encoding="utf-8")
    return root


def _snapshot(root: Path) -> tuple[str, str, str]:
    return (
        (root / "mp.py").read_text(encoding="utf-8"),
        (root / "mp" / "__init__.py").read_text(encoding="utf-8"),
        (root / "install.sh").read_text(encoding="utf-8"),
    )


def test_successful_update_replaces_all_parts(tmp_path):
    zip_path = tmp_path / "update.zip"
    _make_zip(zip_path)
    root = _install_root(tmp_path)

    assert updater._apply_zip_update(str(zip_path), str(root)) is True
    assert (root / "mp.py").read_text(encoding="utf-8") == "NEW_MP_PY = 1\n"
    assert (root / "mp" / "__init__.py").read_text(encoding="utf-8") == "NEW_PKG = 1\n"
    assert (root / "install.sh").read_text(encoding="utf-8") == "#!/bin/sh\necho new\n"
    assert not (root / "mp.old").exists()
    assert not (root / "mp.py.old").exists()


def test_rename_failure_keeps_mp_py_and_package_unchanged(tmp_path, monkeypatch):
    zip_path = tmp_path / "update.zip"
    _make_zip(zip_path)
    root = _install_root(tmp_path)
    before = _snapshot(root)

    def _boom(*_args, **_kwargs):
        raise OSError("simulated rename failure")

    monkeypatch.setattr(updater.os, "rename", _boom)

    assert updater._apply_zip_update(str(zip_path), str(root)) is False
    assert _snapshot(root) == before, "mp.py 不能在 mp/ 尚未备份时就被覆盖"
    assert not (root / "mp.old").exists()
    assert not (root / "mp.py.old").exists()


def test_copytree_failure_rolls_back_mp_py(tmp_path, monkeypatch):
    zip_path = tmp_path / "update.zip"
    _make_zip(zip_path)
    root = _install_root(tmp_path)
    before = _snapshot(root)

    def _boom(*_args, **_kwargs):
        raise OSError("simulated copytree failure")

    monkeypatch.setattr(updater.shutil, "copytree", _boom)

    assert updater._apply_zip_update(str(zip_path), str(root)) is False
    assert _snapshot(root) == before, "mp/ 复制失败后 mp.py 必须一并回滚"
    assert not (root / "mp.old").exists()
    assert not (root / "mp.py.old").exists()


def test_copy2_failure_on_launcher_rolls_back(tmp_path, monkeypatch):
    """替换启动器本身失败时，也恢复到替换前的状态。"""
    zip_path = tmp_path / "update.zip"
    _make_zip(zip_path)
    root = _install_root(tmp_path)
    before = _snapshot(root)
    real_copy2 = shutil.copy2
    failed = False

    def _flaky(src, dst, *args, **kwargs):
        nonlocal failed
        # 只让「用新文件覆盖启动器」这一步失败；回滚时的恢复调用要放行
        if not failed and str(dst) == str(root / "mp.py"):
            failed = True
            raise OSError("simulated launcher copy failure")
        return real_copy2(src, dst, *args, **kwargs)

    monkeypatch.setattr(updater.shutil, "copy2", _flaky)

    assert updater._apply_zip_update(str(zip_path), str(root)) is False
    assert _snapshot(root) == before


def test_zip_slip_member_is_skipped(tmp_path):
    """安全解压仍跳过越界成员，回滚重构不能削弱 zip slip 防护。"""
    zip_path = tmp_path / "evil.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("mp.py", "NEW_MP_PY = 1\n")
        zf.writestr("mp/__init__.py", "NEW_PKG = 1\n")
        zf.writestr("../evil.py", "EVIL = 1\n")
    root = _install_root(tmp_path)

    assert updater._apply_zip_update(str(zip_path), str(root)) is True
    assert not (tmp_path / "evil.py").exists()
    assert (root / "mp.py").read_text(encoding="utf-8") == "NEW_MP_PY = 1\n"
