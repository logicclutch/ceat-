"""Turn one D-Fire folder (YOLO labels) into the COCO file that YOLOX reads.

D-Fire keeps one text file per image. Each line is one box:
    label x_centre y_centre width height
with the four numbers from 0 to 1. D-Fire calls smoke 0 and fire 1. Our model
uses the order fire, smoke (the same order as config/fire_check.toml), so the
two are swapped here.

Images whose names start with "PublicDataset" are left out. D-Fire took them
from other owners who keep their own terms, and CEAT is a business.

Run it from the Ceat folder, once for each folder:
    python3 training/yolo_to_coco.py data/dfire/train
    python3 training/yolo_to_coco.py data/dfire/test
Each folder must hold images/ and labels/. The result goes in
data/dfire/annotations/train.json (or test.json).
"""

import argparse
import json
from pathlib import Path

from PIL import Image

LABELS = ["fire", "smoke"]
DFIRE_TO_OURS = {0: 1, 1: 0}  # D-Fire smoke (0) is our 1, D-Fire fire (1) is our 0
SKIPPED_PREFIX = "PublicDataset"
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".bmp"}


def read_boxes(label_file: Path, width: int, height: int) -> list[tuple[int, list[float]]]:
    """Read one label file. Return (our label number, [left, top, w, h] in pixels) per box."""
    if not label_file.exists():
        return []  # no file means no fire and no smoke in the picture

    boxes = []
    for line_number, line in enumerate(label_file.read_text().splitlines(), start=1):
        parts = line.split()
        if not parts:
            continue
        if len(parts) != 5:
            raise ValueError(f"{label_file}, line {line_number}: "
                             f"expected 5 numbers, found {len(parts)}")

        dfire_label = int(parts[0])
        if dfire_label not in DFIRE_TO_OURS:
            raise ValueError(f"{label_file}, line {line_number}: unknown label {dfire_label}")

        x, y, w, h = (float(part) for part in parts[1:])
        left = max((x - w / 2) * width, 0)
        top = max((y - h / 2) * height, 0)
        right = min((x + w / 2) * width, width)
        bottom = min((y + h / 2) * height, height)
        if right - left < 1 or bottom - top < 1:
            continue  # a box thinner than one pixel teaches the model nothing

        boxes.append((DFIRE_TO_OURS[dfire_label], [left, top, right - left, bottom - top]))
    return boxes


def convert(folder: Path) -> dict:
    """Build the COCO data for every image in folder/images."""
    all_files = (folder / "images").iterdir()
    image_files = sorted(path for path in all_files if path.suffix.lower() in IMAGE_TYPES)
    if not image_files:
        raise FileNotFoundError(f"No images found in {folder / 'images'}")

    images = []
    annotations = []
    skipped = 0
    for image_file in image_files:
        if image_file.name.startswith(SKIPPED_PREFIX):
            skipped += 1
            continue

        with Image.open(image_file) as picture:
            width, height = picture.size

        image_id = len(images) + 1
        images.append({
            "id": image_id,
            "file_name": image_file.name,
            "width": width,
            "height": height,
        })

        label_file = folder / "labels" / f"{image_file.stem}.txt"
        for label, box in read_boxes(label_file, width, height):
            annotations.append({
                "id": len(annotations) + 1,
                "image_id": image_id,
                "category_id": label,
                "bbox": [round(value, 2) for value in box],
                "area": round(box[2] * box[3], 2),
                "iscrowd": 0,
            })

    print(f"{folder}: {len(images)} images, {len(annotations)} boxes, "
          f"{skipped} '{SKIPPED_PREFIX}' images left out")
    categories = [{"id": number, "name": name} for number, name in enumerate(LABELS)]
    return {"images": images, "annotations": annotations, "categories": categories}


def main() -> None:
    parser = argparse.ArgumentParser(description="Turn a D-Fire folder into a COCO file for YOLOX.")
    parser.add_argument("folder", type=Path,
                        help="a D-Fire folder with images/ and labels/, e.g. data/dfire/train")
    folder = parser.parse_args().folder

    coco = convert(folder)
    output = folder.parent / "annotations" / f"{folder.name}.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(coco))
    print(f"Saved {output}")


if __name__ == "__main__":
    main()
