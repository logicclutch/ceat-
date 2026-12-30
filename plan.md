# Plan: AI Camera Safety System for the CEAT Plant (CPU only)

## Goal

- Use plant cameras and AI to spot safety risks early.
- Send a quick alert to the right person.
- Save every event, so we can see trends later.

The project folder is empty, so we build from scratch.

## Hardware: CPU only, no GPU

- There is no graphics card (GPU). Everything runs on the CPU.
- NVIDIA tools (DeepStream, TensorRT, TAO, NvDCF, SV3DT, MV3DT) need an NVIDIA GPU, so they are out.
- Running the AI on a CPU is fine. Training on a CPU is slow (about a day for the fire model), so we measure it first and rent a cloud GPU only if it is too slow.

**What changed from the GPU plan**

| GPU plan | CPU plan |
|---|---|
| NVIDIA DeepStream | Our own Python service with OpenCV and OpenVINO (or ONNX Runtime) |
| TensorRT | OpenVINO with INT8 (smaller numbers, faster on CPU) |
| NvDCF tracker | ByteTrack (light tracker, runs well on CPU) |
| nvdsanalytics zones | Our own zone check with OpenCV (simple math) |
| SV3DT foot finding | Our own foot estimate from camera calibration and average height |
| MV3DT multi-camera | Match the same person across cameras by floor position |
| NVIDIA TAO models | Small open models built for CPUs: YOLOX-Tiny or PicoDet, RTMPose |
| Train on own GPU | Train on the laptop CPU first. Rent a cloud GPU only if that is too slow |

## How we make a CPU fast enough

| Method | In simple words |
|---|---|
| Small models | Use "tiny" or "nano" model sizes and smaller input images |
| INT8 with OpenVINO | Store model numbers in a smaller form. Often 2 to 3 times faster, with a tiny accuracy loss |
| Low frame rate per check | Check only as many frames as each risk needs (see table below) |
| Camera substreams | Most IP cameras send a second, low-resolution stream. Cheaper to read |
| Motion check first | Skip the AI when nothing moves in the view |
| Heavy models only when needed | Run PPE and pose models only on people, not the full frame |
| Camera built-in alarms | Many cameras have their own zone alarms or heat alarms. Use them to save CPU |
| Intel built-in graphics | If the CPU is Intel with built-in graphics, OpenVINO can use it for extra speed and video reading |

**Frames checked per second, per check**

| Check | Frames per second | Why this is enough |
|---|---|---|
| Smoke and fire | 2 | Smoke builds up over seconds |
| PPE and restricted areas | 2 to 5 | People move slowly, and we wait a few seconds before alerting anyway |
| Forklift near-miss | 8 to 10 | At 10 km/h, a forklift moves about 30 cm between frames at 10 per second |
| Blocked exits | 1 every 10 seconds | The rule is 10 minutes, so this is plenty |

- How many cameras one CPU can handle: we measure it in build step 2.
- Rough guess: one modern 16-core CPU may handle about 10 to 20 cameras at these rates. Add more CPU computers per area if needed.

## How it works, in 5 steps

1. Cameras send live video (low-resolution substream).
2. A computer inside the plant runs the AI on its CPU.
3. When the AI sees a risk, it sends an alert.
4. Each event is saved with a photo, time, area and shift.
5. A dashboard shows all events and trends.

## Methods used in every check

| Method | In simple words | Why we use it |
|---|---|---|
| Object detection (small model, e.g. YOLOX-Tiny) | Finds things in a video frame and draws a box around each one | Finds people, forklifts, PPE, smoke and fire |
| Transfer learning | Start with a model that already knows common objects, then retrain it on plant videos | Needs far fewer labelled images |
| Object tracking (ByteTrack) | Gives each person and forklift an ID and follows it from frame to frame | Lets us measure time, speed and paths |
| Zones (polygons) | Shapes we draw on each camera view | Marks restricted areas, exits and routes |
| Persistence check | Alert only if the AI sees the risk in most recent checks, e.g. 4 of the last 5 | One bad frame cannot cause an alarm |
| Cooldown | No repeat alert for the same thing for a few minutes | Stops alert spam |
| Hard negatives | Train with look-alikes, like steam, orange lights and welding sparks | Teaches the AI what is NOT a risk |
| INT8 with OpenVINO | Makes models smaller and faster on the CPU | More cameras per computer |
| Human feedback loop | Safety team marks alerts right or wrong. Wrong ones go back into training | The AI gets better over time |

