from __future__ import annotations

import json

import pytest

from tinyagentos.audio_cli import (
    NODE_ID_RE,
    parse_get_volume,
    parse_pw_dump,
    set_default_argv,
    set_mute_argv,
    set_volume_argv,
)

SINK_NAME = "alsa_output.pci-0000_00_1f.3.analog-output"
SOURCE_NAME = "alsa_input.pci-0000_00_1f.3.analog-input"

PW_DUMP_FIXTURE = json.dumps([
    {
        "id": 42,
        "type": "PipeWire:Interface:Node",
        "info": {
            "props": {
                "media.class": "Audio/Sink",
                "node.name": SINK_NAME,
                "node.description": "Starship/Masteris HDA Analog",
                "factory.name": "api.alsa.path",
            },
        },
    },
    {
        "id": 43,
        "type": "PipeWire:Interface:Node",
        "info": {
            "props": {
                "media.class": "Audio/Source",
                "node.name": SOURCE_NAME,
                "node.description": "Starship/Masteris HDA Analog",
            },
        },
    },
    {
        "id": 44,
        "type": "PipeWire:Interface:Node",
        "info": {
            "props": {
                "media.class": "Video/Source",
                "node.name": "v4l2_input.video0",
                "node.description": "USB Camera",
            },
        },
    },
    {
        "id": 99,
        "type": "PipeWire:Interface:Metadata",
        "props": {
            "metadata.name": "default",
            "default.audio.sink": {"name": SINK_NAME},
            "default.audio.source": {"name": SOURCE_NAME},
        },
    },
])

PW_DUMP_WITHOUT_METADATA = json.dumps([
    obj for obj in json.loads(PW_DUMP_FIXTURE)
    if obj.get("type") != "PipeWire:Interface:Metadata"
])

BAD_NODES = ["1 && reboot", "-1", "1234567", ""]


def test_parse_get_volume_plain():
    assert parse_get_volume("Volume: 0.62") == {"volume": 0.62, "muted": False}


def test_parse_get_volume_muted():
    assert parse_get_volume("Volume: 0.62 [MUTED]") == {"volume": 0.62, "muted": True}


def test_parse_get_volume_garbage():
    assert parse_get_volume("garbage output") is None
    assert parse_get_volume("") is None
    assert parse_get_volume("Volume: abc") is None


def test_parse_pw_dump_fixture():
    result = parse_pw_dump(PW_DUMP_FIXTURE)
    assert result == {
        "sinks": [
            {
                "id": 42,
                "name": SINK_NAME,
                "description": "Starship/Masteris HDA Analog",
            }
        ],
        "sources": [
            {
                "id": 43,
                "name": SOURCE_NAME,
                "description": "Starship/Masteris HDA Analog",
            }
        ],
        "default_sink": SINK_NAME,
        "default_source": SOURCE_NAME,
    }


def test_parse_pw_dump_ignores_video_source():
    result = parse_pw_dump(PW_DUMP_FIXTURE)
    names = [node["name"] for node in result["sinks"] + result["sources"]]
    assert "v4l2_input.video0" not in names


def test_parse_pw_dump_metadata_absent():
    result = parse_pw_dump(PW_DUMP_WITHOUT_METADATA)
    assert result["default_sink"] is None
    assert result["default_source"] is None
    assert len(result["sinks"]) == 1
    assert len(result["sources"]) == 1


def test_parse_pw_dump_invalid_json():
    assert parse_pw_dump("not json") == {
        "sinks": [],
        "sources": [],
        "default_sink": None,
        "default_source": None,
    }


def test_parse_pw_dump_metadata_string_value():
    text = json.dumps([
        {
            "id": 99,
            "type": "PipeWire:Interface:Metadata",
            "props": {
                "metadata.name": "default",
                "default.audio.sink": "{ index : 42, name : %s }" % SINK_NAME,
            },
        },
    ])
    result = parse_pw_dump(text)
    assert result["default_sink"] == SINK_NAME
    assert result["default_source"] is None


def test_node_id_re():
    assert NODE_ID_RE.fullmatch("1")
    assert NODE_ID_RE.fullmatch("123456")
    assert not NODE_ID_RE.fullmatch("1234567")
    assert not NODE_ID_RE.fullmatch("-1")


def test_set_volume_argv_valid():
    assert set_volume_argv("123", 0.75) == ["wpctl", "set-volume", "123", "0.75"]
    assert set_volume_argv("@DEFAULT_AUDIO_SINK@", 0.5) == [
        "wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "0.50",
    ]


def test_set_volume_argv_clamps_high():
    assert set_volume_argv("123", 2.0) == ["wpctl", "set-volume", "123", "1.50"]


def test_set_volume_argv_clamps_low():
    assert set_volume_argv("123", -1.0) == ["wpctl", "set-volume", "123", "0.00"]


@pytest.mark.parametrize("node", BAD_NODES)
def test_set_volume_argv_rejects_bad_node(node):
    with pytest.raises(ValueError):
        set_volume_argv(node, 0.5)


@pytest.mark.parametrize("node", BAD_NODES)
def test_set_mute_argv_rejects_bad_node(node):
    with pytest.raises(ValueError):
        set_mute_argv(node, True)


@pytest.mark.parametrize("node", BAD_NODES)
def test_set_default_argv_rejects_bad_node(node):
    with pytest.raises(ValueError):
        set_default_argv(node)


def test_set_mute_argv_valid():
    assert set_mute_argv("123", True) == ["wpctl", "set-muted", "123", "true"]
    assert set_mute_argv("@DEFAULT_AUDIO_SINK@", False) == [
        "wpctl", "set-muted", "@DEFAULT_AUDIO_SINK@", "false",
    ]


def test_set_default_argv_valid():
    assert set_default_argv("123") == ["wpctl", "set-default", "123"]
    assert set_default_argv("@DEFAULT_AUDIO_SINK@") == [
        "wpctl", "set-default", "@DEFAULT_AUDIO_SINK@",
    ]