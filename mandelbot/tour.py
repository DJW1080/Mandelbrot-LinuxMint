"""Camera paths and fixed-point reference orbits for the guided Mandelbrot tour."""

import cmath
from dataclasses import dataclass, replace
from functools import lru_cache

REGION_SECONDS = 32.0
FADE_SECONDS = 1.6
OVERVIEW_SPAN = 6.0


@dataclass(frozen=True)
class Region:
    name: str
    real: float
    imaginary: float
    start_span: float
    end_span: float
    group: str
    description: str
    landing: int = 0


@dataclass(frozen=True)
class View:
    name: str
    real: float
    imaginary: float
    span: float
    opacity: float
    landing: int = 0
    place: int = 0
    position: float = 0.0


# Coordinates and landing steps come from the MIT-licensed Windows v0.2.0 tour.
REGIONS = (
    Region("Whole set", -1.76, 0, 6.0, 0.14, "Start wide", "Follow the antenna to a tiny copy."),
    Region("Miniature Mandelbrot", -1.76, 0, 0.14, 0.046, "Start wide", "A small copy on the antenna."),
    Region("Deep star", 0.4245127190500397, 0.20753022816674532, 4e-13, 4e-15,
           "Deep zoom", "Six rays studded with smaller stars.", 7),
    Region("Pinwheel", 0.3842204298836765, 0.09842538008758565, 1.2e-27, 1.2e-29,
           "Deep zoom", "Curled spokes around a fine hub.", 10),
    Region("Deep crosses", 0.36636298342276435, 0.5915337732614453, 4e-14, 4e-16,
           "Deep zoom", "Four fronds meet at a point.", 5),
    Region("Deep branches", -0.3915179598266063, 0.6778883727235296, 4e-30, 4e-32,
           "Deep zoom", "A web of eight branching arms.", 10),
    Region("Deep fork", 0.0016429555471498961, 0.8224665300190914, 2e-20, 2e-22,
           "Deep zoom", "A fork at the edge of a filament.", 7),
    Region("Googol spiral", 0.45494632120659206, 0.3275915048610586, 6e-100, 6e-102,
           "Deep zoom", "Five arms spiral into the distance.", 9),
    Region("Bulb junction", -0.746, 0.098, 0.32, 0.013,
           "Valleys and spirals", "Between the two largest bulbs."),
    Region("Seahorse Valley", -0.743643887037151, 0.13182590420533, 0.09, 0.00065,
           "Valleys and spirals", "A winding shore of paired curls."),
    Region("Spiral heart", -0.7450048, 0.1130054, 0.0048, 0.00006,
           "Valleys and spirals", "Nested scrolls inside the valley."),
    Region("Spiral garden", -0.8032529432337429, 0.17804437382008656, 0.047, 0.00002,
           "Valleys and spirals", "A chain of smaller spirals."),
    Region("Northern satellite", -0.127, 0.889, 0.64, 0.028,
           "Satellites and filaments", "A crown of delicate branches."),
    Region("Northern filaments", -0.16, 1.0405, 0.16, 0.012,
           "Satellites and filaments", "Slender threads on the upper rim."),
    Region("Three rivers", -0.10109636384562216, 0.9562865108091415, 0.135, 0.001,
           "Satellites and filaments", "Three branches fan into a delta."),
    Region("Antenna island", -1.94115, 0, 0.068, 0.007,
           "Satellites and filaments", "An island on the western tip."),
)


def sample(seconds, speed=1, *, place=0, repeat=False):
    elapsed = max(0.0, seconds) * speed
    index = (place + (0 if repeat else int(elapsed // REGION_SECONDS))) % len(REGIONS)
    region = REGIONS[index]
    local = elapsed % REGION_SECONDS
    position = local / REGION_SECONDS
    span = region.start_span * (region.end_span / region.start_span) ** position
    real = region.real
    if index == 0:
        real += (-0.55 - real) * (span - region.end_span) / (region.start_span - region.end_span)
    fade = 1.0 if elapsed < REGION_SECONDS else min(1.0, local / FADE_SECONDS)
    return View(region.name, real, region.imaginary, span, fade * fade * (3 - 2 * fade),
                region.landing, index, position)


def fit_view(view, width, height):
    """Use a common vertical framing, with room for the whole set in portrait."""
    return replace(view, span=view.span * max(0.6, 9.0 * width / (16.0 * height)))


@dataclass(frozen=True)
class ReferenceOrbit:
    step: int
    fixed: complex
    linear: complex
    quadratic: complex


@lru_cache(maxsize=64)
def reference_orbit(real, imaginary, span, landing):
    """Advance the Taylor coefficients until GPU perturbation can take over."""
    centre = complex(real, imaginary)
    fixed = 0.5 - cmath.sqrt(0.25 - centre)
    orbit = linear = quadratic = 0j
    step = 0
    while step < landing or (abs(linear) < 1e-9 and step < 4095):
        quadratic = 2 * orbit * quadratic + linear * linear
        linear = 2 * orbit * linear + span
        step += 1
        # Use the known algebraic landing rather than iterating a rounded centre.
        orbit = fixed if step >= landing else orbit * orbit + centre
    return ReferenceOrbit(step, fixed, linear, quadratic)
