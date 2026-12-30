import numpy as np
import pytest

from safety.detector import Detector, load_detector, resize_with_padding, yolov5_input
from tests.helpers import FAKE_MODEL_ROWS, LABELS, empty_rows, make_fake_model

# Each model row is: x, y, w, h, "something is here", fire, smoke, steam.
# Row 0 is grid cell (0, 0) and row 9 is grid cell (1, 1). Both cells are 8 pixels.
# x = y = 0.5 puts the box centre in the middle of its cell.
# w = h = 0 gives a box of exactly one cell, because the model gives log sizes.

FRAME_64 = np.zeros((64, 64, 3), dtype=np.uint8)


def detector_with(tmp_path, rows, min_score=0.5):
    model_path = make_fake_model(tmp_path / "model.onnx", rows)
    return Detector(model_path, LABELS, min_score)


def test_finds_a_box_and_maps_it_back_to_the_frame(tmp_path):
    rows = empty_rows()
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.1, 0.8, 0.0]  # smoke in cell (1, 1)
    detector = detector_with(tmp_path, rows)

    # The frame is twice the model size, so the box doubles too:
    # model pixels (8, 8, 16, 16) become frame pixels (16, 16, 32, 32).
    detections = detector.detect(np.zeros((128, 128, 3), dtype=np.uint8))

    assert len(detections) == 1
    assert detections[0].label == "smoke"
    assert detections[0].score == pytest.approx(0.72)
    assert detections[0].box == (16, 16, 32, 32)


def test_each_model_uses_few_threads_that_sleep_when_idle(tmp_path):
    # Every check runs many cameras at once. A model taking every core for each of them
    # buried the computer, so a model gets 2 threads and they do not spin while waiting.
    detector = detector_with(tmp_path, empty_rows())
    options = detector.session.get_session_options()

    assert options.intra_op_num_threads == 2
    assert options.get_session_config_entry("session.intra_op.allow_spinning") == "0"


def test_ignores_guesses_below_min_score(tmp_path):
    rows = empty_rows()
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.1, 0.4, 0.0]  # smoke score 0.9 x 0.4 = 0.36

    assert detector_with(tmp_path, rows).detect(FRAME_64) == []


def test_keeps_only_the_best_of_two_same_label_boxes_on_one_spot(tmp_path):
    rows = empty_rows()
    rows[0] = [1.5, 1.5, 0, 0, 0.9, 0.0, 0.9, 0.0]  # smoke 0.81, box (8, 8, 16, 16)
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.0, 0.7, 0.0]  # smoke 0.63, the same box

    detections = detector_with(tmp_path, rows).detect(FRAME_64)

    assert len(detections) == 1
    assert detections[0].score == pytest.approx(0.81)


def test_keeps_boxes_on_one_spot_when_labels_differ(tmp_path):
    rows = empty_rows()
    rows[0] = [1.5, 1.5, 0, 0, 0.9, 0.9, 0.0, 0.0]  # fire, box (8, 8, 16, 16)
    rows[9] = [0.5, 0.5, 0, 0, 0.9, 0.0, 0.9, 0.0]  # smoke, the same box

    detections = detector_with(tmp_path, rows).detect(FRAME_64)

    assert sorted(d.label for d in detections) == ["fire", "smoke"]


def test_cuts_boxes_at_the_frame_edge(tmp_path):
    rows = empty_rows()
    rows[63] = [1.0, 1.0, 0, 0, 0.9, 0.9, 0.0, 0.0]  # cell (7, 7), centre on corner (64, 64)

    detections = detector_with(tmp_path, rows).detect(FRAME_64)

    assert detections[0].box == (60, 60, 64, 64)


def test_fails_at_start_when_labels_do_not_match_the_model(tmp_path):
    model_path = make_fake_model(tmp_path / "model.onnx", empty_rows())

    with pytest.raises(ValueError, match="labels"):
        Detector(model_path, ["fire", "smoke"], 0.5)


