"""Measure the exported fire and smoke model on pictures it never trained on.

The pictures go through safety/detector.py, the same code the plant program
uses, so the numbers are what Check 1 will really get.

Run from the Ceat folder:
    training/.venv/bin/python training/evaluate.py models/fire_smoke.onnx

For fire and smoke it prints:
  AP50  how well the model finds the boxes, from 0 to 1. Higher is better.
  AP    the same, but also strict about how tightly the box fits.
"""

import argparse
import contextlib
import io
import sys
from pathlib import Path

import cv2
from pycocotools.coco import COCO
from pycocotools.cocoeval import COCOeval

CEAT_FOLDER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CEAT_FOLDER))  # lets this script import the plant code in safety/
from safety.detector import Detector  # noqa: E402

LABELS = ["fire", "smoke"]
LOWEST_SCORE = 0.01  # AP needs the weak guesses too, not only the ones above min_score


def find_boxes(detector: Detector, coco: COCO, image_folder: Path) -> list[dict]:
    """Run the model on every picture. Return its boxes in COCO form."""
    results = []
    for image in coco.dataset["images"]:
        image_file = image_folder / image["file_name"]
        frame = cv2.imread(str(image_file))
        if frame is None:
            raise FileNotFoundError(f"Cannot read {image_file}")

        for found in detector.detect(frame):
            left, top, right, bottom = found.box
            results.append({
                "image_id": image["id"],
                "category_id": LABELS.index(found.label),
                "bbox": [left, top, right - left, bottom - top],
                "score": found.score,
            })
    return results


def score_label(coco: COCO, found: COCO, label_number: int) -> tuple[float, float]:
    """Return (AP50, AP) for one label."""
    evaluation = COCOeval(coco, found, "bbox")
    evaluation.params.catIds = [label_number]
    # pycocotools prints a long table we do not need, so its output is thrown away.
    with contextlib.redirect_stdout(io.StringIO()):
        evaluation.evaluate()
        evaluation.accumulate()
        evaluation.summarize()
    return evaluation.stats[1], evaluation.stats[0]


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure the fire and smoke model.")
    parser.add_argument("model", type=Path,
                        help="the exported ONNX model, e.g. models/fire_smoke.onnx")
    parser.add_argument("--folder", type=Path, default=Path("data/dfire/test"),
                        help="a D-Fire folder the model did not train on "
                             "(default: data/dfire/test)")
    args = parser.parse_args()

    coco_file = args.folder.parent / "annotations" / f"{args.folder.name}.json"
    with contextlib.redirect_stdout(io.StringIO()):
        coco = COCO(str(coco_file))

    detector = Detector(str(args.model), LABELS, LOWEST_SCORE)
    print(f"Checking {len(coco.dataset['images'])} pictures in {args.folder} ...")
    results = find_boxes(detector, coco, args.folder / "images")
    if not results:
        print("The model found nothing at all. "
              "It is not trained, or the labels are in the wrong order.")
        return

    with contextlib.redirect_stdout(io.StringIO()):
        found = coco.loadRes(results)
    for label_number, label in enumerate(LABELS):
        ap50, ap = score_label(coco, found, label_number)
        print(f"{label:6}  AP50 {ap50:.2f}   AP {ap:.2f}")


if __name__ == "__main__":
    main()
