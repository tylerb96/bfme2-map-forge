"""Start-position layouts. FFA: N-fold rotational. Team: mirrored pairs."""
import math


def rotational_positions(center, radius, count, start_angle=-math.pi / 2):
    """FFA: `count` positions evenly spaced on a circle around `center`."""
    cx, cy = center
    return [
        (cx + radius * math.cos(start_angle + 2 * math.pi * i / count),
         cy + radius * math.sin(start_angle + 2 * math.pi * i / count))
        for i in range(count)
    ]


def mirrored_positions(center, radius, teams, start_angle=-math.pi / 2):
    """Team: `teams` clusters evenly spaced on a circle (one per team), each
    cluster's own players stacked tightly together so the team starts
    adjacent rather than opposite each other. `teams` is a list of player
    counts, one per team, e.g. [2, 2] for 2v2."""
    cx, cy = center
    n = len(teams)
    positions = []
    cluster_spread = radius * 0.12
    for t, size in enumerate(teams):
        base_angle = start_angle + 2 * math.pi * t / n
        bx = cx + radius * math.cos(base_angle)
        by = cy + radius * math.sin(base_angle)
        for i in range(size):
            offset = (i - (size - 1) / 2) * cluster_spread
            angle = base_angle + math.pi / 2
            positions.append((bx + offset * math.cos(angle), by + offset * math.sin(angle)))
    return positions


def mirror_fold(xs, ys, center, count, start_angle=-math.pi / 2):
    """Kaleidoscope fold for `count`-player FFA terrain: every point maps into
    one half-wedge, mirrored across each start's ray and each gap's bisector.
    Unlike a plain modulo fold (which leaves a visible seam where each wedge
    meets the next), mirroring is continuous, so noise sampled
    through it has no seams - and each player's wedge is exactly the same
    ground, reflected, so no start gets better terrain than another."""
    import numpy as np
    cx, cy = center
    dx, dy = xs - cx, ys - cy
    radius = np.hypot(dx, dy)
    wedge = 2 * math.pi / count
    rel = np.mod(np.arctan2(dy, dx) - start_angle, wedge)
    folded = np.minimum(rel, wedge - rel) + start_angle
    return cx + radius * np.cos(folded), cy + radius * np.sin(folded)