def test_resize_with_padding_keeps_the_shape_and_fills_grey():
    frame = np.full((50, 100, 3), 255, dtype=np.uint8)  # wide frame, 100 x 50

    image, scale = resize_with_padding(frame, 64, 64)

    assert image.shape == (1, 3, 64, 64)
    assert image.dtype == np.float32
    assert scale == pytest.approx(0.64)
    assert (image[0, :, :32, :] == 255).all()  # the frame, now 64 x 32
    assert (image[0, :, 32:, :] == 114).all()  # grey padding below it


# A YOLOv5 model gives 3 rows per grid cell, and its x, y, w, h are the box
# centre and size, already in model pixels.


def yolov5_rows() -> np.ndarray:
    return np.zeros((3 * FAKE_MODEL_ROWS, 5 + len(LABELS)), dtype=np.float32)


def yolov5_detector(tmp_path, rows, min_score=0.5):
    model_path = make_fake_model(tmp_path / "yolov5.onnx", rows)
    return Detector(model_path, LABELS, min_score, kind="yolov5")


def test_yolov5_finds_a_box_given_in_model_pixels(tmp_path):
    rows = yolov5_rows()
    rows[5] = [32, 32, 16, 16, 0.9, 0.1, 0.8, 0.0]  # smoke, box (24, 24, 40, 40) in the model
    detector = yolov5_detector(tmp_path, rows)

    # The frame is twice the model size, so the box doubles too.
    detections = detector.detect(np.zeros((128, 128, 3), dtype=np.uint8))

    assert len(detections) == 1
    assert detections[0].label == "smoke"
    assert detections[0].score == pytest.approx(0.72)
    assert detections[0].box == (48, 48, 80, 80)


def test_yolov5_undoes_the_grey_bands_above_and_below(tmp_path):
    rows = yolov5_rows()
    rows[5] = [32, 32, 16, 16, 0.9, 0.9, 0.0, 0.0]  # fire, box (24, 24, 40, 40) in the model
    detector = yolov5_detector(tmp_path, rows)

    # A 128 x 64 frame shrinks to 64 x 32, with a 16-pixel grey band above and below.
    detections = detector.detect(np.zeros((64, 128, 3), dtype=np.uint8))

    assert detections[0].box == (48, 16, 80, 48)


def test_yolov5_input_is_centred_rgb_and_0_to_1():
    frame = np.zeros((50, 100, 3), dtype=np.uint8)
    frame[:, :, 0] = 255  # blue, because OpenCV frames are BGR

    image, scale, left, top = yolov5_input(frame, 64, 64)

    assert image.shape == (1, 3, 64, 64)
    assert image.dtype == np.float32
    assert scale == pytest.approx(0.64)
    assert (left, top) == (0, 16)
    assert (image[0, 2, 16:48, :] == 1).all()  # blue is last in RGB
    assert (image[0, 0, 16:48, :] == 0).all()  # and there is no red
    assert np.allclose(image[0, :, :16, :], 114 / 255)  # grey band above
    assert np.allclose(image[0, :, 48:, :], 114 / 255)  # grey band below


def test_an_unknown_model_kind_is_refused(tmp_path):
    model_path = make_fake_model(tmp_path / "model.onnx", empty_rows())

    with pytest.raises(ValueError, match="kind"):
        Detector(model_path, LABELS, 0.5, kind="yolov9")


def test_a_yolox_model_set_up_as_yolov5_fails_at_start(tmp_path):
    model_path = make_fake_model(tmp_path / "model.onnx", empty_rows())  # YOLOX row count

    with pytest.raises(ValueError, match="kind"):
        Detector(model_path, LABELS, 0.5, kind="yolov5")


def test_load_detector_reads_the_kind_from_the_settings(tmp_path):
    model_path = make_fake_model(tmp_path / "yolov5.onnx", yolov5_rows())
    settings = {"path": model_path, "labels": LABELS, "min_score": 0.5, "kind": "yolov5"}

    assert load_detector(settings).kind == "yolov5"