## Check 1. Smoke and fire

- Watch mixers, curing presses and rubber stores.
- The AI looks for smoke and flames.
- Curing presses give off steam. Steam looks like smoke, so we train the AI to tell them apart.
- Alert only if smoke stays for a few seconds. This cuts false alarms.
- This adds to the fire alarms. It does not replace them.

**How the AI does it**

| Step | Method | In simple words |
|---|---|---|
| 1 | Detection with 3 classes: smoke, fire, steam | Steam is its own class, so the AI stops calling steam smoke. Runs at 2 frames per second |
| 2 | Second look (image classifier) | A small model checks only the boxes found: smoke, steam or dust? Cheap, because it runs rarely |
| 3 | Behaviour over time | Steam fades fast after it leaves a vent. Smoke keeps growing and spreading. We watch the box size over a few seconds |
| 4 | Persistence check | Alert only if smoke or fire stays for a few seconds |
| Option | Thermal cameras | Show heat and catch hot spots before smoke appears. Many raise a heat alarm on their own, so they use no CPU |

**First model (2026-12-23)**

- Fire and smoke only, trained on the laptop CPU from D-Fire: 21,527 public fire and smoke pictures, free to use (CC0). Pictures D-Fire took from other owners are left out.
- D-Fire has no steam. Steam gets its own label once we have labelled plant pictures with steam. Until then, expect some steam false alarms near curing presses.

## Check 2. PPE and unsafe acts

- Check helmet, gloves, safety shoes and vest. The list can change per area.
- Draw "restricted areas" around machines on each camera view.
- Alert when someone enters a restricted area, or works without PPE.

**How the AI does it**

| Step | Method | In simple words |
|---|---|---|
| 1 | Person detection | Find every person. Runs at 2 to 5 frames per second |
| 2 | Zone check (point-in-polygon, OpenCV) | Checks if the person's foot point is inside a restricted area. Simple math, almost no CPU |
| 3 | PPE detection per person (second-stage model) | Cut out each person and look for helmet, vest, gloves and shoes |
| 4 | Match by position | A helmet counts only near the head. Shoes count only near the feet |
| 5 | Pose estimation (RTMPose) | Finds body points like head, hands and feet. Confirms the helmet is worn, not carried. Spots a hand inside a machine zone. Runs only for people near a machine, to save CPU |
| 6 | Persistence and cooldown | Alert once per person ID, only if PPE is missing for a few seconds |

- Gloves and shoes are small. They need cameras close to the work. Far cameras can reliably check only helmet and vest.
- Option: if the cameras have a built-in zone alarm with a person filter, use it for restricted areas to save CPU.
- Later option: read the machine controller (PLC), so an area counts as restricted only while the machine runs.

**First build (2026-12-23)**

- Zones are drawn on a web page over each camera's picture, and start working without a restart.
- Person IDs come from a simple tracker (closest box, measured in body heights). Check 3 uses the same tracker.
- Pose (step 5) is not built yet. Step 4 already stops a carried helmet from counting.

## Check 3. Forklift near-misses

- Watch warehouses and the shop floor.
- The AI follows each forklift and each person.
- Flag a near-miss when they come closer than a set gap, for example 2 metres.
- We calibrate each camera once, so the gap is measured right.

**How the AI does it**

