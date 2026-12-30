"""Find things like fire and smoke in a camera frame.

The model is a YOLOX, YOLOv5 or YOLOv8 model saved as an ONNX file. The settings
file says which kind it is and gives its labels. ONNX Runtime runs it on
the CPU. For each frame we:
  1. resize the frame to the model's input size,
  2. run the model,
  3. turn the model's raw numbers into labelled boxes.

The kinds want the picture in different ways:
  - YOLOX: picture in the top-left corner, BGR colours, numbers 0 to 255.
  - YOLOv5 and YOLOv8: picture in the middle, RGB colours, numbers 0 to 1.
"""

import ast
from dataclasses import dataclass

import cv2
import numpy as np
import onnxruntime

# The kinds of model we can read. A settings file without a kind means YOLOX.
KINDS = ("yolox", "yolov5", "yolov8")

# All kinds fill the empty part of a resized image with this grey.
PADDING_GREY = 114

# All kinds split the image into 3 grids. These are their cell sizes in pixels.
GRID_CELL_SIZES = (8, 16, 32)

# YOLOX and YOLOv8 make 1 guess per grid cell, YOLOv5 makes 3.
ROWS_PER_CELL = {"yolox": 1, "yolov5": 3, "yolov8": 1}

# Numbers before the label scores in each row: x, y, w, h, and for YOLOX and
# YOLOv5 a "something is here" score. YOLOv8 has no such score.
SCORE_START = {"yolox": 5, "yolov5": 5, "yolov8": 4}

# Two boxes with the same label that overlap more than this are one thing
# found twice. 0.45 is the value YOLOX and YOLOv5 use.
DUPLICATE_OVERLAP = 0.45

Box = tuple[int, int, int, int]  # left, top, right, bottom, in pixels


@dataclass(frozen=True)
class Detection:
    """One thing the model found in a frame."""

    label: str
    score: float  # 0 to 1, how sure the model is
    box: Box

    @property
    def area(self) -> int:
        return box_area(self.box)


# Each check runs many cameras at once, and each camera uses the model. With every core per
# model the computer was buried, so a model gets only a few threads.
THREADS_PER_MODEL = 2


def few_threads() -> onnxruntime.SessionOptions:
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = THREADS_PER_MODEL
    # Threads waiting for work sleep instead of spinning, so they leave the CPU to others.
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return options


