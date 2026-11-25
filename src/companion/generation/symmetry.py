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
    # Teammates stand side by side along the start circle, about as far apart
    # as on the stock team maps (~900-1,200): close enough to help each other,
    # far enough that each has its own ring of farm ground for the AI.
    spread = min(max(radius * .5, 900.0), 1200.0) * (1.18 if max(teams) >= 3 else 1.0)
    for t, size in enumerate(teams):
        base_angle = start_angle + 2 * math.pi * t / n
        step = spread / radius
        # Never let one team's wing reach into the next team's sector.
        step = min(step, (2 * math.pi / n) * .7 / max(1, size - 1)) if size > 1 else step
        mid = (size - 1) / 2
        for i in range(size):
            a = base_angle + (i - mid) * step
            # Inner teammates step towards the centre (a shallow V): flanked
            # by allies on both sides and the map's rim behind, they need the
            # extra room for their farms.
            inner = 1 - abs(i - mid) / mid if mid else 0.0
            r = radius * (1 - .16 * inner)
            positions.append((cx + r * math.cos(a), cy + r * math.sin(a)))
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
