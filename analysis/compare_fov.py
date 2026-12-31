"""Estimate how much of a 4:3 still appears in selected movie frames.

Use a preview made locally from a still/RAW and an unmodified local movie.
The camera and zoom should stay approximately fixed. No images are uploaded.

Example:
  magick photo.NRW -auto-orient -resize 1600x preview.jpg
  python analysis/compare_fov.py --still preview.jpg --video clip.MP4

Requires: pip install opencv-python
"""

from __future__ import annotations

import argparse
import json

import cv2
import numpy as np


def compare(still_path: str, video_path: str, times: list[float]) -> dict:
    still = cv2.imread(still_path, cv2.IMREAD_GRAYSCALE)
    if still is None:
        raise ValueError("Could not read still preview")
    detector = cv2.SIFT_create(nfeatures=7000)
    still_points, still_desc = detector.detectAndCompute(still, None)
    if still_desc is None:
        raise ValueError("No still-image features found")
    capture = cv2.VideoCapture(video_path)
    if not capture.isOpened():
        raise ValueError("Could not read movie")
    frames = []
    try:
        for seconds in times:
            capture.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000)
            ok, image = capture.read()
            if not ok:
                raise ValueError(f"Could not read movie at {seconds} seconds")
            movie = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            movie_points, movie_desc = detector.detectAndCompute(movie, None)
            if movie_desc is None:
                raise ValueError(f"No movie-frame features at {seconds} seconds")
            pairs = cv2.BFMatcher().knnMatch(movie_desc, still_desc, k=2)
            matches = [pair[0] for pair in pairs
                       if len(pair) == 2 and pair[0].distance < 0.7 * pair[1].distance]
            if len(matches) < 30:
                raise ValueError(f"Too few feature matches at {seconds} seconds")
            source = np.float32([movie_points[m.queryIdx].pt for m in matches])
            target = np.float32([still_points[m.trainIdx].pt for m in matches])
            transform, inlier_mask = cv2.estimateAffinePartial2D(
                source, target, method=cv2.RANSAC, ransacReprojThreshold=3.5
            )
            if transform is None or int(inlier_mask.sum()) < 30:
                raise ValueError(f"Could not fit reliable alignment at {seconds} seconds")
            height, width = movie.shape
            corners = np.float32([[[0, 0], [width, 0], [width, height], [0, height]]])
            mapped = cv2.transform(corners, transform)[0]
            x_min, y_min = mapped.min(axis=0)
            x_max, y_max = mapped.max(axis=0)
            still_height, still_width = still.shape
            frames.append({
                "seconds": seconds,
                "inliers": int(inlier_mask.sum()),
                "horizontal_fraction_of_still": round(float((x_max - x_min) / still_width), 4),
                "vertical_fraction_of_still": round(float((y_max - y_min) / still_height), 4),
            })
    finally:
        capture.release()
    return {"still_size": [still.shape[1], still.shape[0]],
            "movie_size": [width, height], "frames": frames}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--still", required=True, help="local JPEG/PNG preview of the still")
    parser.add_argument("--video", required=True, help="local movie file")
    parser.add_argument("--times", type=float, nargs="+", default=[1, 2, 3, 4])
    args = parser.parse_args()
    print(json.dumps(compare(args.still, args.video, args.times), indent=2))


if __name__ == "__main__":
    main()