class Detector:
    """Runs a YOLOX, YOLOv5 or YOLOv8 model on camera frames."""

    def __init__(self, model_path: str, labels: list[str], min_score: float, kind: str = "yolox"):
        if kind not in KINDS:
            raise ValueError(f"The model kind must be one of {KINDS}, not {kind!r}.")

        self.session = onnxruntime.InferenceSession(
            model_path, sess_options=few_threads(), providers=["CPUExecutionProvider"]
        )
        model_input = self.session.get_inputs()[0]
        _, _, height, width = model_input.shape
        if not isinstance(width, int) or not isinstance(height, int):
            raise ValueError(f"{model_path} needs a fixed input size, e.g. 416 x 416.")
        check_label_order(self.session, labels)

        self.kind = kind
        self.input_name = model_input.name
        self.input_width = width
        self.input_height = height
        self.labels = labels
        self.min_score = min_score
        self.cell_x, self.cell_y, self.cell_size = make_grid(width, height)

        # Test run on a black image, so a wrong model fails now, not later.
        self.detect(np.zeros((height, width, 3), dtype=np.uint8))

    def detect(self, frame: np.ndarray) -> list[Detection]:
        """Return everything the model found in one BGR frame."""
        image, scale, left, top = self._model_input(frame)
        rows = self.session.run(None, {self.input_name: image})[0][0]
        if self.kind == "yolov8":
            rows = rows.T  # YOLOv8 gives one column per guess, so turn it into rows
        self._check_rows(rows)

        # Each row is: x, y, w, h, maybe a "something is here" score, then one score per label.
        # Remove the grey bands and undo the resize, to get frame pixels.
        centre_x, centre_y, width, height = self._boxes_in_model_pixels(rows)
        centre_x = (centre_x - left) / scale
        centre_y = (centre_y - top) / scale
        half_width = width / scale / 2
        half_height = height / scale / 2

        label_scores = self._label_scores(rows)
        best_labels = label_scores.argmax(axis=1)
        best_scores = label_scores.max(axis=1)

        frame_height, frame_width = frame.shape[:2]
        detections = []
        for i in np.flatnonzero(best_scores >= self.min_score):
            box = (
                limit(centre_x[i] - half_width[i], frame_width),
                limit(centre_y[i] - half_height[i], frame_height),
                limit(centre_x[i] + half_width[i], frame_width),
                limit(centre_y[i] + half_height[i], frame_height),
            )
            label = self.labels[best_labels[i]]
            detections.append(Detection(label, float(best_scores[i]), box))

        return remove_duplicates(detections)

    def _model_input(self, frame: np.ndarray) -> tuple[np.ndarray, float, int, int]:
        """The picture the model wants, the scale, and the left and top grey bands."""
        if self.kind in ("yolov5", "yolov8"):
            return yolov5_input(frame, self.input_width, self.input_height)
        image, scale = resize_with_padding(frame, self.input_width, self.input_height)
        return image, scale, 0, 0

    def _boxes_in_model_pixels(self, rows: np.ndarray) -> tuple[np.ndarray, ...]:
        """The centre x, centre y, width and height of every row's box."""
        if self.kind in ("yolov5", "yolov8"):
            return rows[:, 0], rows[:, 1], rows[:, 2], rows[:, 3]

        # YOLOX gives x and y in grid cells, and w and h as log sizes.
        centre_x = (rows[:, 0] + self.cell_x) * self.cell_size
        centre_y = (rows[:, 1] + self.cell_y) * self.cell_size
        width = np.exp(rows[:, 2]) * self.cell_size
        height = np.exp(rows[:, 3]) * self.cell_size
        return centre_x, centre_y, width, height

    def _label_scores(self, rows: np.ndarray) -> np.ndarray:
        """One score per row and label, from 0 to 1."""
        if self.kind == "yolov8":
            return rows[:, 4:]
        # Score for a label = "something is here" x "it is this label".
        return rows[:, 4:5] * rows[:, 5:]

    def _check_rows(self, rows: np.ndarray) -> None:
        columns = SCORE_START[self.kind] + len(self.labels)
        expected = (len(self.cell_x) * ROWS_PER_CELL[self.kind], columns)
        if rows.shape != expected:
            raise ValueError(
                f"Model output has shape {rows.shape}, but a {self.kind} model with "
                f"{len(self.labels)} labels gives {expected}. "
                f"Check the kind and the labels in the settings: {self.labels}"
            )


def check_label_order(session: onnxruntime.InferenceSession, labels: list[str]) -> None:
    """Stop at the start if the labels are not in the model's own order.

    YOLOv5's and YOLOv8's export saves the names in the file, e.g. {0: 'smoke', 1: 'fire'}.
    A wrong order would call fire "smoke". Files without names are not checked.
    Capital letters do not matter: a model's "Forklift" is our "forklift".
    """
    saved = session.get_modelmeta().custom_metadata_map.get("names")
    if saved is None:
        return
    names = ast.literal_eval(saved)  # only reads plain values, never runs code
    in_order = [names[number] for number in sorted(names)]
    if [name.lower() for name in in_order] != [label.lower() for label in labels]:
        raise ValueError(
            f"The model's labels are {in_order}, in that order, "
            f"but the settings say {labels}. Use the model's order."
        )


def load_detector(model: dict) -> Detector:
    """Make a Detector from a model block of a settings file. `kind` may be left out."""
    kind = model.get("kind", "yolox")
    return Detector(model["path"], model["labels"], model["min_score"], kind)


