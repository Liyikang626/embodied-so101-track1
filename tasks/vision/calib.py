"""Front-camera geometry: output pixels <-> world coordinates.

The course front view is rendered with a wide square pinhole source
(``SOURCE_FOVY``) and then remapped so that output pixel ``p`` corresponds to
the source ray ``undistortPoints(p, K, D, P=source)``.  That is exactly the
normalised ray of the calibrated Brown-Conrady camera, so an output pixel maps
to a world ray through the registered ``front_pose()``.  All functions here
depend only on the public camera calibration in ``project.cameras``.
"""

from functools import lru_cache

import cv2
import numpy as np

from project.cameras import D, K, SIZE, SOURCE_FOVY, front_pose

W, H = SIZE
FOCAL = H / (2 * np.tan(np.radians(SOURCE_FOVY / 2)))
CX, CY = (W - 1) / 2, (H - 1) / 2
SOURCE_K = np.array([[FOCAL, 0, CX], [0, FOCAL, CY], [0, 0, 1.0]])


@lru_cache(maxsize=1)
def _pose():
    # A = world_from_cv @ diag(1,-1,-1); columns are MuJoCo camera axes
    # (x right, y up, z backward) expressed in world coordinates.
    return front_pose()


def pixel_rays(uv):
    """Output pixels ``(N,2)`` -> (origins ``(N,3)``, unit directions ``(N,3)``)."""
    uv = np.asarray(uv, dtype=np.float64).reshape(-1, 1, 2)
    und = cv2.undistortPoints(uv, K, D, P=SOURCE_K).reshape(-1, 2)
    xn = (und[:, 0] - CX) / FOCAL
    yn = (und[:, 1] - CY) / FOCAL
    # OpenCV camera: x right, y down, z forward. MuJoCo camera: y up, z back.
    dirs_cam = np.stack([xn, -yn, -np.ones_like(xn)], axis=1)
    origin, axes = _pose()
    dirs = dirs_cam @ axes.T
    dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
    return np.broadcast_to(origin, dirs.shape).copy(), dirs


def pixel_to_plane(uv, z):
    """Intersect pixel rays with the horizontal plane ``world z = z``."""
    origin, dirs = pixel_rays(uv)
    t = (z - origin[:, 2]) / dirs[:, 2]
    return origin + t[:, None] * dirs


def project(points):
    """World points ``(N,3)`` -> distorted output pixels ``(N,2)``."""
    origin, axes = _pose()
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    cam = (pts - origin) @ axes  # coordinates in MuJoCo camera frame
    depth = -cam[:, 2]
    xn = cam[:, 0] / depth
    yn = -cam[:, 1] / depth
    r2 = xn * xn + yn * yn
    k1, k2, p1, p2, k3 = D
    radial = 1 + k1 * r2 + k2 * r2 * r2 + k3 * r2**3
    xd = xn * radial + 2 * p1 * xn * yn + p2 * (r2 + 2 * xn * xn)
    yd = yn * radial + p1 * (r2 + 2 * yn * yn) + 2 * p2 * xn * yn
    u = K[0, 0] * xd + K[0, 2]
    v = K[1, 1] * yd + K[1, 2]
    return np.stack([u, v], axis=1)
