# CEAT Plant AI Safety Checks

The full plan is in `plan.md`. All 5 checks are built: **Check 1, smoke and fire**, **Check 2,
PPE and restricted areas**, **Check 3, forklift near-misses**, **Check 4, blocked exits**, and
**Check 5, trends and audit reports**, on a **web page** for the safety team. Cameras are
added on the web page, as a live RTSP stream or a video file.

## What Check 1 does

1. Reads each camera at about 2 frames a second.
2. The model finds fire and smoke in each frame. Steam comes later (see "The models").
3. The rules decide if it is real: seen in 4 of the last 5 checks, smoke not shrinking, steam ignored.
4. On an alert, it saves it in the event store `events/events.db`, with a photo with boxes.

## What Check 2 does

1. Reads each camera at about 3 frames a second and finds the people.
2. Gives each person an ID that stays the same between checks.
3. **Restricted area:** if a person's feet are inside a zone in 2 of the last 3 checks, it alerts.
4. **PPE:** cuts out each person and runs a second model on the crop. An item only counts where
   it is worn: a helmet near the head, shoes near the feet. A helmet carried in the hand does not count.
5. If PPE is missing in 8 of the last 10 checks (about 3 seconds), it alerts.
6. Each person gets one alert per problem, such as "no helmet" or "in restricted area: Mixer 1 rollers".

Alerts go to the same `events/` folder as Check 1.

## What Check 3 does

1. Reads each camera at about 8 frames a second and finds people and forklifts. It uses the
   same model as Check 2.
2. Each camera needs a **floor map**, marked on the web page. It turns the picture into a map
   of the floor seen from above, so gaps can be measured in metres. A camera with no floor map
   is skipped, with a warning in the log.
3. Gives each person and forklift an ID, and works out each one's speed over the last second.
4. A person standing inside a forklift's box, well above its bottom edge, is the driver. The
   driver is never counted.
5. **Forklift shape:** each forklift is a box on the floor, 3.5 m long and 1.2 m wide (set
   in the settings file). The near side of its picture box is where the box starts. The box
   is turned the way the forklift drives. A forklift that is not moving faces away from the
   camera.
6. **Near-miss:** the forklift is moving (0.5 m a second or faster) and the gap from the
   person's feet to the nearest part of the forklift shape is under 2 m. That is now, or
   within the next 1.5 seconds if both keep going the same way.
7. If it is seen in 2 of the last 3 checks, it alerts. The photo shows both boxes, and the
   alert says the gap, such as "near-miss: 1.2 m". Each person gets one alert per forklift.

Alerts go to the same `events/` folder as Checks 1 and 2.

## What Check 4 does

1. Each camera has **exit zones** (fire exits, hydrants, escape routes) and a **clear photo**,
   taken when every exit was clear. Both are made on the web page.
2. Every 10 seconds it takes a picture and finds the people with the same model as Check 2.
   People are hidden, so someone walking past is never a blocked exit.
3. It compares the picture with the clear photo using SSIM, a score for how alike two
   pictures are. SSIM copes with light changes much better than comparing pixel by pixel.
4. If 30% or more of a zone has changed, the zone counts as blocked in that check. If people
   hide more than half of a zone, that check is skipped for it.
5. If it is blocked in 54 of the last 60 checks (about 9 of 10 minutes), it alerts once, such
   as "blocked: Exit 1". The photo shows the zone in red. It alerts again only after the zone
   has been clear for about 9 minutes.
6. If 60% of the whole view changed, the lights are off or the camera moved. It warns in the
   log and skips the camera until the view matches the clear photo again.
7. A new clear photo or changed zones start the counting again, within 10 seconds.

Alerts go to the same `events/` folder as Checks 1 to 3.

## What Check 5 does

Check 5 is not a camera check. It turns the alerts of Checks 1 to 4 into numbers for the
safety team and for audits.

1. **One event per incident.** Every alert is kept in `events/events.db`, a small SQLite
   database. Alerts of the same kind (fire or smoke, PPE, restricted area, near-miss, blocked exit)
   on the same camera, each within 2 minutes of the one before, are one event. So when the tracker loses a person and finds them again with a new
   ID, the second alert joins the first event instead of counting twice.
2. **Review.** Open an alert's photo and press **Confirm** or **False alarm**. The page saves
   who did it and when. False alarms never count.
3. **Shifts.** Each event gets the shift it happened in, from the timetable in
   `config/web.toml`. A night shift past midnight counts for the day it started.
4. **Numbers:** events per day with the 7-day average, this week against last week, and
   biggest-first lists (Pareto) by area and by type. By shift, it shows events per shift
   and per working hour, so a long shift is compared fairly with a short one.
