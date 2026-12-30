"""YOLOX settings for the Check 1 model: fire and smoke.

This is YOLOX-Tiny (the size the plan picked for a CPU) with only our changes:
2 labels, where the data is, and fewer rounds of training, because we start
from the official YOLOX-Tiny weights that already know general shapes.

The data folder is data/dfire. To keep it somewhere else, set DFIRE_FOLDER.
"""

import os
from pathlib import Path

from yolox.data import COCODataset, TrainTransform, ValTransform
from yolox.exp import Exp as YoloxExp

CEAT_FOLDER = Path(__file__).resolve().parent.parent
DATA_FOLDER = Path(os.environ.get("DFIRE_FOLDER", CEAT_FOLDER / "data" / "dfire"))
TRAIN_FOLDER = "train"
CHECK_FOLDER = "test"  # pictures the model never trains on, used to measure it


class Exp(YoloxExp):
    def __init__(self):
        super().__init__()
        # The YOLOX-Tiny shape, copied from YOLOX's exps/default/yolox_tiny.py
        self.depth = 0.33
        self.width = 0.375
        self.input_size = (416, 416)
        self.test_size = (416, 416)
        self.mosaic_scale = (0.5, 1.5)
        self.enable_mixup = False

        # Ours
        self.exp_name = "fire_smoke"
        self.num_classes = 2  # fire, smoke
        self.data_dir = str(DATA_FOLDER)
        self.train_ann = f"{TRAIN_FOLDER}.json"
        self.val_ann = f"{CHECK_FOLDER}.json"
        self.data_num_workers = 3  # leaves most CPU cores for the training itself

        # YOLOX trains from scratch for 300 rounds. We start from trained
        # weights, so far fewer are enough.
        self.max_epoch = 30
        self.warmup_epochs = 1
        self.no_aug_epochs = 3

    def get_dataset(self, cache: bool = False, cache_type: str = "ram"):
        # Same as YOLOX's, but our pictures are in train/images, not train2017.
        return COCODataset(
            data_dir=self.data_dir,
            json_file=self.train_ann,
            name=f"{TRAIN_FOLDER}/images",
            img_size=self.input_size,
            preproc=TrainTransform(max_labels=50, flip_prob=self.flip_prob, hsv_prob=self.hsv_prob),
        )

    def get_eval_dataset(self, **kwargs):
        return COCODataset(
            data_dir=self.data_dir,
            json_file=self.val_ann,
            name=f"{CHECK_FOLDER}/images",
            img_size=self.test_size,
            preproc=ValTransform(legacy=False),
        )
