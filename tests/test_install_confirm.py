"""回归：所有 sudo 系统依赖安装路径都必须先取得用户确认。"""

import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mp import utils


def _linux_without_ffmpeg():
    """让 check_ffmpeg 认为处于无 ffmpeg 但有 apt 的 Linux。"""
    def which(name):
        return "/usr/bin/apt" if name == "apt" else None

    return patch.object(utils.shutil, "which", side_effect=which)


def test_check_ffmpeg_does_not_sudo_without_confirmation():
    with _linux_without_ffmpeg(), \
         patch("builtins.input", return_value="n"), \
         patch.object(utils.subprocess, "run") as run:
        utils.check_ffmpeg()
    cmds = [call.args[0] for call in run.call_args_list]
    assert not any(cmd and cmd[0] == "sudo" for cmd in cmds)


def test_check_ffmpeg_respects_eof_as_cancel():
    with _linux_without_ffmpeg(), \
         patch("builtins.input", side_effect=EOFError), \
         patch.object(utils.subprocess, "run") as run:
        utils.check_ffmpeg()
    cmds = [call.args[0] for call in run.call_args_list]
    assert not any(cmd and cmd[0] == "sudo" for cmd in cmds)


def test_check_ffmpeg_installs_after_confirmation():
    with _linux_without_ffmpeg(), \
         patch("builtins.input", return_value="y"), \
         patch.object(utils.subprocess, "run") as run:
        utils.check_ffmpeg()
    cmds = [call.args[0] for call in run.call_args_list]
    assert ["sudo", "apt", "update"] in cmds
    assert ["sudo", "apt", "install", "-y", "ffmpeg"] in cmds


def test_install_system_dependencies_still_confirms():
    with patch.object(utils.subprocess, "run") as run, \
         patch("builtins.input", return_value="n"):
        # 让 `which apt` 探测通过
        run.return_value.returncode = 0
        utils.install_system_dependencies()
    cmds = [call.args[0] for call in run.call_args_list]
    assert not any(cmd and cmd[0] == "sudo" for cmd in cmds)