5. **Heatmap:** pick a camera to see where its events happened, drawn on its picture. Red is
   many, blue is a few.
6. **Audit reports:** one click for Excel or PDF. Reports use only events the safety team
   confirmed. They show who made them, when, and how many events were not reviewed yet.

## The web page

The side bar has one page for each part:

- **Dashboard:** today's counts for every check compared with yesterday, alerts per hour,
  the latest alert, and the recent alerts with photos. Buttons pick one plant area.
- **Fire & smoke**, **PPE & restricted areas**, **Forklift near-misses**, **Blocked exits:** one
  page per check, with only that check's counts, chart and alerts, and its cameras with what
  each one still needs. At the top, a camera's recorded video plays again, like the Airport
  project. On the fire page the video has the model's fire and smoke boxes, and the right side
  has one card each for fire and smoke: how many of the last checks saw it, the alert state,
  and a chart over the video's time. Click a chart to jump to that moment. Pages whose model
  is not added yet play the video without boxes. Live RTSP cameras have no replay.
- **Reports:** like the Airport Reports page. Pick a camera, a check, 7, 28 or 91 days,
  and whether to leave out false alarms. Pick a chart type (Best fit, Line, Columns, Bars,
  Doughnut, Pie, Heat grid, Table), then "Show report". It shows the counts, charts by day,
  check, hour, camera and shift, and the newest alerts. Every chart has Customise.
  Download CSV, Audit PDF and Audit Excel. Only real saved alerts are used. With no alerts,
  the page says so and draws nothing.
- **Cameras:** like the Airport Cameras page. Area buttons at the top. One row per camera
  with its picture, name, type, the 4 check boxes, an area picker, "Open" links to each
  check's page, and Rename and Remove. The "Add a camera" form is on the right: pick "RTSP
  camera" and type its address, or "Video file" and paste the file's path. Press Test to see
  a picture, tick the checks and save. Running checks start or stop that camera within
  5 seconds. No restart needed. An RTSP password never leaves this computer: the page shows
  it as ****. Renaming a camera moves its zones, maps, photo and past alerts to the new name.
- **Restricted areas:** pick a camera, click around a machine on its picture, name the zone, save.
  Check 2 starts using new zones within a second. No restart needed.
- **Floor maps:** pick a camera, click at least 4 spots on the floor you can measure, like
  tile corners, and type where each one is in metres. With 6 or more spots, the page checks
  that they agree and warns about a typo. Check 3 starts using a new map within a second.
- **Exit zones:** pick a camera, clear every exit, then press "Take clear photo". Click around
  each exit, hydrant or route, name it, save. Check 4 uses them at its next look.
- **Trends & audits:** Check 5. Pick 7, 28 or 91 days, an area, and "Confirmed only". Shows
  the charts, shift table, Pareto lists and heatmap, and the Excel and PDF report buttons.

A photo pop-up opens from any alert, on every page. It has the Confirm and False alarm buttons.

Every page updates every 10 seconds.

## Files

