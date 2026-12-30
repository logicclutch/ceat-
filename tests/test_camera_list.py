import json
import os
import re
import stat

import pytest

from safety.camera_list import CameraList, check_camera, file_name, load_cameras, save_cameras

MIXER = {
    "name": "mixer_1",
    "area": "Mixing",
    "source": "rtsp://admin:secret@192.168.1.10:554/stream1",
    "checks": ["fire", "ppe"],
}
DOCK = {"name": "dock_1", "area": "Warehouse", "source": "videos/dock.mp4", "checks": ["exit"]}


def changed(**changes):
    return {**MIXER, **changes}


def test_saved_cameras_load_back_the_same(tmp_path):
    path = tmp_path / "cameras.json"

    save_cameras(path, [MIXER, DOCK])

    assert load_cameras(path) == [MIXER, DOCK]


def test_only_the_owner_can_read_the_saved_file(tmp_path):
    path = tmp_path / "cameras.json"

    save_cameras(path, [MIXER])

    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not (tmp_path / "cameras.tmp").exists()


def test_no_file_means_no_cameras(tmp_path):
    assert load_cameras(tmp_path / "cameras.json") == []


def test_a_broken_file_says_so(tmp_path):
    path = tmp_path / "cameras.json"
    path.write_text('[{"name": "mixer_1", ')

    with pytest.raises(ValueError, match="not valid JSON"):
        load_cameras(path)


def test_the_file_must_hold_a_list(tmp_path):
    path = tmp_path / "cameras.json"
    path.write_text(json.dumps({"mixer_1": MIXER}))

    with pytest.raises(ValueError, match="list"):
        load_cameras(path)


def test_two_cameras_cannot_have_the_same_name(tmp_path):
    path = tmp_path / "cameras.json"
    path.write_text(json.dumps([MIXER, {**DOCK, "name": "mixer_1"}]))

    with pytest.raises(ValueError, match="Two cameras are called mixer_1"):
        load_cameras(path)


def test_a_bad_camera_in_the_file_is_refused(tmp_path):
    path = tmp_path / "cameras.json"
    path.write_text(json.dumps([changed(checks=[])]))

    with pytest.raises(ValueError, match="tick"):
        load_cameras(path)


@pytest.mark.parametrize(
    "name",
    [
        "mixer_1", "Mixer 1", "Press #4 (north)", "मिक्सर 1",
        "<b>x", "...", "=1+1", "x" * 40,
    ],
)
def test_any_name_passes(name):
    check_camera(changed(name=name))


@pytest.mark.parametrize("name", ["", "   ", "x" * 41])
def test_a_blank_or_too_long_name_is_refused(name):
    with pytest.raises(ValueError, match="at most 40"):
        check_camera(changed(name=name))


# The name goes in web addresses, and these three break a web address.
@pytest.mark.parametrize("name", ["mixer/1", ".", ".."])
def test_a_name_that_breaks_web_addresses_is_refused(name):
    with pytest.raises(ValueError, match="web addresses"):
        check_camera(changed(name=name))


def test_a_simple_name_is_its_own_file_name():
    assert file_name("mixer_1") == "mixer_1"


def test_other_names_get_a_safe_file_name():
    for name in ["Mixer 1", "../x", "मिक्सर", "a\\b", "..."]:
        safe = file_name(name)
        assert re.fullmatch(r"[a-z0-9_-]+", safe), safe


def test_names_that_differ_only_in_capitals_get_different_files():
    # On a Mac "Mixer 1" and "mixer 1" would be the same file.
    assert file_name("Mixer 1").lower() != file_name("mixer 1").lower()


@pytest.mark.parametrize("area", ["Mixing", "Rubber store", "Bay 2 (north)", "Curing-1"])
def test_good_areas_pass(area):
    check_camera(changed(area=area))


@pytest.mark.parametrize("area", ["", " Mixing", "<b>Mixing</b>", "x" * 41])
def test_bad_areas_are_refused(area):
    with pytest.raises(ValueError, match="area"):
        check_camera(changed(area=area))


@pytest.mark.parametrize("checks", [[], ["fire", "fire"], ["smoke"]])
def test_bad_check_lists_are_refused(checks):
    with pytest.raises(ValueError, match="tick"):
        check_camera(changed(checks=checks))


@pytest.mark.parametrize("source", ["", "http://192.168.1.10/video", "x" * 1001])
def test_bad_sources_are_refused(source):
    with pytest.raises(ValueError, match="source"):
        check_camera(changed(source=source))


@pytest.mark.parametrize(
    "camera",
    [
        "mixer_1",
        {"name": "mixer_1", "area": "Mixing", "source": "a.mp4"},
        {**MIXER, "colour": "red"},
        {**MIXER, "checks": "fire"},
        {**MIXER, "area": 7},
    ],
)
def test_a_camera_of_the_wrong_shape_is_refused(camera):
    with pytest.raises(ValueError, match="name, area, source and checks"):
        check_camera(camera)


def test_camera_list_reads_the_file_again_after_a_change(tmp_path):
    path = tmp_path / "cameras.json"
    save_cameras(path, [MIXER])
    cameras = CameraList(path)
    assert cameras.all() == [MIXER]

    save_cameras(path, [MIXER, DOCK])

    assert cameras.all() == [MIXER, DOCK]


def test_camera_list_with_no_file_is_empty(tmp_path):
    assert CameraList(tmp_path / "cameras.json").all() == []


def test_camera_list_keeps_the_old_cameras_when_the_file_breaks(tmp_path, caplog):
    path = tmp_path / "cameras.json"
    save_cameras(path, [MIXER])
    cameras = CameraList(path)
    cameras.all()

    path.write_text("[{")
    os.utime(path, ns=(1, 1))  # a different time, as if saved later

    assert cameras.all() == [MIXER]
    assert "not valid JSON" in caplog.text
    assert "secret" not in caplog.text


def test_camera_list_gives_a_copy(tmp_path):
    path = tmp_path / "cameras.json"
    save_cameras(path, [MIXER])
    cameras = CameraList(path)

    cameras.all()[0]["checks"].append("exit")

    assert cameras.all() == [MIXER]


def test_camera_list_by_name_and_areas(tmp_path):
    path = tmp_path / "cameras.json"
    press = {**DOCK, "name": "press_4", "area": "Mixing"}
    save_cameras(path, [MIXER, DOCK, press])
    cameras = CameraList(path)

    assert cameras.by_name() == {"mixer_1": MIXER, "dock_1": DOCK, "press_4": press}
    # Each area once, in the order of the cameras.
    assert cameras.areas() == ["Mixing", "Warehouse"]


def test_messages_never_show_the_camera_address():
    with pytest.raises(ValueError) as error:
        check_camera(changed(name=""))

    assert "secret" not in str(error.value)
