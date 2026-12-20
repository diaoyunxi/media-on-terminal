"""回归：ffprobe 输出中的 N/A 字段不应让整份媒体信息丢失。

ffprobe 对 VBR 音频、部分流媒体/容器常把 duration、bit_rate、
sample_rate、r_frame_rate 等字段报成 "N/A"。MediaInfo.get_info 把这些
字段直接交给 float()/int()，一旦某个字段是 "N/A" 就抛 ValueError，
被外层 `except Exception: pass` 吞掉后返回全零默认值，导致标题、
艺术家、时长、分辨率等所有信息一起丢失。
"""
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from mp.media_info import MediaInfo


def _probe(payload, tmp_path):
    """让 get_info 读到指定的 ffprobe JSON，不依赖真实 ffprobe。"""
    media = tmp_path / "song.mp3"
    media.write_bytes(b"fake")
    result = SimpleNamespace(returncode=0, stdout=json.dumps(payload))
    with patch("mp.media_info.subprocess.run", return_value=result):
        return MediaInfo.get_info(media)


def _base_payload():
    return {
        "format": {
            "duration": "230.5",
            "bit_rate": "320000",
            "tags": {"title": "标题", "artist": "艺术家", "album": "专辑"},
        },
        # 故意把 video 放在 audio 前面：一旦某个字段解析抛异常，
        # 后面的流也会全部丢失，更容易暴露"一个 N/A 吞掉整份信息"的问题。
        "streams": [
            {
                "codec_type": "video",
                "width": 1920,
                "height": 1080,
                "r_frame_rate": "30/1",
            },
            {
                "codec_type": "audio",
                "codec_name": "mp3",
                "sample_rate": "44100",
                "channels": 2,
            },
        ],
    }


def test_normal_probe_keeps_all_fields(tmp_path):
    info = _probe(_base_payload(), tmp_path)
    assert info["duration"] == 230.5
    assert info["bit_rate"] == 320000
    assert info["title"] == "标题"
    assert info["artist"] == "艺术家"
    assert info["album"] == "专辑"
    assert info["codec"] == "mp3"
    assert info["sample_rate"] == 44100
    assert info["channels"] == 2
    assert (info["width"], info["height"]) == (1920, 1080)
    assert info["fps"] == 30.0


@pytest.mark.parametrize("field", ["duration", "bit_rate"])
def test_na_format_field_does_not_discard_tags(tmp_path, field):
    payload = _base_payload()
    payload["format"][field] = "N/A"
    info = _probe(payload, tmp_path)
    # 标签与其它数值字段仍应正常解析
    assert info["title"] == "标题"
    assert info["artist"] == "艺术家"
    assert info["album"] == "专辑"
    assert info[field] == 0
    if field == "bit_rate":
        assert info["duration"] == 230.5
    else:
        assert info["bit_rate"] == 320000
    assert info["sample_rate"] == 44100
    assert info["fps"] == 30.0


def test_na_sample_rate_does_not_discard_audio_and_video(tmp_path):
    payload = _base_payload()
    payload["streams"][1]["sample_rate"] = "N/A"
    info = _probe(payload, tmp_path)
    assert info["codec"] == "mp3"
    assert info["channels"] == 2
    assert info["sample_rate"] == 0
    assert info["title"] == "标题"
    assert (info["width"], info["height"]) == (1920, 1080)


def test_na_frame_rate_does_not_discard_later_streams(tmp_path):
    payload = _base_payload()
    payload["streams"][0]["r_frame_rate"] = "N/A/1"
    info = _probe(payload, tmp_path)
    assert (info["width"], info["height"]) == (1920, 1080)
    assert info["fps"] == 0
    assert info["duration"] == 230.5
    assert info["title"] == "标题"
    assert info["codec"] == "mp3"
    assert info["sample_rate"] == 44100


def test_zero_denominator_frame_rate_is_ignored(tmp_path):
    payload = _base_payload()
    payload["streams"][0]["r_frame_rate"] = "30/0"
    info = _probe(payload, tmp_path)
    assert info["fps"] == 0
    assert (info["width"], info["height"]) == (1920, 1080)
    assert info["codec"] == "mp3"