| Step | Method | In simple words |
|---|---|---|
| 1 | Detect forklifts and people | Small model retrained on our plant's forklifts. Runs at 8 to 10 frames per second, only on cameras that see forklifts |
| 2 | Tracking (ByteTrack with a Kalman filter) | Each one gets an ID. The Kalman filter smooths jumpy positions and estimates speed |
| 3 | Full camera calibration (OpenCV) | Show each camera a printed checkerboard to measure lens bending. Then tape-measure 6 or more floor points. This gives a top-down floor map in metres |
| 4 | One floor map per flat area | Ramps and loading docks get their own floor map |
| 5 | Person foot point | Normally the bottom of the person box. If a load or rack hides the legs, we estimate the feet from the head, using average height (about 1.7 m) and the calibration |
| 6 | Forklift floor outline | A keypoint model marks the forklift's 4 floor corners and fork tips. Runs only on forklift cut-outs, so it is cheap. Simple start: use the bottom edge of the forklift box |
| 7 | Closest gap | Measure from the person's feet to the nearest part of the forklift outline, not middle to middle |
| 8 | Time-to-collision | Use speed and direction to predict the next 1 to 2 seconds. Flag if they will get too close |
| 9 | Near-miss rule | Flag only if the forklift is moving, and the gap is under the limit (e.g. 2 m) or time-to-collision is short |
| 10 | Blind corners | Overlapping cameras. Match the same person across cameras by their spot on the floor map |

- This is the busiest check for the CPU. Motion check first helps a lot, because aisles are often empty.
- A phone alert is too late to stop a crash. This check records near-misses for trends and coaching. For live warnings, add sensors on the forklifts (radar or radio tags) or warning lights at blind corners.
- Saved paths feed a heatmap of near-miss hotspots in Check 5.

**First build (2026-12-24)**

- Steps 1, 4, 7, 8 and 9 are built. The gap is measured in metres on each camera's floor map.
- Floor maps are marked on the web page: click 4 or more floor spots and type where each one is. With 6 or more, the page catches a typo.
- Tracking uses the simple tracker from Check 2, plus speed averaged over the last second. No ByteTrack or Kalman filter yet. Switch if plant videos show jumpy IDs or speeds.
- No checkerboard lens correction yet. Fine for normal lenses. A wide-angle lens with bent lines will need it.
- Feet are the bottom of the person box. Feet from the head (step 5) is not built.
- The forklift outline (step 6) is a set-size box on the floor: `forklift_length` and `forklift_width` in the settings. It starts at the near side of the picture box and is turned the way the forklift drives. No keypoint model yet. Measure the plant's biggest forklift and put its size in the settings.
- No blind-corner matching (step 10) and no motion check yet.
- The driver is skipped: a person standing inside a forklift's box, well above its bottom edge.
- It needs `models/people_forklifts.onnx`, which does not exist yet. Public COCO models know people but not forklifts, so it needs plant pictures (build step 4).

## Check 4. Blocked exits and fire points

- Mark fire exits, hydrant points and emergency routes on each camera view.
- Alert if an object stays there too long, for example 10 minutes.
- People walking past do not count. Only things left behind.

**How the AI does it**

| Step | Method | In simple words |
|---|---|---|
| 1 | Zones | Draw exit, hydrant and route zones on each camera view |
| 2 | Detection plus stillness check | Find pallets, boxes, trolleys and forklifts in a zone. If a tracked object barely moves for 10 minutes, it counts as left behind |
| 3 | Change detection against a "clear" photo | Keep a photo of each zone when it is clear. Compare it with now using SSIM, a score for how alike two images are. This catches odd objects the model never learned |
| 4 | Ignore people | Hide person boxes before comparing, so people walking past do not count |
| 5 | Handle light changes | SSIM copes with light changes better than a simple pixel compare. Refresh the clear photo only when the zone is known to be empty, e.g. after the team clears an alert |
| 6 | Is the hydrant visible? | Detect the hydrant or extinguisher itself. If it stays hidden for 10 minutes, flag it |
| 7 | Coverage rule | Alert only if a set part of the zone is blocked, e.g. 30% |

