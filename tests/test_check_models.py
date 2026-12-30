from safety.check_models import CheckModels
from tests.helpers import LABELS, empty_rows, make_fake_model


def fire_model(tmp_path) -> dict:
    path = make_fake_model(tmp_path / "fire.onnx", empty_rows())
    return {"path": path, "labels": LABELS, "min_score": 0.5}


def test_a_model_is_loaded_once_and_kept(tmp_path):
    models = CheckModels({"fire": fire_model(tmp_path)})

    first = models.detector("fire")

    assert first is not None
    assert models.detector("fire") is first


def test_a_check_with_no_model_has_no_detector_and_no_problem(tmp_path):
    models = CheckModels({"fire": fire_model(tmp_path)})

    assert models.detector("exit") is None
    assert models.problems(["exit"]) == {}


def test_a_model_that_cannot_load_is_explained_once(tmp_path):
    missing = {"path": str(tmp_path / "missing.onnx"), "labels": LABELS, "min_score": 0.5}
    models = CheckModels({"ppe": missing})

    assert models.detector("ppe") is None
    assert models.detector("ppe") is None  # not tried again

    problems = models.problems(["fire", "ppe"])
    assert list(problems) == ["ppe"]
    assert problems["ppe"].startswith("No PPE boxes: could not load the PPE model.")
