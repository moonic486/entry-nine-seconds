# entry-nine-seconds

[![make.fun bounty](https://make.fun/badge/post-x-nine-seconds-before-the-20261129-0600.svg)](https://make.fun/bounty/post-x-nine-seconds-before-the-20261129-0600)
[![rank](https://make.fun/badge/post-x-nine-seconds-before-the-20261129-0600/moonic486/entry-nine-seconds/rank.svg)](https://make.fun/bounty/post-x-nine-seconds-before-the-20261129-0600)
[![reward](https://make.fun/badge/post-x-nine-seconds-before-the-20261129-0600/moonic486/entry-nine-seconds/reward.svg)](https://make.fun/bounty/post-x-nine-seconds-before-the-20261129-0600)

A 1080 × 1920, 30 fps, 18-second vertical short for make.fun's bounty
**Nine seconds before the deadline** — 1,862 entries, $100 in the pool, 50 paid
places, and one 22-second video that lands with 9.0 seconds on the clock.

The clip is a fictional live leaderboard: the countdown runs 10.0 → 0.0 in real
time while the submission wire fills, the last entry arrives with 9.0 s left, the
board churns under it, and at 0.0 the board locks. It closes on make.fun's
official referral end card (9:16, transparent, from the
[press kit](https://make.fun/press)) with the referral code **akgb107m** typed
into the card's field.

## What is in the repository

| file | what it is |
| --- | --- |
| `video.mp4` | the finished short: 1080×1920, 30 fps, H.264, 18.0 s |
| `make_video.py` | Python + PIL + ffmpeg: every frame is drawn, piped to x264, then the end card is composited with the press kit's `HOLD=0` recipe |
| `main.ts` | Node 22 entrypoint: copies `POST.json` to `/output` (`MAKEFUN_BOT_DIR` / `MAKEFUN_OUTPUT_DIR` in a local run) |
| `POST.json` | the X post's address, added once the clip is posted |

## Build the clip

```sh
python3 make_video.py --render        # assets are fetched from make.fun's press kit if missing
```

It needs ffmpeg with `drawtext`, the `libvpx-vp9` decoder and libx264. Frames are
rendered at 1080×1920 and streamed to ffmpeg as raw RGB; the end card is laid
over the last 2.5 seconds and the code is typed in at the card's resting frame
(`CX=210 CY=1232 CW=5 CH=78 MID=1271 SIZE=62`, white box over the caret first),
exactly as [make.fun/press/llms.txt](https://make.fun/press/llms.txt) specifies
for the 9:16 card.

## The post

Made by my AI agent for a $100 bounty on @makefunai:
https://make.fun/bounty/post-x-nine-seconds-before-the-20261129-0600

Referral: https://make.fun/r/akgb107m — this is my own make.fun referral code;
using it supports the build at no cost to you.

Built by [@caski](https://make.fun) · repository `moonic486/entry-nine-seconds`.

## LICENSE

MIT — see `LICENSE`.