- Runs once every 10 seconds, so it uses very little CPU.

**First build (2026-12-24)**

- Steps 1, 3, 4, 5 and 7 are built. Exit zones and the clear photo are made on the web page.
- A zone counts as blocked when 30% of it changed. It alerts when blocked in 54 of the last 60 checks (about 9 of 10 minutes), once per block.
- People are hidden before comparing. If they hide more than half of a zone, that check is skipped for it.
- Added: if 60% of the whole view changed, the lights are off or the camera moved. The camera is skipped until it looks like its clear photo again.
- The clear photo is refreshed by hand: a button on the web page, used after the team clears the exits.
- Not built yet: step 2 (stillness check) and step 6 (hydrant visible). Both need a model trained on plant pictures of pallets, boxes, trolleys and hydrants.
- It needs `models/people_forklifts.onnx` to hide people. Same model as Checks 2 and 3.

## Check 5. Trend data for audits

- Every event is stored with type, area, camera, shift, time and photo.
- The dashboard shows counts by area, by shift and by week.
- One-click export to PDF or Excel for audits and award submissions.

**How the data is handled**

| Step | Method | In simple words |
|---|---|---|
| 1 | One event per incident | Merge repeat alerts for the same tracked ID into one event, so counts are true |
| 2 | Shift tagging | Match each event's time to the shift timetable |
| 3 | Grouping in the database (SQL GROUP BY) | Count events by area, shift, week and type |
| 4 | Rates, not only counts | Events per shift or per working hour, so a busy area is compared fairly with a quiet one |
| 5 | Trend lines | 7-day moving average and week-on-week change |
| 6 | Hotspot heatmap | Show where near-misses happen on the floor map |
| 7 | Pareto chart | Bars sorted biggest first. Shows the few areas or types that cause most events |
| 8 | Confirmed events only | Audit reports use only events the safety team marked as right |

**First build (2026-12-24)**

- All 8 steps are built, on a "Trends & audits" page. Excel and PDF reports are one click each.
- Events are stored in SQLite (`events/events.db`), not PostgreSQL. It is one file, with no server to install. All checks and the web page share it.
- Step 1: alerts of the same kind on the same camera, each within 2 minutes of the one before, are one event. This does not use the tracked ID, so it also joins alerts when the tracker loses a person and gives a new ID.
- Step 3: counting is done in Python (`safety/trends.py`), not with SQL GROUP BY. The page and both reports use the same code, so they always agree.
- Step 6: the heatmap is drawn on the camera's picture, not the floor map, and shows every kind of event, not only near-misses. Each event keeps the spot where its box touched the floor.
- Step 8: each alert's photo pop-up has Confirm and False alarm buttons. False alarms never count. Reports count only confirmed events, and say how many were not reviewed yet.
- Shifts are set in `config/web.toml`: A from 06:00, B from 14:00, C from 22:00. Change them to the plant's real timetable.

## Cameras page

- Every camera is added on the web page, as a live RTSP stream or a video file on the computer.
- All 4 checks share one camera list, `config/cameras.json`. Each camera has its name, area, address and the checks that watch it.
- A Test button shows a picture from the camera before it is saved.
- A running check looks at the list every 5 seconds. It starts new cameras and stops removed ones. No restart needed.
- RTSP addresses can hold a password. The file can be read only by its owner, and the page, logs and error messages show the password as ****.
- Live cameras use TCP, and a camera that does not answer is given 5 seconds before the next try.
- **First build (2026-12-24).** Modelled on the Airport project's camera page. Not yet: finding cameras on the network by itself (ONVIF), and a password vault for camera passwords.

## Replays on the check pages

