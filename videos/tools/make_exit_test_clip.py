"""Make a labelled TEST clip for the Blocked exits page, from two real photos.

Door: "Exit (33765832091).jpg" by Giles Turnbull, CC BY 2.0, Wikimedia Commons.
Boxes: cardboard from "20200417-FNS-LSC-0410 (49785830128).jpg", public domain (USDA).

0 to 10 s the exit is clear. 10 to 14 s a stack of boxes slides in front of
it. 14 to 30 s it stays. Light sensor noise and flicker, like a real camera.
"""

import subprocess
import sys

import cv2
import numpy as np

PHOTOS, OUTPUT = sys.argv[1], sys.argv[2]
FPS, SECONDS, HEIGHT = 15, 30, 720
rng = np.random.default_rng(7)

door_photo = cv2.imread(f"{PHOTOS}/door1280.jpg")
scene = door_photo[door_photo.shape[0] - HEIGHT:].copy()  # keep the bottom, where the doors are
width = scene.shape[1]

# The red doors: the biggest red patch.
hsv = cv2.cvtColor(scene, cv2.COLOR_BGR2HSV)
red = (((hsv[..., 0] < 8) | (hsv[..., 0] > 170)) & (hsv[..., 1] > 120) & (hsv[..., 2] > 50))
outlines, _ = cv2.findContours(red.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
door_x, door_y, door_w, door_h = cv2.boundingRect(max(outlines, key=cv2.contourArea))

# Real cardboard, from the plain band above the label.
box_photo = cv2.imread(f"{PHOTOS}/thumb5.jpg")
cardboard = box_photo[60:140, 20:620]


def one_box(w, h):
    face = cv2.resize(cardboard, (w, h)).astype(np.float32)
    shade = np.linspace(1.05, 0.8, h)[:, None, None]  # lighter at the top
    face = np.clip(face * shade, 0, 255).astype(np.uint8)
    cv2.rectangle(face, (0, 0), (w - 1, h - 1), (40, 60, 80), 3)
    cv2.rectangle(face, (w // 2 - 8, 0), (w // 2 + 8, h - 1), (150, 175, 195), -1)  # tape
    return face


# Three boxes: two at the bottom and one on top.
box_w, box_h = int(door_w * 0.5), int(door_h * 0.3)
pile_w, pile_h = box_w * 2 + 6, box_h * 2
pile = np.zeros((pile_h, pile_w, 3), np.uint8)
mask = np.zeros((pile_h, pile_w), np.float32)
for x, y in ((0, box_h), (box_w + 6, box_h), (box_w // 2 + 3, 0)):
    pile[y:y + box_h, x:x + box_w] = one_box(box_w, box_h)
    mask[y:y + box_h, x:x + box_w] = 1

final_left = door_x + door_w // 2 - pile_w // 2
pile_top = HEIGHT - pile_h - 12


def frame_at(t):
    picture = scene.astype(np.float32)
    if t >= 10:
        moving = min((t - 10) / 4, 1)
        moving = 1 - (1 - moving) ** 2  # slows down at the end
        left = int(width + (final_left - width) * moving)
        shadow = np.zeros(scene.shape[:2], np.float32)
        cv2.ellipse(shadow, (left + pile_w // 2, HEIGHT - 10), (pile_w // 2 + 20, 18), 0, 0, 360, 0.5, -1)
        picture *= 1 - cv2.GaussianBlur(shadow, (0, 0), 8)[..., None]
        right = min(left + pile_w, width)
        if right > left:
            part = slice(0, right - left)
            area = picture[pile_top:pile_top + pile_h, left:right]
            m = mask[:, part][..., None]
            area[:] = area * (1 - m) + pile[:, part] * m
    picture *= 1 + 0.012 * np.sin(t * 2.1)  # light flicker
    picture += rng.normal(0, 2.5, picture.shape)  # sensor noise
    out = np.clip(picture, 0, 255).astype(np.uint8)
    cv2.putText(out, "TEST CLIP (edited)", (16, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    return out


raw = OUTPUT + ".raw.avi"
writer = cv2.VideoWriter(raw, cv2.VideoWriter_fourcc(*"MJPG"), FPS, (width, HEIGHT))
for n in range(FPS * SECONDS):
    writer.write(frame_at(n / FPS))
writer.release()
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", raw, "-c:v", "libx264",
                "-pix_fmt", "yuv420p", "-crf", "20", OUTPUT], check=True)
subprocess.run(["rm", raw], check=True)

# The exit zone: the doors and the floor in front of them, as parts of the picture (0 to 1).
left, right = door_x / width, (door_x + door_w) / width
top, bottom = door_y / HEIGHT, 1.0
print("door", door_x, door_y, door_w, door_h)
print("zone", [[round(left, 3), round(top, 3)], [round(right, 3), round(top, 3)],
               [round(right, 3), bottom], [round(left, 3), bottom]])
