"""Style PyMOL scenes for publication: colours, chain palettes, ligand accents, framing and rendering.

Load it into a PyMOL session with ``run <path>/pymol_styling.py``. PyMOL embeds
Python 3.10, so the script uses only the standard library and the PyMOL API, and it
imports with no PyMOL present so that its helpers can be tested on their own.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

try:
    from pymol import CmdException
except ImportError:

    class CmdException(Exception):  # type: ignore[no-redef]  # noqa: N818  # PyMOL names its own class this way
        """Stand-in for ``pymol.CmdException`` when PyMOL is not importable."""


RGB = tuple[float, float, float]
Vec = tuple[float, float, float]

# Minimum CIELAB distance (ΔE76) between a ligand accent and anything already on screen.
ACCENT_MIN_DELTA_E = 25.0
# Largest sRGB channel value on the linear segment of the transfer curve.
_SRGB_LINEAR_KNEE = 0.04045
# Reference white of the D65 illuminant, for the XYZ to CIELAB step.
_D65_WHITE = (0.95047, 1.0, 1.08883)

_LIGHT = ("#77AADD", "#EEDD88", "#FFAABB", "#44BB99", "#EE8866", "#99DDFF", "#BBCC33", "#AAAA00")
_MUTED = ("#88CCEE", "#DDCC77", "#CC6677", "#117733", "#332288", "#AA4499", "#44AA99", "#999933", "#882255")
_OKABE_ITO = ("#56B4E9", "#E69F00", "#CC79A7", "#009E73", "#0072B2", "#D55E00", "#F0E442")
_BRIGHT = ("#AFEEEE", "#FFDB58", "#F08080", "#CF9FFF", "#87CEFA", "#A5D785", "#FFA07A", "#00CCCC")
# Bluish green first: it sits far from the grey and pastel colours the other commands put on screen.
_ACCENT_HEX = ("#009E73", "#E69F00", "#0072B2", "#D55E00", "#CC79A7", "#56B4E9", "#404040")


def hex_rgb(code: str) -> RGB:
    """Convert ``"#RRGGBB"`` to channels in 0..1.

    :param code: Hex colour with a leading ``#``.
    :returns: The red, green and blue channels.
    """
    value = code.lstrip("#")
    return (int(value[0:2], 16) / 255.0, int(value[2:4], 16) / 255.0, int(value[4:6], 16) / 255.0)


def blend_white(code: str, t: float = 0.5) -> str:
    """Blend a hex colour towards white in sRGB.

    :param code: Hex colour with a leading ``#``.
    :param t: Fraction of the way to white.
    :returns: The blended colour as ``"#RRGGBB"``, each channel rounded half up.
    """
    value = code.lstrip("#")
    channels = (int(value[i : i + 2], 16) for i in (0, 2, 4))
    # Half up, not Python's banker's rounding, so the tint table is reproducible by hand.
    blended = (math.floor(c + (255 - c) * t + 0.5) for c in channels)
    return "#" + "".join(f"{c:02X}" for c in blended)


def _build_colours() -> tuple[dict[str, RGB], dict[str, tuple[str, ...]]]:
    colours: dict[str, RGB] = {"hp_st_white": (1.0, 1.0, 1.0), "hp_st_black": (0.0, 0.0, 0.0)}
    for level in (0.25, 0.40, 0.55, 0.70, 0.80, 0.85):
        colours[f"hp_st_gray{round(level * 100)}"] = (level, level, level)
    palettes: dict[str, tuple[str, ...]] = {}
    sources = {
        "light": _LIGHT,
        "muted": _MUTED,
        "tint": tuple(blend_white(c) for c in _OKABE_ITO),
        "bright": _BRIGHT,
    }
    for key, codes in sources.items():
        names = tuple(f"hp_st_{key}_{i}" for i in range(1, len(codes) + 1))
        colours.update({n: hex_rgb(c) for n, c in zip(names, codes, strict=True)})
        palettes[key] = names
    colours.update({f"hp_st_accent_{i}": hex_rgb(c) for i, c in enumerate(_ACCENT_HEX, 1)})
    colours.update(
        {
            "hp_st_water": hex_rgb("#E0301E"),
            "hp_st_surface": hex_rgb("#E6E6E6"),
            "hp_st_yrb_y": (0.950, 0.78, 0.0),
            "hp_st_yrb_r": (1.0, 0.4, 0.4),
            "hp_st_yrb_b": (0.2, 0.5, 0.8),
            "hp_st_yrb_w": (0.95, 0.95, 0.95),
            "hp_st_asu": hex_rgb("#0072B2"),
            "hp_st_op_1": (0.733, 0.800, 0.933),
            "hp_st_op_2": (0.933, 0.867, 0.733),
            "hp_st_op_3": (0.800, 0.900, 0.800),
            "hp_st_iface_asu": hex_rgb("#7FB6DE"),
            "hp_st_iface_mate": hex_rgb("#E69F00"),
            "hp_st_ts_forming": hex_rgb("#0072B2"),
            "hp_st_ts_breaking": hex_rgb("#D55E00"),
        }
    )
    return colours, palettes


COLOURS, PALETTES = _build_colours()
ACCENTS: tuple[str, ...] = tuple(f"hp_st_accent_{i}" for i in range(1, len(_ACCENT_HEX) + 1))
_PALETTE_LABEL = "Light, Muted, Tint, Bright"


def palette_names(palette: str) -> tuple[str, ...]:
    """Return the colour names of a palette.

    :param palette: Palette name, in any case.
    :returns: The colour names in palette order.
    :raises CmdException: When the palette is unknown.
    """
    names = PALETTES.get(str(palette).strip().lower())
    if names is None:
        raise CmdException(f"palette must be one of {_PALETTE_LABEL}")
    return names


def assign_palette(chains: Sequence[str], palette: str) -> tuple[dict[str, str], list[str]]:
    """Give each chain the next palette colour, cycling when chains outnumber colours.

    :param chains: Chain identifiers in display order.
    :param palette: Palette name, in any case.
    :returns: A chain to colour-name map, and the chains that reuse an earlier chain's colour.
    :raises CmdException: When the palette is unknown.
    """
    names = palette_names(palette)
    assigned = {chain: names[i % len(names)] for i, chain in enumerate(chains)}
    repeated = [chain for i, chain in enumerate(chains) if i >= len(names)]
    return assigned, repeated


def _to_lab(rgb: RGB) -> tuple[float, float, float]:
    linear = [c / 12.92 if c <= _SRGB_LINEAR_KNEE else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    r, g, b = linear
    xyz = (
        0.4124564 * r + 0.3575761 * g + 0.1804375 * b,
        0.2126729 * r + 0.7151522 * g + 0.0721750 * b,
        0.0193339 * r + 0.1191920 * g + 0.9503041 * b,
    )

    def f(v: float) -> float:
        return v ** (1 / 3) if v > (6 / 29) ** 3 else v / (3 * (6 / 29) ** 2) + 4 / 29

    fx, fy, fz = (f(v / w) for v, w in zip(xyz, _D65_WHITE, strict=True))
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e76(a: RGB, b: RGB) -> float:
    """Return the CIELAB Euclidean distance (ΔE76) between two sRGB colours.

    :param a: First colour, channels in 0..1.
    :param b: Second colour, channels in 0..1.
    :returns: The colour difference.
    """
    return math.dist(_to_lab(a), _to_lab(b))


def choose_accent(on_screen: Sequence[RGB], taken: Collection[str]) -> str:
    """Pick the ligand accent that stands out from everything on screen.

    :param on_screen: Colours already shown by the styling commands.
    :param taken: Accent names already given to other ligands.
    :returns: The first untaken accent at least ``ACCENT_MIN_DELTA_E`` from every on-screen colour;
        else the untaken accent with the largest minimum distance; else the next accent in rotation.
    """
    free = [a for a in ACCENTS if a not in taken]
    if not free:
        return ACCENTS[len(taken) % len(ACCENTS)]
    best, best_distance = free[0], -1.0
    for accent in free:
        distance = min((delta_e76(COLOURS[accent], c) for c in on_screen), default=math.inf)
        if distance >= ACCENT_MIN_DELTA_E:
            return accent
        if distance > best_distance:
            best, best_distance = accent, distance
    return best


def define_colours(cmd: Any) -> None:  # noqa: ANN401  # the real cmd module and test stand-ins share no type
    """Define every ``hp_st_`` colour in the session.

    PyMOL's built-in names are never used because a startup script can redefine them.

    :param cmd: The ``pymol.cmd`` module, or a stand-in with ``set_color``.
    """
    for name, rgb in COLOURS.items():
        cmd.set_color(name, [float(c) for c in rgb])


def parse_flag(value: object, name: str) -> bool:
    """Read a 0/1 command argument.

    :param value: ``0``, ``1``, ``"0"`` or ``"1"``.
    :param name: Argument name, for the error message.
    :returns: The flag.
    :raises CmdException: When the value is anything else.
    """
    text = str(value).strip()
    if text not in ("0", "1"):
        raise CmdException(f"{name} must be 0 or 1, not {value!r}")
    return text == "1"


def parse_number(value: object, name: str, low: float | None = None, high: float | None = None) -> float:
    """Read a numeric command argument within optional bounds.

    :param value: A number or a string holding one.
    :param name: Argument name, for the error message.
    :param low: Smallest accepted value, if any.
    :param high: Largest accepted value, if any.
    :returns: The number.
    :raises CmdException: When the value is not a number or is out of bounds.
    """
    try:
        number = float(str(value).strip())
    except ValueError:
        raise CmdException(f"{name} must be a number, not {value!r}") from None
    if math.isnan(number) or (low is not None and number < low) or (high is not None and number > high):
        bounds = [f">= {low:g}"] if low is not None else []
        bounds += [f"<= {high:g}"] if high is not None else []
        limits = f" {' and '.join(bounds)}" if bounds else ""
        raise CmdException(f"{name} must be a number{limits}, not {value!r}")
    return number


def parse_choice(value: object, name: str, choices: Sequence[str]) -> str:
    """Read a command argument that must be one of a fixed set.

    :param value: The supplied value, matched case-insensitively.
    :param name: Argument name, for the error message.
    :param choices: Accepted values.
    :returns: The matching entry of ``choices``.
    :raises CmdException: When the value matches none of them.
    """
    text = str(value).strip().lower()
    for choice in choices:
        if choice.lower() == text:
            return choice
    raise CmdException(f"{name} must be one of {', '.join(choices)}, not {value!r}")


try:
    from pymol import cmd as _pymol_cmd
except ImportError:
    pass
else:
    define_colours(_pymol_cmd)