def resize_with_padding(frame: np.ndarray, width: int, height: int) -> tuple[np.ndarray, float]:
    """Resize the frame to fit width x height without stretching it.

    The frame goes in the top-left corner and the rest is grey, the same way
    YOLOX was trained. Returns the model input and the scale we used.
    """
    scale = min(width / frame.shape[1], height / frame.shape[0])
    new_width = int(frame.shape[1] * scale)
    new_height = int(frame.shape[0] * scale)

    padded = np.full((height, width, 3), PADDING_GREY, dtype=np.uint8)
    padded[:new_height, :new_width] = cv2.resize(frame, (new_width, new_height))

    # The model wants decimal numbers in the shape (1, 3, height, width).
    image = padded.transpose(2, 0, 1)[np.newaxis]
    return np.ascontiguousarray(image, dtype=np.float32), scale


def yolov5_input(frame: np.ndarray, width: int, height: int) -> tuple[np.ndarray, float, int, int]:
    """Resize the frame to fit width x height without stretching it.

    The frame goes in the middle with grey bands around it, the same way
    YOLOv5 was trained. Returns the model input, the scale we used, and the
    width of the left band and the height of the top band.
    """
    scale = min(width / frame.shape[1], height / frame.shape[0])
    new_width = round(frame.shape[1] * scale)
    new_height = round(frame.shape[0] * scale)
    # YOLOv5 rounds this way, so an odd spare pixel goes to the right or bottom band.
    left = round((width - new_width) / 2 - 0.1)
    top = round((height - new_height) / 2 - 0.1)

    padded = np.full((height, width, 3), PADDING_GREY, dtype=np.uint8)
    resized = cv2.resize(frame, (new_width, new_height))
    padded[top : top + new_height, left : left + new_width] = resized

    # BGR to RGB, then the shape (1, 3, height, width) with numbers from 0 to 1.
    image = padded[:, :, ::-1].transpose(2, 0, 1)[np.newaxis]
    return np.ascontiguousarray(image, dtype=np.float32) / 255, scale, left, top


def make_grid(width: int, height: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return the column, row and size of every grid cell, in the model's row order."""
    columns, rows, sizes = [], [], []
    for cell_size in GRID_CELL_SIZES:
        cells_across = width // cell_size
        cells_down = height // cell_size
        column, row = np.meshgrid(np.arange(cells_across), np.arange(cells_down))
        columns.append(column.ravel())
        rows.append(row.ravel())
        sizes.append(np.full(cells_across * cells_down, cell_size))
    return np.concatenate(columns), np.concatenate(rows), np.concatenate(sizes)


def remove_duplicates(detections: list[Detection]) -> list[Detection]:
    """When boxes with the same label overlap a lot, keep only the best one."""
    kept: list[Detection] = []
    for detection in sorted(detections, key=lambda d: d.score, reverse=True):
        is_duplicate = any(
            other.label == detection.label
            and overlap(other.box, detection.box) > DUPLICATE_OVERLAP
            for other in kept
        )
        if not is_duplicate:
            kept.append(detection)
    return kept


def overlap(box_a: Box, box_b: Box) -> float:
    """Shared area divided by total area. 0 means apart, 1 means the same box."""
    shared_box = (
        max(box_a[0], box_b[0]),
        max(box_a[1], box_b[1]),
        min(box_a[2], box_b[2]),
        min(box_a[3], box_b[3]),
    )
    shared = box_area(shared_box)
    total = box_area(box_a) + box_area(box_b) - shared
    if total <= 0:
        return 0.0
    return shared / total


def box_area(box: Box) -> int:
    left, top, right, bottom = box
    return max(0, right - left) * max(0, bottom - top)


def limit(value: float, largest: int) -> int:
    """Keep a box edge inside the frame."""
    return int(min(max(value, 0), largest))