- Each check page plays a recorded camera video at the top, like the Airport project.
- A replay is made once in the background, in `events/replays/`: an MP4 copy of the video, and the fire model's boxes at 5 looks a second.
- The fire page draws the boxes on the video. Its right side has a card for fire and for smoke: the hits in the last checks, the alert state, and a chart over time. Click a chart to jump there.
- The cards use the same alert rules as the live check, so the replay alerts at the same moments.
- Pages whose model is not added yet (PPE, forklift, exits) play the video without boxes.
- Live RTSP cameras have no replay. A changed video gets a new replay, and the old one is deleted.
- **First build (2026-12-24).** Fire video: fire found from 1.63 s, smoke from 2.63 s. Not yet: a new Airport-style dashboard and reports page.

## Tools we plan to use

| Tool | What it does |
|---|---|
| Python service | Reads camera feeds, runs the checks and sends alerts |
| OpenCV and FFmpeg | Read video, calibrate cameras, build floor maps, compare images (SSIM) |
| OpenVINO | Runs models fast on Intel CPUs, with INT8 |
| ONNX Runtime | Runs models on any CPU, including AMD and Mac |
| YOLOX-Tiny or PicoDet | Small detection models built for CPUs. Apache 2.0 license, free for business use |
| RTMPose | Finds body points. Built to run fast on CPUs. Apache 2.0 license |
| ByteTrack | Tracker, light on CPU. MIT license |
| CVAT | Free tool to label plant images for training |
| D-Fire | Free public fire and smoke pictures (CC0) to train the first fire model |
| Rented cloud GPU | Only if training on the CPU is too slow, a few hours at a time |
| SQLite | A database in one file that stores events. Built instead of PostgreSQL. Move to PostgreSQL only if many computers must write to it |
| Web dashboard (FastAPI) | Shows events, trends, heatmaps and exports. Built: a dashboard, one page per check, restricted areas, floor maps, exit zones, and trends with reports |
| Alerts | Phone message and a control room screen |
| Intel DL Streamer (optional) | Like DeepStream, but for Intel CPUs. Use it if the simple Python service gets too slow |

- License check: Ultralytics YOLO uses the AGPL license, which can force you to share your code. For business use, buy their license or use the Apache 2.0 models above.

## Build steps

1. Visit the plant. List cameras, areas, shifts and PPE rules. Note the CPU model and core count. Record sample videos.
2. Speed test: run the small models on the plant CPU. Measure how many cameras one computer can handle.
3. Start a pilot in one area, like one curing press line and one warehouse.
4. Label plant images in CVAT, including look-alikes like steam. Train on the laptop CPU (the fire model starts from D-Fire). Rent a cloud GPU only if that is too slow. Convert to OpenVINO or ONNX with INT8.
5. Calibrate the pilot cameras. Mark zones and floor points.
6. Add alerts and the dashboard.
7. Run the pilot for 2 to 4 weeks with the safety team. Fix false alarms.
8. Roll out to all areas, one by one.

## How we check it works

- Replay recorded videos with known events. The AI must catch them.
- Recall: the share of real events the AI catches. Aim very high for fire and forklifts.
- Precision: the share of alerts that are right. Keep it high, so staff trust the alerts.
- Count false alarms per camera per day.
- CPU load stays under about 70%, and each alert arrives within a few seconds.
- The safety team marks each pilot alert as right or wrong.

## Things to keep in mind

- The AI is a helper. Fire alarms, sprinklers and safety staff stay in charge.
- A CPU means lower frame rates. Fine for these checks, but very short events between frames can be missed.
- Training on our own CPU keeps plant images in the plant. A cloud GPU would need them uploaded, so check company rules first.
- Save short clips or photos only, not full video. Blur faces if company privacy rules need it.
- Cameras need good light and a clear view. Some may need moving.

## Questions for you

- How many cameras are there? Can we get live video from them over the network?
- Do the cameras have a low-resolution substream, or built-in zone or heat alarms?
- Which CPU will run this in the plant (model and number of cores)? Is it Intel?
- If CPU training is too slow, can we upload plant images to a rented cloud GPU?
- Which PPE is needed in each area?
- Where should alerts go: phone, control room screen or siren?
- What are the shift timings?
