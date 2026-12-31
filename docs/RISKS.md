# Risk and recovery limits

**Trying this on a camera you rely on is a bad idea.** A modified firmware update can make the entire camera unusable. One booting B700 accepted an official V1.6 reinstall over modified V1.6, restoring its stock PTP descriptor. This project still has no proven path to recover a camera that cannot boot or reach the updater, and no verified original V1.0 image. Participate only if you can accept losing the equipment and its contents.

The probability of a brick is **unknown**. One B700 completed the update and booted, but a single outcome cannot establish a failure rate. Hash checks, record sums, and successful readback of one patched field do not test every startup path or camera function. A later crash, malfunction, data loss, or unusable update menu remains possible.

The POC has **no practical exposure benefit**: the visible control remains capped at +2.0 EV and a +2⅓ EV PTP request was not applied. It does not change video bitrate. Do not present the patched file as a working feature modification or an official Nikon release.

The source code is supplied **as is, without warranty** under the MIT License. Each person decides whether to build or install an image and bears the associated risk. This notice is not a promise that any legal disclaimer can eliminate every form of liability. Nikon does not sponsor or support this experiment.

Nikon's [B700 download page](https://downloadcenter.nikonimglib.com/en/download/fw/440.html) identifies the official firmware as copyrighted by Nikon and says reproduction is not permitted. For that reason this repository contains only original code, a small patch journal, and factual observations. It does not host Nikon's updater, `firmware.bin`, camera images, or video clips.
