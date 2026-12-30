"""Train the fire and smoke model on the CPU.

YOLOX's own tools/train.py only runs on an NVIDIA graphics card, so this is a
small training loop around YOLOX's model, data loading and loss. It does the
same steps as YOLOX's trainer, without the GPU parts and the multi-size trick.

Run from the Ceat folder with the training Python:
    training/.venv/bin/python training/train_cpu.py --test-run
        trains for a few steps and tells you how long the full run will take
    training/.venv/bin/python training/train_cpu.py
        the full run. Saves training/output/latest.pth after every round
        (epoch). Stopping loses only the current round: carry on with --resume.
"""

import argparse
import logging
import time
from pathlib import Path

import torch
from yolox.exp import get_exp
from yolox.utils import ModelEMA, load_ckpt

TRAINING_FOLDER = Path(__file__).resolve().parent
EXP_FILE = TRAINING_FOLDER / "dfire_exp.py"
START_WEIGHTS = TRAINING_FOLDER / "weights" / "yolox_tiny.pth"
LATEST = TRAINING_FOLDER / "output" / "latest.pth"
EMA_DECAY = 0.9998  # same as YOLOX
PRINT_EVERY = 10  # steps
# The first steps are slow while the data workers start, so a test run does not time them.
TEST_RUN_WARMUP_STEPS = 3

log = logging.getLogger(__name__)


def load_weights(path: Path) -> dict:
    # weights_only=True refuses to run any code hidden in the file
    return torch.load(path, map_location="cpu", weights_only=True)


def save_checkpoint(
    model: torch.nn.Module, optimizer: torch.optim.Optimizer, next_epoch: int
) -> None:
    """Write to a temporary file first, so a crash never leaves half a checkpoint."""
    LATEST.parent.mkdir(exist_ok=True)
    temporary = LATEST.with_suffix(".tmp")
    checkpoint = {
        "start_epoch": next_epoch,
        "model": model.state_dict(),
        "optimizer": optimizer.state_dict(),
    }
    torch.save(checkpoint, temporary)
    temporary.replace(LATEST)


def train_one_step(model, optimizer, ema, lr_scheduler, batches, step_number: int) -> float:
    """One batch of pictures: guess, measure the mistake, nudge the weights. Returns the loss."""
    images, targets, _, _ = next(batches)
    outputs = model(images.float(), targets.float())

    optimizer.zero_grad()
    outputs["total_loss"].backward()
    optimizer.step()
    ema.update(model)

    learning_rate = lr_scheduler.update_lr(step_number + 1)
    for group in optimizer.param_groups:
        group["lr"] = learning_rate
    return outputs["total_loss"].item()


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the fire and smoke model on the CPU.")
    parser.add_argument("--batch-size", type=int, default=16, help="pictures per step")
    parser.add_argument("--resume", action="store_true", help=f"carry on from {LATEST}")
    parser.add_argument("--test-run", action="store_true", help="time a few steps, then stop")
    parser.add_argument("--test-steps", type=int, default=30, help="steps to time in a test run")
    parser.add_argument("--epochs", type=int,
                        help="number of rounds (default: max_epoch in dfire_exp.py)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    exp = get_exp(str(EXP_FILE))
    if args.epochs is not None:
        if args.epochs <= exp.no_aug_epochs:
            raise ValueError(f"--epochs must be more than {exp.no_aug_epochs}, "
                             "the plain-picture rounds at the end")
        exp.max_epoch = args.epochs
    model = exp.get_model()
    model.train()
    optimizer = exp.get_optimizer(args.batch_size)

    start_epoch = 0
    if args.resume:
        checkpoint = load_weights(LATEST)
        model.load_state_dict(checkpoint["model"])
        optimizer.load_state_dict(checkpoint["optimizer"])
        start_epoch = checkpoint["start_epoch"]
        log.info("Carrying on from %s at round %d", LATEST, start_epoch + 1)
    else:
        # The official weights know the 80 COCO labels. load_ckpt skips the
        # label layer, whose size does not match our 2 labels, and loads the rest.
        load_ckpt(model, load_weights(START_WEIGHTS)["model"])

    # The last few rounds use plain pictures (no mosaic), like YOLOX does.
    plain_pictures = start_epoch >= exp.max_epoch - exp.no_aug_epochs
    loader = exp.get_data_loader(
        batch_size=args.batch_size, is_distributed=False, no_aug=plain_pictures
    )
    if plain_pictures:
        model.head.use_l1 = True

    steps_per_epoch = len(loader)
    lr_scheduler = exp.get_lr_scheduler(exp.basic_lr_per_img * args.batch_size, steps_per_epoch)
    ema = ModelEMA(model, EMA_DECAY)
    ema.updates = steps_per_epoch * start_epoch
    batches = iter(loader)
    log.info("%d pictures, %d steps per round, %d rounds",
             len(loader.dataset), steps_per_epoch, exp.max_epoch)

    if args.test_run:
        for step in range(TEST_RUN_WARMUP_STEPS):
            train_one_step(model, optimizer, ema, lr_scheduler, batches, step)

        started = time.monotonic()
        for step in range(1, args.test_steps + 1):
            step_number = TEST_RUN_WARMUP_STEPS + step
            loss = train_one_step(model, optimizer, ema, lr_scheduler, batches, step_number)
            if step % PRINT_EVERY == 0:
                log.info("step %d of %d, loss %.2f", step, args.test_steps, loss)

        seconds_per_step = (time.monotonic() - started) / args.test_steps
        hours_per_epoch = seconds_per_step * steps_per_epoch / 3600
        total_hours = hours_per_epoch * exp.max_epoch
        log.info("%.1f seconds per step. One round: %.1f hours. "
                 "All %d rounds: %.0f hours (%.1f days).",
                 seconds_per_step, hours_per_epoch, exp.max_epoch, total_hours, total_hours / 24)
        return

    for epoch in range(start_epoch, exp.max_epoch):
        if epoch == exp.max_epoch - exp.no_aug_epochs and not plain_pictures:
            loader.close_mosaic()
            model.head.use_l1 = True
            plain_pictures = True
            log.info("Switching to plain pictures for the last %d rounds", exp.no_aug_epochs)

        started = time.monotonic()
        for step in range(steps_per_epoch):
            step_number = epoch * steps_per_epoch + step
            loss = train_one_step(model, optimizer, ema, lr_scheduler, batches, step_number)
            if (step + 1) % PRINT_EVERY == 0:
                log.info("round %d of %d, step %d of %d, loss %.2f",
                         epoch + 1, exp.max_epoch, step + 1, steps_per_epoch, loss)

        # Save the smoothed (EMA) weights, like YOLOX does. They give steadier results.
        save_checkpoint(ema.ema, optimizer, epoch + 1)
        hours = (time.monotonic() - started) / 3600
        log.info("Round %d done in %.1f hours, saved %s", epoch + 1, hours, LATEST)

    log.info("Training finished. Next: export to ONNX (see \"The models\" in README.md).")


if __name__ == "__main__":
    main()
