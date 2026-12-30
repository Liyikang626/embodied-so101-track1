"""Obstacle-aware transport-route planner on the table plane.

A* on a 1 cm grid over the table, with barrier walls and still-present cubes
inflated by the carried cube's half-size plus a clearance margin.  Paths are
shortcut-smoothed with line-of-sight checks, giving 2-4 waypoints that the
closed-loop controller executes at carry height.
"""

import heapq

import numpy as np

from project.scene import HALF

from .scene import barrier_boxes

DEFAULT_CLEARANCE = 0.015   # extra gap beyond the cube's own half-size
CUBE_OBSTACLE_RADIUS = 2 * HALF + 0.0015   # other cube: just above min. spacing
GRID = 0.01
X_RANGE = (0.03, 0.57)
Y_RANGE = (0.06, 0.36)


class Obstacles:
    def __init__(self, variant, clearance, cube_centers=()):
        self.rects = []
        for x, y0, y1, ht in barrier_boxes(variant):
            m = ht + HALF + clearance
            self.rects.append((x - m, x + m, y0 - m, y1 + m))
        self.circles = [(float(cx), float(cy), CUBE_OBSTACLE_RADIUS)
                        for cx, cy in cube_centers]

    def blocked(self, x, y):
        for x0, x1, y0, y1 in self.rects:
            if x0 <= x <= x1 and y0 <= y <= y1:
                return True
        for cx, cy, r in self.circles:
            if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
                return True
        return False

    def segment_clear(self, a, b, step=0.002, margin=0.0):
        a = np.asarray(a, dtype=float)
        b = np.asarray(b, dtype=float)
        length = float(np.linalg.norm(b - a))
        n = max(1, int(np.ceil(length / step)))
        for i in range(1, n):
            p = a + (b - a) * (i / n)
            if self.blocked(p[0], p[1]):
                return False
        return True


def plan_route(start, goal, variant, cube_obstacles=(), clearance=DEFAULT_CLEARANCE,
               grid=GRID):
    """Return waypoints [(x, y), ...] after ``start`` up to and including ``goal``.

    Falls back to a straight segment if no grid path exists (the caller's
    success criterion and collision counters then expose the failure).
    """
    start = np.asarray(start, dtype=float)[:2]
    goal = np.asarray(goal, dtype=float)[:2]
    obs = Obstacles(variant, clearance, cube_obstacles)
    if not obs.rects:
        return [tuple(goal)]
    xs = np.arange(X_RANGE[0], X_RANGE[1] + 1e-9, grid)
    ys = np.arange(Y_RANGE[0], Y_RANGE[1] + 1e-9, grid)

    def to_cell(p):
        return (int(round((p[0] - xs[0]) / grid)), int(round((p[1] - ys[0]) / grid)))

    def to_xy(cell):
        return np.array([xs[cell[0]], ys[cell[1]]])

    def nearest_free(p, max_ring=8):
        c0 = to_cell(p)
        c0 = (min(max(c0[0], 0), len(xs) - 1), min(max(c0[1], 0), len(ys) - 1))
        if not obs.blocked(*to_xy(c0)):
            return c0
        best = None
        for ring in range(1, max_ring + 1):
            for dx in range(-ring, ring + 1):
                for dy in range(-ring, ring + 1):
                    if max(abs(dx), abs(dy)) != ring:
                        continue
                    c = (c0[0] + dx, c0[1] + dy)
                    if not (0 <= c[0] < len(xs) and 0 <= c[1] < len(ys)):
                        continue
                    if obs.blocked(*to_xy(c)):
                        continue
                    d = np.hypot(dx, dy)
                    if best is None or d < best[0]:
                        best = (d, c)
            if best is not None:
                return best[1]
        return None

    start_cell = nearest_free(start)
    goal_cell = nearest_free(goal)
    if start_cell is None or goal_cell is None:
        return [tuple(goal)]
    start_xy = to_xy(start_cell)
    goal_xy = to_xy(goal_cell)

    if obs.segment_clear(start_xy, goal_xy):
        return [tuple(goal)]
    open_heap = [(float(np.linalg.norm(start_xy - goal_xy)), 0.0, start_cell)]
    came = {start_cell: None}
    cost = {start_cell: 0.0}
    neighbours = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                  if (dx, dy) != (0, 0)]
    found = False
    while open_heap:
        _, g, cell = heapq.heappop(open_heap)
        if cell == goal_cell:
            found = True
            break
        if g > cost.get(cell, np.inf) + 1e-12:
            continue
        for dx, dy in neighbours:
            nc = (cell[0] + dx, cell[1] + dy)
            if not (0 <= nc[0] < len(xs) and 0 <= nc[1] < len(ys)):
                continue
            nxy = to_xy(nc)
            if nc != goal_cell and obs.blocked(nxy[0], nxy[1]):
                continue
            step = float(np.hypot(dx, dy)) * grid
            ng = g + step
            if ng >= cost.get(nc, np.inf) - 1e-12:
                continue
            # Do not cut corners through inflated rectangles.
            if dx and dy:
                if obs.blocked(*to_xy((cell[0] + dx, cell[1]))) or obs.blocked(
                    *to_xy((cell[0], cell[1] + dy))
                ):
                    continue
            cost[nc] = ng
            came[nc] = cell
            h = float(np.linalg.norm(nxy - goal_xy))
            heapq.heappush(open_heap, (ng + h, ng, nc))
    if not found:
        return [tuple(goal)]
    cells = []
    cell = goal_cell
    while cell is not None:
        cells.append(cell)
        cell = came[cell]
    cells.reverse()
    pts = [to_xy(c) for c in cells]
    # Greedy line-of-sight shortcutting.
    kept = [pts[0]]
    i = 0
    while i < len(pts) - 1:
        j = len(pts) - 1
        while j > i + 1 and not obs.segment_clear(pts[i], pts[j]):
            j -= 1
        kept.append(pts[j])
        i = j
    waypoints = [tuple(p) for p in kept[1:]]
    # Replace the first/last grid-snapped points by the true goal.
    if waypoints:
        waypoints[-1] = tuple(goal)
    return waypoints


def route_length(start, route):
    pts = [np.asarray(start, dtype=float)] + [np.asarray(w, dtype=float) for w in route]
    return float(sum(np.linalg.norm(b - a) for a, b in zip(pts, pts[1:])))
