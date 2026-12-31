"""Measure video-packet bitrate in a user-supplied MP4 with ffprobe.

Only summary metrics are printed. No camera video is included in this project.
"""

import argparse
import json
import subprocess
from pathlib import Path


def measure(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=codec_name,width,height,avg_frame_rate:format=duration,size,bit_rate:"
         "packet=pts_time,duration_time,size", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(result.stdout)
    packets = [p for p in data.get("packets", []) if "pts_time" in p]
    if not packets:
        raise ValueError("No timestamped video packets")
    start = min(float(p["pts_time"]) for p in packets)
    end = max(float(p["pts_time"]) + float(p.get("duration_time", 0)) for p in packets)
    if end <= start:
        raise ValueError("Invalid packet timeline")
    total = sum(int(p["size"]) for p in packets)
    by_second: dict[int, int] = {}
    for packet in packets:
        second = int(float(packet["pts_time"]) - start)
        by_second[second] = by_second.get(second, 0) + int(packet["size"])
    full_second_rates = [by_second.get(n, 0) * 8 / 1_000_000 for n in range(int(end - start))]
    return {
        "stream": data["streams"][0],
        "video_packet_count": len(packets),
        "measured_duration_seconds": end - start,
        "video_payload_bytes": total,
        "video_payload_mbps": total * 8 / (end - start) / 1_000_000,
        "full_second_mbps_min": min(full_second_rates) if full_second_rates else None,
        "full_second_mbps_max": max(full_second_rates) if full_second_rates else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    args = parser.parse_args()
    print(json.dumps(measure(args.video.resolve(strict=True)), indent=2))


if __name__ == "__main__":
    main()