def test_load_detector_uses_yolox_when_no_kind_is_given(tmp_path):
    model_path = make_fake_model(tmp_path / "model.onnx", empty_rows())
    settings = {"path": model_path, "labels": LABELS, "min_score": 0.5}

    assert load_detector(settings).kind == "yolox"


def test_fails_at_start_when_the_labels_are_not_in_the_models_own_order(tmp_path):
    names = {0: "smoke", 1: "fire", 2: "steam"}  # saved in the file by YOLOv5's export
    model_path = make_fake_model(tmp_path / "yolov5.onnx", yolov5_rows(), names)

    with pytest.raises(ValueError, match="order"):
        Detector(model_path, ["fire", "smoke", "steam"], 0.5, kind="yolov5")


def test_labels_that_match_the_names_saved_in_the_model_are_accepted(tmp_path):
    names = {0: "fire", 1: "smoke", 2: "steam"}
    model_path = make_fake_model(tmp_path / "yolov5.onnx", yolov5_rows(), names)

    assert Detector(model_path, LABELS, 0.5, kind="yolov5").labels == LABELS


def test_capital_letters_in_the_saved_names_do_not_matter(tmp_path):
    names = {0: "Fire", 1: "Smoke", 2: "Steam"}  # some models were trained with capitals
    model_path = make_fake_model(tmp_path / "yolov5.onnx", yolov5_rows(), names)

    assert Detector(model_path, LABELS, 0.5, kind="yolov5").labels == LABELS


# A YOLOv8 model gives 1 row per grid cell, with no "something is here"
# score. Its output is turned on its side: one column per guess, not one row.


def yolov8_rows() -> np.ndarray:
    """One row per guess: x, y, w, h, then fire, smoke, steam."""
    return np.zeros((FAKE_MODEL_ROWS, 4 + len(LABELS)), dtype=np.float32)


def yolov8_detector(tmp_path, rows, min_score=0.5):
    model_path = make_fake_model(tmp_path / "yolov8.onnx", rows.T)  # on its side, like YOLOv8
    return Detector(model_path, LABELS, min_score, kind="yolov8")


def test_yolov8_finds_a_box_and_its_score_is_the_label_score(tmp_path):
    rows = yolov8_rows()
    rows[5] = [32, 32, 16, 16, 0.1, 0.8, 0.0]  # smoke, box (24, 24, 40, 40) in the model
    detector = yolov8_detector(tmp_path, rows)

    detections = detector.detect(np.zeros((128, 128, 3), dtype=np.uint8))

    assert len(detections) == 1
    assert detections[0].label == "smoke"
    assert detections[0].score == pytest.approx(0.8)
    assert detections[0].box == (48, 48, 80, 80)


def test_yolov8_undoes_the_grey_bands_like_yolov5(tmp_path):
    rows = yolov8_rows()
    rows[5] = [32, 32, 16, 16, 0.9, 0.0, 0.0]  # fire, box (24, 24, 40, 40) in the model
    detector = yolov8_detector(tmp_path, rows)

    detections = detector.detect(np.zeros((64, 128, 3), dtype=np.uint8))

    assert detections[0].box == (48, 16, 80, 48)


def test_yolov8_ignores_guesses_below_min_score(tmp_path):
    rows = yolov8_rows()
    rows[5] = [32, 32, 16, 16, 0.0, 0.4, 0.0]

    assert yolov8_detector(tmp_path, rows).detect(FRAME_64) == []


def test_a_yolov5_model_set_up_as_yolov8_fails_at_start(tmp_path):
    model_path = make_fake_model(tmp_path / "yolov5.onnx", yolov5_rows())

    with pytest.raises(ValueError, match="kind"):
        Detector(model_path, LABELS, 0.5, kind="yolov8")
