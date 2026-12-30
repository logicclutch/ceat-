"""Make a replay of a recorded camera video, for the check pages to play.

A replay is a folder with:
  video.mp4  the video, in a format every browser can play
  fire.json  (only for cameras with Check 1) what the fire model saw:
             the boxes 5 times a second, when the check would alert,
             and the rules and lowest score it used
  ppe.json   (only for cameras with Check 2) what the PPE model saw:
             the boxes 5 times a second and the lowest score it used

The page plays the video and draws the boxes on top, so people can see
what the model sees. A live camera has no replay.
"""

import json
import os
import subprocess
from pathlib import Path

import cv2

from safety.camera_list import file_name
from safety.detector import Detection, Detector
from safety.fire_rules import rules_from_settings

LOOKS_PER_SECOND = 5  # boxes change 5 times a second, smooth enough to watch
DEFAULT_FRAME_RATE = 25
MAX_FRAME_RATE = 30


def replay_folder(root: Path, camera: dict) -> Path:
    """Where this camera's replay goes. A changed video file gets a new folder."""
    file = os.stat(camera["source"])
    return root / file_name(camera["name"]) / f"{file.st_size}-{file.st_mtime_ns}"


def make_replay(camera: dict, folder: Path, detectors: dict[str, Detector], rules: dict,
                on_progress=None) -> None:
    """Make the replay's files. Files made before are not made again.

    `detectors` has a detector for each check whose model is loaded, e.g.
    {"fire": ..., "ppe": ...}. `rules` are the fire check's rules.
    """
    folder.mkdir(parents=True, exist_ok=True)
    video = folder / "video.mp4"
    if not video.exists():
        make_video(camera["source"], video)

    for check, detector in detectors.items():
        boxes_file = folder / f"{check}.json"
        if check not in camera["checks"] or boxes_file.exists():
            continue
        found = find_boxes(str(video), detector, on_progress)
        if check == "fire":
            found["alerts"] = find_alerts(found["looks"], rules)
            found["rules"] = rules
        found["min_score"] = detector.min_score
        unfinished = folder / f"unfinished-{os.getpid()}.json"  # own name per program
        unfinished.write_text(json.dumps(found))
        unfinished.rename(boxes_file)


def make_video(source: str, target: Path) -> None:
    """Copy the video to an MP4 file with a steady frame rate and an even size."""
    capture = cv2.VideoCapture(source)
    frame_rate = min(capture.get(cv2.CAP_PROP_FPS) or DEFAULT_FRAME_RATE, MAX_FRAME_RATE)
    capture.release()

    # Each program writes its own file, so two programs making the same replay
    # at once cannot mix their writes into one broken video.
    unfinished = target.with_name(f"unfinished-{os.getpid()}.mp4")
    command = [
        "ffmpeg", "-v", "error", "-y", "-i", source,
        "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-r", f"{frame_rate:g}", "-an", "-c:v", "libx264", "-preset", "veryfast",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(unfinished),
    ]
    result = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if result.returncode != 0:
        unfinished.unlink(missing_ok=True)
        lines = result.stderr.strip().splitlines() or ["no reason given"]
        raise RuntimeError(f"Could not copy the video: {lines[-1]}")
    unfinished.rename(target)


def find_boxes(source: str, detector: Detector, on_progress=None) -> dict:
    """Run the model LOOKS_PER_SECOND times a second of video. Returns the boxes it found."""
    capture = cv2.VideoCapture(source)
    frame_rate = capture.get(cv2.CAP_PROP_FPS) or DEFAULT_FRAME_RATE
    total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    looks = []
    width = height = 0
    frame_number = 0
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        height, width = frame.shape[:2]
        time = frame_number / frame_rate
        if len(looks) <= time * LOOKS_PER_SECOND + 1e-6:  # time for the next look
            looks.append({"time": round(time, 2), "boxes": boxes_for_page(detector.detect(frame))})
            if on_progress:
                on_progress(frame_number + 1, total)
        frame_number += 1
    capture.release()
    if frame_number == 0:  # saving empty boxes would hide the problem for good
        raise RuntimeError("Could not read any frames from the video.")

    if on_progress:
        on_progress(frame_number, frame_number)
    seconds = round(frame_number / frame_rate, 2)
    return {"width": width, "height": height, "seconds": seconds, "looks": looks}


def boxes_for_page(detections: list[Detection]) -> list[dict]:
    return [
        {"label": found.label, "score": round(found.score, 2), "box": list(found.box)}
        for found in detections
    ]


def find_alerts(looks: list[dict], rules: dict) -> list[dict]:
    """When the fire check would alert on this video, using its own rules.

    The check looks `checks_per_second` times a second. We use the first
    look at or after each of those times.
    """
    fire_rules = rules_from_settings(rules)
    gap = 1 / rules["checks_per_second"]
    next_check = 0.0
    alerts = []
    for look in looks:
        if look["time"] + 1e-6 < next_check:
            continue
        next_check += gap
        detections = [
            Detection(box["label"], box["score"], tuple(box["box"])) for box in look["boxes"]
        ]
        for label in fire_rules.check(detections):
            alerts.append({"label": label, "time": look["time"]})
    return alerts
