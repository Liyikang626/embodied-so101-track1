"""Colour segmentation of the saturated red and green cubes in the front RGB."""

import cv2
import numpy as np

from . import calib

# A cube resting on the table has its centre at z=0.015 and top face at
# z=0.030.  The visible silhouette is dominated by the top face; projecting its
# centroid onto the top-face plane measured within ~1 mm of the true centre on
# all 60 development starts (see tasks/vision/README.md).
TOP_PLANE_Z = 0.030
CUBE_CENTRE_Z = 0.015
# Small parallax compensation: the visible front/side faces pull the mask
# centroid towards the camera.  Displacement in the table plane measured from
# ground-truth validation on seeds 1000-1019 (offline only).
PARALLAX_GAIN = 0.7e-3


def color_mask(image, color):
    img = np.asarray(image)
    r = img[..., 0].astype(np.int32)
    g = img[..., 1].astype(np.int32)
    b = img[..., 2].astype(np.int32)
    if color == "red":
        return (r - np.maximum(g, b) > 45) & (r > 90)
    if color == "green":
        return (g - np.maximum(r, b) > 25) & (g > 60)
    raise ValueError(f"Unknown cube colour {color!r}")


def locate(image, color, z=TOP_PLANE_Z, min_area=60, exclude=None, parallax=True):
    """Return ``{"xy", "area", "pixel", "components"}`` for the largest blob.

    Returns ``None`` when no blob of at least ``min_area`` pixels exists.
    ``exclude`` optionally masks out image regions (e.g. a held cube).
    """
    mask = color_mask(image, color)
    if exclude is not None:
        mask = mask & ~exclude
    count, labels, stats, _ = cv2.connectedComponentsWithStats(
        mask.astype(np.uint8), connectivity=8
    )
    best = None
    for k in range(1, count):
        area = int(stats[k, cv2.CC_STAT_AREA])
        if area < min_area:
            continue
        if best is None or area > best[0]:
            best = (area, k)
    if best is None:
        return None
    ys, xs = np.nonzero(labels == best[1])
    pixel = (float(xs.mean()), float(ys.mean()))
    xy = calib.pixel_to_plane([pixel], z)[0, :2]
    if parallax:
        origin, _ = calib.pixel_rays([pixel])
        delta = xy - origin[0, :2]
        norm = np.linalg.norm(delta)
        if norm > 1e-6:
            xy = xy + PARALLAX_GAIN * delta / norm
    return {
        "xy": xy,
        "area": int(best[0]),
        "pixel": pixel,
        "components": int(count - 1),
    }


def mask_pixel(mask_bool, xy, z=TOP_PLANE_Z):
    """Return the image pixel of a 3-D point on the plane z (for debug/tests)."""
    return calib.project([[xy[0], xy[1], z]])[0]