| File | Job |
|---|---|
| `safety/fire_check.py` | Check 1. Starts everything. One thread per camera |
| `safety/fire_rules.py` | Check 1. Decides when to raise an alert |
| `safety/ppe_check.py` | Check 2. Starts everything, and runs the steps for each frame |
| `safety/tracker.py` | Checks 2 and 3. Keeps each person's or forklift's ID the same between checks |
| `safety/ppe_rules.py` | Checks 2 and 3. Where PPE must be worn, and when to raise an alert |
| `safety/zones.py` | Check 2. Finds the zone a point is in |
| `safety/forklift_check.py` | Check 3. Starts everything, and runs the steps for each frame |
| `safety/near_miss.py` | Check 3. Speeds, gaps, and which person and forklift are too close |
| `safety/floor_map.py` | Check 3. Makes a floor map from marked spots, and turns picture points into metres |
| `safety/exit_check.py` | Check 4. Starts everything, and runs the steps for each picture |
| `safety/blocked_rules.py` | Check 4. SSIM, how much of a zone changed, and when to raise an alert |
| `safety/clear_photos.py` | Check 4. Saves and reads each camera's clear photo |
| `safety/event_store.py` | Check 5. The SQLite event store: one event per incident, reviews, spots |
| `safety/shifts.py` | Check 5. The shift timetable, and which shift an event happened in |
| `safety/trends.py` | Check 5. Counts by day, week, area, type and shift, averages and Pareto lists |
| `safety/heatmap.py` | Check 5. Draws where events happened on a camera's picture |
| `safety/report_tables.py` | Check 5. What goes in an audit report, as lines and tables |
| `safety/report_excel.py` | Check 5. Makes the Excel report |
| `safety/report_pdf.py` | Check 5. Makes the PDF report |
| `safety/web_trends.py` | Check 5. The web page's trends, review, heatmap and report addresses |
| `safety/report.py` | The Reports page: counts real alerts by day, check, hour, camera and shift, and makes the CSV |
| `safety/web_report.py` | The web page's report addresses: the report and its CSV |
| `safety/camera_list.py` | The one list of cameras: checks each camera, saves and reads `config/cameras.json` |
| `safety/camera_sources.py` | Cleans a typed RTSP address or file path, and hides RTSP passwords |
| `safety/camera_keeper.py` | Starts and stops each check's camera threads when the list changes |
| `safety/web_cameras.py` | The web page's camera addresses: add, change, remove and test |
| `safety/camera_files.py` | Reads and saves the zones and floor maps files, and spots when they change |
| `safety/replay.py` | Makes a replay of a recorded video: an MP4 copy and the fire model's boxes |
| `safety/replay_keeper.py` | Makes the missing replays in the background, and deletes old ones |
| `safety/web_replays.py` | The web page's replay addresses: state, video and boxes |
| `safety/camera.py` | Reads frames from a video file or a live camera |
| `safety/detector.py` | Runs an AI model and turns its output into boxes |
| `safety/events.py` | Saves each alert in the event store, with a photo for each new event |
| `safety/web.py` | The web page's server |
| `safety/web_settings.py` | Reads `config/web.toml` and the settings of every check it names |
| `safety/event_counts.py` | Counts alerts for the dashboard and the check pages |
| `safety/auth.py` | Sign-in: the account, scrambled password, 12-hour sign-ins |
| `safety/static/` | The web page itself (HTML, CSS, JavaScript and fonts) |
| `config/fire_check.toml` | Check 1 settings |
| `config/ppe_check.toml` | Check 2 settings: models, rules, PPE per area |
| `config/forklift_check.toml` | Check 3 settings: model, near-miss rules |
| `config/exit_check.toml` | Check 4 settings: model, blocked-exit rules |
| `config/web.toml` | Web page settings: the sign-in file, each check's settings file, the shifts |
| `config/cameras.json` | Every camera, with the checks that watch it. Edited on the Cameras page. Only your user can read it, because RTSP addresses can hold a password |
| `config/zones.json` | The zones. Written by the web page, so it appears after the first save |
| `config/floor_maps.json` | The floor maps. Written by the web page, so it appears after the first save |
| `config/exit_zones.json` | The exit zones. Written by the web page, so it appears after the first save |
| `config/clear_photos/` | One clear photo per camera. Taken on the web page |
| `config/users.json` | The sign-in account. Made on the first visit to the web page |
| `events/events.db` | Every alert and event, with reviews. Made by the first alert |
| `events/replays/` | One replay folder per recorded camera. Made again when the video changes |

## Setup

```
pip3 install -r requirements.txt        # to run
pip3 install -r requirements-dev.txt    # to run the tests too
```

## The models

The fire and smoke model is in place. The other two need plant videos first (build step 4 in the plan).
The code runs YOLOX or YOLOv5 models. The settings file says which one (`kind`) and gives the labels
in the model's own order. A YOLOv5 file has its label names inside, and the check stops at the
start if the settings list them in a different order.

| Model file | Labels | Notes |
|---|---|---|
| `models/fire_smoke.onnx` | `smoke`, `fire` | Check 1. In place, see below. No steam label yet |
| `models/people_forklifts.onnx` | `person`, `forklift` | Checks 2, 3 and 4 |
| `models/ppe.onnx` | `helmet`, `vest`, `gloves`, `shoes` | Check 2. Trained on crops of single people. A small input like 256 x 256 is enough |

- Export each one with YOLOX's own `tools/export_onnx.py`, using the default options.
- Do **not** add `--decode_in_inference`. Our code does that step itself, and doing it twice gives wrong boxes.

### The fire and smoke model in use now

