from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image


def contiguous_segments(rows: list[int]) -> list[tuple[int, int]]:
    if not rows:
        return []

    segments: list[tuple[int, int]] = []
    start = prev = rows[0]
    for row in rows[1:]:
        if row == prev + 1:
            prev = row
            continue
        segments.append((start, prev))
        start = prev = row
    segments.append((start, prev))
    return segments


def detect_title_bbox(image_array: np.ndarray) -> tuple[int, int, int, int]:
    scan_height = min(140, image_array.shape[0] // 4)
    scan = image_array[:scan_height].astype(np.int16)

    channel_max = scan.max(axis=2)
    channel_min = scan.min(axis=2)
    channel_mean = scan.mean(axis=2)

    # The title is dark/neutral. This excludes the red leader node.
    title_mask = (channel_max - channel_min <= 18) & (channel_mean <= 245)
    row_counts = title_mask.sum(axis=1)
    rows = np.where(row_counts > 20)[0].tolist()
    if not rows:
        raise ValueError("No black title text detected in the top band.")

    y0, y1 = contiguous_segments(rows)[0]
    cols = np.where(title_mask[y0 : y1 + 1].sum(axis=0) > 2)[0]
    if cols.size == 0:
        raise ValueError("No title columns detected.")

    return int(cols.min()), int(y0), int(cols.max()), int(y1)


def estimate_background(image_array: np.ndarray) -> tuple[int, int, int]:
    patches = np.vstack(
        [
            image_array[:20, :80].reshape(-1, 3),
            image_array[:20, -80:].reshape(-1, 3),
        ]
    )
    background = np.median(patches, axis=0).round().astype(np.uint8)
    return tuple(int(v) for v in background)


def remove_title(input_path: Path, output_path: Path) -> tuple[int, int, int, int]:
    image = Image.open(input_path).convert("RGB")
    image_array = np.array(image)
    x0, y0, x1, y1 = detect_title_bbox(image_array)

    pad_x = 12
    pad_y = 8
    fill_x0 = max(0, x0 - pad_x)
    fill_y0 = max(0, y0 - pad_y)
    fill_x1 = min(image_array.shape[1] - 1, x1 + pad_x)
    fill_y1 = min(image_array.shape[0] - 1, y1 + pad_y)

    background = estimate_background(image_array)
    image_array[fill_y0 : fill_y1 + 1, fill_x0 : fill_x1 + 1] = background

    output_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(image_array).save(output_path)
    return fill_x0, fill_y0, fill_x1, fill_y1


def build_output_path(input_path: Path, output_dir: Path) -> Path:
    return output_dir / f"{input_path.stem}_clean{input_path.suffix}"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Remove only the top black title text from topology images."
    )
    parser.add_argument("images", nargs="+", help="Input image paths.")
    parser.add_argument(
        "--output-dir",
        required=True,
        help="Directory for the edited images.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output_dir = Path(args.output_dir)

    for image_path_str in args.images:
        input_path = Path(image_path_str)
        output_path = build_output_path(input_path, output_dir)
        bbox = remove_title(input_path, output_path)
        print(f"{input_path} -> {output_path} | cleared bbox={bbox}")


if __name__ == "__main__":
    main()
