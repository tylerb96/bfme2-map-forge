"""How big the land's features are drawn on this map.

An Auto map is sized by its playable land (pipeline.LAND_PER_PLAYER), smaller than the maps the land's shapes were
tuned on. The shapes' sizes are in metres - a coast's swings, a lake's breadth, the wavelength of hills and ridges -
so on a smaller map fewer of them fit and it looked emptier (owner 2026-12-15: "The new one looks a lot less
interesting"). `S` is the map's side over the side it would have had before (1 at full size, or when the player picks
a size), and the land's modules draw their noise and lengths through it, so a smaller map keeps as much going on,
each thing a little smaller. The bases' own ground (yards, farm rings, keep-outs) is the game's scale and never
goes through it. Set once per attempt by pipeline._attempt; one map at a time per process."""
from mapworkshop.mapkit.earth import fbm as _fbm, gradient_noise as _gradient_noise

S = 1.0


def set_scale(s):
    global S
    S = float(s)


def fbm(x, y, scale=900, seed=100, octaves=4):
    return _fbm(x, y, scale * S if S != 1.0 else scale, seed, octaves)


def gradient_noise(x, y, scale, seed):
    return _gradient_noise(x, y, scale * S if S != 1.0 else scale, seed)


def m(v):
    """A horizontal length of the land's features (not the bases'), in metres, at this map's scale."""
    return v * S if S != 1.0 else v