- A ready-trained YOLOv5 small model, `yolov5s.pt`, from [pedbrgs/Fire-Detection](https://github.com/pedbrgs/Fire-Detection).
  Its authors also made D-Fire. Labels: `smoke`, `fire`. Licence: the repository says MIT, but no licence is given for the weights themselves. Ask the authors before using it in production.
- Turned into `models/fire_smoke.onnx` (640 x 640) with YOLOv5 v7.0's own `export.py`, on the CPU.
- Checked: the ONNX file and the original PyTorch model give the same scores on a real frame.
- On the fire video in this folder (13.7 seconds): fire and smoke found at every check, about 60 ms per frame on this Mac.
- It has no steam label, so steam may be called smoke. The training steps below can still make a YOLOX model with plant pictures later. Set `kind = "yolox"` and its labels when you switch.

### Training the fire and smoke model

It starts from the official YOLOX-Tiny weights, which already know common shapes, and learns
fire and smoke from [D-Fire](https://github.com/gaiasd/DFireDataset): 21,527 public pictures
labelled with fire and smoke, free to use (CC0). Pictures whose names start with `PublicDataset`
came from other owners with their own terms, so `yolo_to_coco.py` leaves them out.

D-Fire has no steam. Until plant pictures add steam, the model may call steam "smoke", so expect
some false alarms near curing presses.

It all runs on the CPU. On the dev laptop one step of 16 pictures takes about 3 seconds, so one
round over D-Fire takes about 50 minutes and the full 30 rounds about a day. You can stop with
Ctrl+C and carry on later.

| File | Job |
|---|---|
| `training/yolo_to_coco.py` | Turns D-Fire's labels into the format YOLOX reads |
| `training/dfire_exp.py` | YOLOX settings: model size, labels, rounds |
| `training/train_cpu.py` | Trains on the CPU and saves after every round |
| `training/evaluate.py` | Scores the exported model through `safety/detector.py` |

1. Set up once, from the Ceat folder:
   ```
   git clone https://github.com/Megvii-BaseDetection/YOLOX.git training/YOLOX
   git -C training/YOLOX checkout 6ddff4824372906469a7fae2dc3206c7aa4bbaee
   mkdir -p training/weights
   curl -L -o training/weights/yolox_tiny.pth https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.pth
   python3 -m venv --system-site-packages training/.venv
   training/.venv/bin/pip install torch torchvision loguru tqdm psutil tabulate thop pycocotools
   training/.venv/bin/pip install --no-build-isolation --no-deps -e training/YOLOX
   ```
2. Download D-Fire from the links in its README and unzip it into `data/dfire`, so you have
   `data/dfire/train/images`, `data/dfire/train/labels`, `data/dfire/test/images` and `data/dfire/test/labels`.
3. Turn the labels into the format YOLOX reads:
   ```
   python3 training/yolo_to_coco.py data/dfire/train
   python3 training/yolo_to_coco.py data/dfire/test
   ```
4. Time a short run first, then train:
   ```
   training/.venv/bin/python training/train_cpu.py --test-run
   training/.venv/bin/python training/train_cpu.py
   training/.venv/bin/python training/train_cpu.py --resume    # after a stop
   ```
5. Export the model and check its score:
   ```
   training/.venv/bin/python training/YOLOX/tools/export_onnx.py -f training/dfire_exp.py \
       -c training/output/latest.pth --output-name models/fire_smoke.onnx --no-onnxsim
   training/.venv/bin/python training/evaluate.py models/fire_smoke.onnx
   ```
   AP50 is a score from 0 to 1. It is high when the model finds most of the fire (or smoke),
   with boxes that cover at least half of the real thing, and makes few wrong boxes.

## Run

From the Ceat folder. If you use the training venv, turn it on first:

```
source training/.venv/bin/activate
```

Then:

```
python3 -m safety.fire_check config/fire_check.toml            # Check 1
python3 -m safety.ppe_check config/ppe_check.toml              # Check 2
python3 -m safety.forklift_check config/forklift_check.toml    # Check 3
python3 -m safety.exit_check config/exit_check.toml            # Check 4
python3 -m safety.web config/web.toml                          # the web page
```

Then open http://127.0.0.1:8000 in a browser. Stop any of them with Ctrl+C.

The page needs a sign-in:

- The first person to open it makes the account (name, email, password). Do this
  straight away, so nobody else gets there first. There is one account for now.
- The account is saved in `config/users.json`. The password is stored scrambled, never as typed.
- A sign-in lasts 12 hours. Restarting the web page signs everyone out.
- After 5 wrong passwords, nobody can try again for 60 seconds.
- To start over, stop the web page and delete `config/users.json`.

By default only the computer it runs on can open the page. To let other computers on
the plant network open it, add `--host 0.0.0.0`, but only on a network that only plant
staff can reach. The page uses plain http, so passwords cross the network unscrambled.

Live cameras use TCP for the stream, which drops fewer pictures than UDP. A camera that
does not answer is given 5 seconds, then tried again every 5 seconds.

## Tests

```
python3 -m pytest
```

The tests use fake models with fixed output, so they run without trained models.

The fonts in `safety/static/fonts/` are IBM Plex Sans and Space Grotesk, both under the
SIL Open Font License (the `LICENSE-` files next to them). They are saved with the page,
so it works with no internet.
