"""Style PyMOL scenes for publication: colours, chain palettes, ligand accents, framing and rendering.

Load it into a PyMOL session with ``run <path>/pymol_styling.py``. PyMOL embeds
Python 3.10, so the script uses only the standard library and the PyMOL API, and it
imports with no PyMOL present so that its helpers can be tested on their own.
"""

from __future__ import annotations

import ast
import contextlib
import copy
import functools
import math
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
    from types import TracebackType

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

# Bondi van der Waals radii in angstroms, the table in pretty.py. Elements it lacks get
# ``BONDI_DEFAULT`` through ``bondi_radius``.
BONDI_RADII: dict[str, float] = {
    "H": 1.20, "C": 1.70, "N": 1.55, "O": 1.52, "F": 1.47, "P": 1.80, "S": 1.80, "Cl": 1.75, "Br": 1.85,
    "I": 1.98, "Ar": 1.88, "As": 1.85, "Cd": 1.58, "Cu": 1.40, "Ga": 1.87, "Au": 1.66, "He": 1.40, "In": 1.93,
    "Kr": 2.02, "Pb": 2.02, "Li": 1.82, "Mg": 1.73, "Hg": 1.55, "Ne": 1.54, "Ni": 1.63, "Pd": 1.63, "Pt": 1.72,
    "K": 2.75, "Se": 1.90, "Si": 2.10, "Ag": 1.72, "Na": 2.27, "Te": 2.06, "Tl": 1.96, "Sn": 2.17, "U": 1.86,
    "Xe": 2.16, "Zn": 1.39,
}  # fmt: skip
BONDI_DEFAULT = 2.00

# The colour PyMOL 3.2 gives each element it knows (H to Mt) with ``color atomic``, read in a clean
# session (``pymol -cqk``, so no startup script could redefine a colour) and rounded to 0.001. The
# script copies them because PyMOL's element colours have no names to refer to. Rows follow the
# periodic table, one period at a time.
_PYMOL_ELEMENT_RGB: dict[str, RGB] = {
    "H":  (0.900, 0.900, 0.900), "He": (0.851, 1.000, 1.000),
    "Li": (0.800, 0.502, 1.000), "Be": (0.761, 1.000, 0.000), "B":  (1.000, 0.710, 0.710), "C":  (0.200, 1.000, 0.200),
    "N":  (0.200, 0.200, 1.000), "O":  (1.000, 0.300, 0.300), "F":  (0.702, 1.000, 1.000), "Ne": (0.702, 0.890, 0.961),
    "Na": (0.671, 0.361, 0.949), "Mg": (0.541, 1.000, 0.000), "Al": (0.749, 0.651, 0.651), "Si": (0.941, 0.784, 0.627),
    "P":  (1.000, 0.502, 0.000), "S":  (0.900, 0.775, 0.250), "Cl": (0.122, 0.941, 0.122), "Ar": (0.502, 0.820, 0.890),
    "K":  (0.561, 0.251, 0.831), "Ca": (0.239, 1.000, 0.000), "Sc": (0.902, 0.902, 0.902), "Ti": (0.749, 0.761, 0.780),
    "V":  (0.651, 0.651, 0.671), "Cr": (0.541, 0.600, 0.780), "Mn": (0.612, 0.478, 0.780), "Fe": (0.878, 0.400, 0.200),
    "Co": (0.941, 0.565, 0.627), "Ni": (0.314, 0.816, 0.314), "Cu": (0.784, 0.502, 0.200), "Zn": (0.490, 0.502, 0.690),
    "Ga": (0.761, 0.561, 0.561), "Ge": (0.400, 0.561, 0.561), "As": (0.741, 0.502, 0.890), "Se": (1.000, 0.631, 0.000),
    "Br": (0.651, 0.161, 0.161), "Kr": (0.361, 0.722, 0.820),
    "Rb": (0.439, 0.180, 0.690), "Sr": (0.000, 1.000, 0.000), "Y":  (0.580, 1.000, 1.000), "Zr": (0.580, 0.878, 0.878),
    "Nb": (0.451, 0.761, 0.788), "Mo": (0.329, 0.710, 0.710), "Tc": (0.231, 0.620, 0.620), "Ru": (0.141, 0.561, 0.561),
    "Rh": (0.039, 0.490, 0.549), "Pd": (0.000, 0.412, 0.522), "Ag": (0.753, 0.753, 0.753), "Cd": (1.000, 0.851, 0.561),
    "In": (0.651, 0.459, 0.451), "Sn": (0.400, 0.502, 0.502), "Sb": (0.620, 0.388, 0.710), "Te": (0.831, 0.478, 0.000),
    "I":  (0.580, 0.000, 0.580), "Xe": (0.259, 0.620, 0.690),
    "Cs": (0.341, 0.090, 0.561), "Ba": (0.000, 0.788, 0.000), "La": (0.439, 0.831, 1.000), "Ce": (1.000, 1.000, 0.780),
    "Pr": (0.851, 1.000, 0.780), "Nd": (0.780, 1.000, 0.780), "Pm": (0.639, 1.000, 0.780), "Sm": (0.561, 1.000, 0.780),
    "Eu": (0.380, 1.000, 0.780), "Gd": (0.271, 1.000, 0.780), "Tb": (0.188, 1.000, 0.780), "Dy": (0.122, 1.000, 0.780),
    "Ho": (0.000, 1.000, 0.612), "Er": (0.000, 0.902, 0.459), "Tm": (0.000, 0.831, 0.322), "Yb": (0.000, 0.749, 0.220),
    "Lu": (0.000, 0.671, 0.141),
    "Hf": (0.302, 0.761, 1.000), "Ta": (0.302, 0.651, 1.000), "W":  (0.129, 0.580, 0.839), "Re": (0.149, 0.490, 0.671),
    "Os": (0.149, 0.400, 0.588), "Ir": (0.090, 0.329, 0.529), "Pt": (0.816, 0.816, 0.878), "Au": (1.000, 0.820, 0.137),
    "Hg": (0.722, 0.722, 0.816), "Tl": (0.651, 0.329, 0.302), "Pb": (0.341, 0.349, 0.380), "Bi": (0.620, 0.310, 0.710),
    "Po": (0.671, 0.361, 0.000), "At": (0.459, 0.310, 0.271), "Rn": (0.259, 0.510, 0.588),
    "Fr": (0.259, 0.000, 0.400), "Ra": (0.000, 0.490, 0.000), "Ac": (0.439, 0.671, 0.980), "Th": (0.000, 0.729, 1.000),
    "Pa": (0.000, 0.631, 1.000), "U":  (0.000, 0.561, 1.000), "Np": (0.000, 0.502, 1.000), "Pu": (0.000, 0.420, 1.000),
    "Am": (0.329, 0.361, 0.949), "Cm": (0.471, 0.361, 0.890), "Bk": (0.541, 0.310, 0.890), "Cf": (0.631, 0.212, 0.831),
    "Es": (0.702, 0.122, 0.831), "Fm": (0.702, 0.122, 0.729), "Md": (0.702, 0.051, 0.651), "No": (0.741, 0.051, 0.529),
    "Lr": (0.780, 0.000, 0.400),
    "Rf": (0.800, 0.000, 0.349), "Db": (0.820, 0.000, 0.310), "Sg": (0.851, 0.000, 0.271), "Bh": (0.878, 0.000, 0.220),
    "Hs": (0.902, 0.000, 0.180), "Mt": (0.922, 0.000, 0.149),
}  # fmt: skip
# The spec's colours for the common heteroatoms, which replace PyMOL's.
_FIXED_ELEMENT_HEX = {
    "O": "#E0301E",
    "N": "#3050F8",
    "S": "#FFD130",
    "P": "#FF8000",
    "F": "#90E050",
    "Cl": "#1FF01F",
    "Br": "#A62929",
    "I": "#940094",
}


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


ELEMENT_RGB: dict[str, RGB] = {
    symbol: hex_rgb(_FIXED_ELEMENT_HEX[symbol]) if symbol in _FIXED_ELEMENT_HEX else rgb
    for symbol, rgb in _PYMOL_ELEMENT_RGB.items()
}


def element_symbol(elem: str) -> str:
    """Return an element symbol in its usual case, as ``ELEMENT_RGB`` and ``BONDI_RADII`` key it.

    :param elem: An atom's ``elem``, in any case.
    :returns: The symbol, such as ``Cl``.
    """
    text = str(elem).strip()
    return text[:1].upper() + text[1:].lower()


def bondi_radius(elem: str) -> float:
    """Return an element's Bondi van der Waals radius.

    :param elem: An atom's ``elem``, in any case.
    :returns: The radius in angstroms; ``BONDI_DEFAULT`` for an element not in ``BONDI_RADII``.
    """
    return BONDI_RADII.get(element_symbol(elem), BONDI_DEFAULT)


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
    colours.update({f"hp_st_el_{symbol}": rgb for symbol, rgb in ELEMENT_RGB.items()})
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


def parse_switch(value: object, name: str) -> bool:
    """Read a 0/1 command argument.

    :param value: ``True``, ``False``, ``0``, ``1``, ``"0"`` or ``"1"``.
    :param name: Argument name, for the error message.
    :returns: The flag.
    :raises CmdException: When the value is anything else.
    """
    if isinstance(value, bool):
        return value
    text = str(value).strip()
    if text not in ("0", "1"):
        raise CmdException(f"{name} must be 0 or 1, not {value!r}")
    return text == "1"


def average_rgba(np: Any, stack: Any) -> Any:  # noqa: ANN401  # numpy is only importable inside PyMOL
    """Average blur frames with the colour of each pixel weighted by its alpha.

    A plain mean would pull the colour of an edge pixel towards the black that PyMOL stores
    under fully transparent pixels.

    :param np: The numpy module, passed in because it is only available inside PyMOL.
    :param stack: Iterable of ``(h, w, 4)`` float RGBA frames with values from 0 to 255, consumed once so
        that only one frame is alive at a time. An ``(n, h, w, 4)`` array also works.
    :returns: The ``(h, w, 4)`` uint8 image.
    :raises ValueError: When ``stack`` holds no frames.
    """
    alpha_sum = weighted = None
    count = 0
    for frame in stack:
        alpha = frame[..., 3:4]
        if alpha_sum is None:
            alpha_sum = alpha.astype(np.float64)
            weighted = frame[..., :3] * alpha
        else:
            alpha_sum += alpha
            weighted += frame[..., :3] * alpha
        count += 1
    if alpha_sum is None or weighted is None:
        raise ValueError("average_rgba needs at least one frame")
    colour = np.divide(weighted, alpha_sum, out=np.zeros_like(weighted), where=alpha_sum > 0)
    image = np.concatenate([colour, alpha_sum / count], axis=-1)
    return np.rint(image).astype(np.uint8)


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
    if not math.isfinite(number) or (low is not None and number < low) or (high is not None and number > high):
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


def _cmd() -> Any:  # noqa: ANN401
    """Return ``pymol.cmd``, imported at call time so that a stand-in installed by a test takes effect."""
    from pymol import cmd

    return cmd


# The attribute of ``cmd._pymol.session`` holding the styling record. PyMOL pickles the session
# storage into a .pse, so the record holds plain data only.
RECORD_ATTR = "hp_styling"
# Version 2 files outputs made under ``name=`` by their own key (see ``output_key``); version 1,
# written by 0.5.0, filed them under the plain command.
RECORD_VERSION = 2


def _empty_record() -> dict[str, Any]:
    return {"version": RECORD_VERSION, "baseline": {}, "objects": {}, "owned": {}, "preset": None, "accents": {}}


def read_record(cmd: Any) -> dict[str, Any]:  # noqa: ANN401
    """Return a copy of the session's styling record, or a new empty one.

    A record written by an older script gains the keys it lacks, and one from before version 2 has
    its owned entries rekeyed by ``upgrade_record_keys``. The copy can be changed freely: nothing
    reaches the session until ``write_record``.

    :param cmd: The PyMOL command module.
    :returns: The record.
    :raises CmdException: When the record was written by a newer script.
    """
    stored = getattr(cmd._pymol.session, RECORD_ATTR, None)  # noqa: SLF001  # PyMOL's session storage
    if not isinstance(stored, dict):
        return _empty_record()
    version = stored.get("version")
    if isinstance(version, int) and version > RECORD_VERSION:
        raise CmdException(
            f"the session's styling record is version {version}, newer than this script reads; update pymol_styling.py"
        )
    record = copy.deepcopy(stored)
    for key, default in _empty_record().items():
        record.setdefault(key, default)
    if not isinstance(version, int) or version < RECORD_VERSION:
        upgrade_record_keys(record)
    record["version"] = RECORD_VERSION
    return record


def write_record(cmd: Any, record: dict[str, Any]) -> None:  # noqa: ANN401
    """Store ``record`` as the session's styling record.

    :param cmd: The PyMOL command module.
    :param record: The record, plain data only.
    """
    setattr(cmd._pymol.session, RECORD_ATTR, copy.deepcopy(record))  # noqa: SLF001


def _is_empty(record: dict[str, Any]) -> bool:
    return not (record["baseline"] or record["objects"] or record["owned"])


def ensure_session(cmd: Any) -> bool:  # noqa: ANN401
    """Start an empty record when the session was reinitialized after the record was written.

    ``reinitialize`` deletes every object and every ``hp_st_`` colour but leaves
    ``cmd._pymol.session``, so a session with none of the colours defined holds a record that
    describes objects that are gone. Measured in PyMOL 3.2, it leaves no colour behind.
    Loading a .pse brings back both its colours and its record. A .pse saved by an older version
    of this script has its record but only the colours that version defined, so a session with
    some colours defined and some missing is an upgrade: the missing ones are defined and the
    record is kept, so ``style_reset`` still undoes the earlier styling.
    Once the colours are defined, later calls in the same command change nothing.

    :param cmd: The PyMOL command module.
    :returns: ``True`` when no colour was defined and the colours and an empty record were written.
        ``False`` when the record was left alone, whether or not missing colours were defined.
    """
    missing = [name for name in COLOURS if cmd.get_color_index(name) == -1]
    if not missing:
        return False
    if len(missing) < len(COLOURS):
        for name in missing:
            cmd.set_color(name, [float(c) for c in COLOURS[name]])
        return False
    define_colours(cmd)
    write_record(cmd, _empty_record())
    return True


# PyMOL setting types whose ``get_setting_tuple`` value round-trips exactly through ``cmd.set``:
# boolean, int and float. Colours and strings are kept as ``cmd.get`` text instead, because a
# colour's index need not mean the same colour in the session a saved .pse is loaded into.
_EXACT_TYPES = (1, 2, 3)
_TRIPLE_TYPE = 4
# ``cmd.space`` has no getter, so the current colour space is recognised by how it shows pure blue.
_SPACE_PROBE = "hp_st_space_probe"


def _colour_space(cmd: Any) -> str:  # noqa: ANN401
    cmd.set_color(_SPACE_PROBE, [0.0, 0.0, 1.0])
    r, g, b = cmd.get_color_tuple(_SPACE_PROBE)
    # Measured in PyMOL 3.2: rgb keeps (0, 0, 1); pymol gives (0.135, 0.135, 0.912), greyscale
    # (0.331, 0.331, 0.343) and cmyk (0.076, 0.171, 0.618).
    if max(abs(r), abs(g), abs(b - 1.0)) < 0.01:  # noqa: PLR2004
        return "rgb"
    if max(r, g, b) - min(r, g, b) < 0.05:  # noqa: PLR2004
        return "greyscale"
    if abs(r - g) < 0.01:  # noqa: PLR2004
        return "pymol"
    return "cmyk"


def _read_global(cmd: Any, name: str) -> object:  # noqa: ANN401
    if name == "space":
        return _colour_space(cmd)
    if name == "bg_color":
        return cmd.get("bg_rgb")
    kind, values = cmd.get_setting_tuple(name)
    if kind in _EXACT_TYPES:
        return values[0]
    if kind == _TRIPLE_TYPE:
        return list(values)
    return cmd.get(name)


def _write_global(cmd: Any, name: str, value: object) -> None:  # noqa: ANN401
    if name == "space":
        cmd.space(value, quiet=1)
    elif name == "bg_color":
        cmd.bg_color(value)
    elif value is None:
        # No value read means PyMOL's default, which a global unset restores.
        cmd.unset(name, quiet=1)
    else:
        cmd.set(name, value, quiet=1)


def object_own_setting(cmd: Any, name: str, obj: str) -> object | None:  # noqa: ANN401
    """Return the object's own value of a setting, or ``None`` when the object inherits it.

    :param cmd: The PyMOL command module.
    :param name: The setting name.
    :param obj: The object name.
    :returns: The object-level value, or ``None``.
    """
    from pymol import setting

    index = setting._get_index(name)  # noqa: SLF001  # PyMOL exposes no public name-to-index lookup
    for entry in cmd.get_object_settings(obj) or ():
        if entry[0] == index:
            return entry[2]  # type: ignore[no-any-return]
    return None


def _apply_object_setting(cmd: Any, name: str, obj: str, value: object) -> None:  # noqa: ANN401
    if value is None:
        cmd.unset(name, obj, quiet=1)
    else:
        cmd.set(name, value, obj, quiet=1)


# The object-level representation number of the unit cell in ``cmd.get_vis()``.
_CELL_REP = 12


def cell_shown(cmd: Any, obj: str) -> bool:  # noqa: ANN401
    """Whether the object's unit cell is shown.

    :param cmd: The PyMOL command module.
    :param obj: The object name.
    :returns: ``True`` when the cell representation is on.
    """
    return _CELL_REP in (cmd.get_vis()[obj][2] or ())


def _apply_cell(cmd: Any, obj: str, shown: bool) -> None:  # noqa: ANN401
    if shown:
        cmd.show("cell", obj)
    else:
        cmd.hide("cell", obj)


def _apply_enabled(cmd: Any, obj: str, enabled: bool) -> None:  # noqa: ANN401
    if enabled:
        cmd.enable(obj)
    else:
        cmd.disable(obj)


def _restore_bond(cmd: Any, obj: str, id1: int, id2: int, order: int) -> None:  # noqa: ANN401
    # Measured in PyMOL 3.2: ``bond`` on atoms already bonded adds a second bond, so a pair is never
    # bonded over an existing bond. A pair bonded at the recorded order alone is left (a rollback after
    # an ``unbond`` that never acted, or a reset after the user re-bonded it the same way). Any other
    # bonding of the pair is cleared with ``unbond`` first, which removes every bond between the two
    # atoms, so the recorded order is the only one left.
    first, second = f"({obj}) and id {id1}", f"({obj}) and id {id2}"
    orders = [bond.order for bond in cmd.get_model(f"({obj}) and id {id1}+{id2}").bond]
    if orders == [order]:
        return
    if orders:
        cmd.unbond(first, second)
    cmd.bond(first, second, order)


# PyMOL reports only an atom's effective value of a setting: its own if it has one, the object's or
# the global one otherwise. Two distinct values set on a scratch copy's object level move only the
# inherited reading, so equal readings are the atom's own (as ``atom_setting`` in pymol_interactions.py).
_PROBE_VALUES = (0, 1)
# Carries each atom's identity into the scratch copy, whose atoms are renumbered from 1.
_PROBE_PROP = "hp_st_probe"


def atom_own_values(cmd: Any, name: str, selection: str) -> dict[tuple[str, int], object | None]:  # noqa: ANN401
    """Return each selected atom's own value of a setting, or ``None`` where the atom inherits it.

    One scratch copy of the selection is read with two object-level values, so the user's
    object-level and global settings are never touched. The copy is deleted, and the scratch atom
    property cleared, whatever happens.

    :param cmd: The PyMOL command module.
    :param name: An atom-level setting name.
    :param selection: The atoms to read.
    :returns: ``(model, index)`` to the atom's own value, or ``None``.
    """
    sel = f"({selection})"
    keys: list[tuple[str, int]] = []
    cmd.iterate(sel, "keys.append((model, index))", space={"keys": keys})
    if not keys:
        return {}
    numbers = {key: n for n, key in enumerate(keys, 1)}
    probe = cmd.get_unused_name("_hp_st_probe")
    readings: list[dict[int, object]] = []
    try:
        cmd.alter(sel, f"p.{_PROBE_PROP} = numbers[(model, index)]", space={"numbers": numbers})
        cmd.create(probe, sel, zoom=0, quiet=1)
        for value in _PROBE_VALUES:
            cmd.set(name, value, probe, quiet=1)
            seen: dict[int, object] = {}
            cmd.iterate(probe, f"seen[p.{_PROBE_PROP}] = s.{name}", space={"seen": seen})
            readings.append(seen)
    finally:
        cmd.delete(probe)
        cmd.alter(sel, f"p.{_PROBE_PROP} = None")
    first, second = readings
    return {key: first.get(n) if first.get(n) == second.get(n) else None for key, n in numbers.items()}


# Atoms per ``index`` list in one selection, which keeps each selection string short.
_INDEX_CHUNK = 500


def _apply_atom_values(cmd: Any, name: str, values: dict[tuple[str, int], object | None]) -> None:  # noqa: ANN401
    """Give each atom its value of a setting, unsetting it where the value is ``None``."""
    groups: dict[tuple[str, str], tuple[object | None, list[int]]] = {}
    for (model, index), value in values.items():
        groups.setdefault((model, repr(value)), (value, []))[1].append(index)
    for (model, _), (value, indices) in groups.items():
        for start in range(0, len(indices), _INDEX_CHUNK):
            sel = f"({model}) and index {'+'.join(str(i) for i in indices[start : start + _INDEX_CHUNK])}"
            if value is None:
                cmd.unset(name, sel, quiet=1)
            else:
                cmd.set(name, value, sel, quiet=1)


# Settings PyMOL keeps on bonds, not atoms: ``cmd.set`` on a selection writes them on each bond
# between two selected atoms, ``s.<name>`` never shows them, and ``cmd.unset`` on the selection wipes
# the user's own bond values. They go through ``Transaction.set_bonds``.
BOND_SETTINGS = ("stick_radius", "stick_color", "stick_transparency", "valence", "line_width", "line_color")


def bond_own_values(cmd: Any, name: str, selection: str) -> dict[str, dict[tuple[int, int], object | None]]:  # noqa: ANN401
    """Return each bond's own value of a bond-level setting, or ``None`` where the bond inherits it.

    Covers the bonds whose two atoms are both selected, as ``cmd.set`` on the selection does.

    :param cmd: The PyMOL command module.
    :param name: A bond-level setting name.
    :param selection: The atoms whose bonds to read.
    :returns: Object name to ``(ID1, ID2)``, IDs ascending, to the bond's own value, or ``None``.
    """
    sel = f"({selection})"
    ids: dict[tuple[str, int], int] = {}
    cmd.iterate(sel, "ids[(model, index)] = ID", space={"ids": ids})
    values: dict[str, dict[tuple[int, int], object | None]] = {}
    for obj, bonds in cmd.get_bond(name, sel) or ():
        own = values.setdefault(obj, {})
        for index1, index2, value in bonds:
            low, high = sorted((ids[(obj, index1)], ids[(obj, index2)]))
            own[(low, high)] = value
    return values


def _apply_bond_value(cmd: Any, name: str, obj: str, bond: Sequence[Any]) -> None:  # noqa: ANN401
    """Give one bond, ``[ID1, ID2, value]``, its value of a setting, unsetting it where the value is ``None``."""
    id1, id2, value = bond
    a, b = f"({obj}) and id {id1}", f"({obj}) and id {id2}"
    if value is None:
        cmd.unset_bond(name, a, b)
    else:
        cmd.set_bond(name, value, a, b)


def _apply_each_bond_value(cmd: Any, name: str, obj: str, bonds: Iterable[Sequence[Any]]) -> list[str]:  # noqa: ANN401
    """Give each bond, ``[ID1, ID2, value]``, its value of a setting with one call per bond.

    :returns: Note lines for the bonds PyMOL refused; a refused bond does not stop the others.
    """
    notes = []
    for bond in bonds:
        try:
            _apply_bond_value(cmd, name, obj, bond)
        except CmdException as error:  # noqa: PERF203  # one bond must not stop the others
            notes.append(f"{obj}: {name} on bond {bond[0]}-{bond[1]} not restored ({error})")
    return notes


def _apply_bond_value_at_once(
    cmd: Any,  # noqa: ANN401
    name: str,
    obj: str,
    pairs: Collection[tuple[int, int]],
    value: object,
    *,
    notes: list[str],
) -> bool:
    """Give every bond in ``pairs``, ``(ID1, ID2)`` IDs ascending, one value of a setting with a single call.

    Each ``set_bond`` with atom selections costs a pass over every atom in the session, so one call
    per bond is slow on a large selection. The call reaches every bond between the pairs' atoms; a
    bond among them that is not in ``pairs`` gets its own value back afterwards.

    If the call or one of those repairs raises, every such bond is given its own value back before
    the error propagates, since the caller's fallback restores only the bonds in ``pairs``.

    :param notes: Gets a line for each bond outside ``pairs`` that could not be given its value back.
    :returns: ``False``, having changed nothing, when a bond in ``pairs`` no longer exists.
    """
    ids = sorted({atom_id for pair in pairs for atom_id in pair})
    sel = cmd.get_unused_name("_hp_st_bonds")
    try:
        for start in range(0, len(ids), _INDEX_CHUNK):
            part = f"({obj}) and id {'+'.join(str(i) for i in ids[start : start + _INDEX_CHUNK])}"
            cmd.select(sel, part if start == 0 else f"{sel} or ({part})", enable=0)
        id_of: dict[int, int] = {}
        cmd.iterate(sel, "id_of[index] = ID", space={"id_of": id_of})
        reached: dict[tuple[int, int], object | None] = {}
        for _, bonds in cmd.get_bond(name, sel) or ():
            for index1, index2, current in bonds:
                low, high = sorted((id_of[index1], id_of[index2]))
                reached[(low, high)] = current
        if not set(pairs) <= reached.keys():
            return False
        others = [(id1, id2, current) for (id1, id2), current in reached.items() if (id1, id2) not in pairs]
        try:
            if value is None:
                cmd.unset_bond(name, sel, sel)
            else:
                cmd.set_bond(name, value, sel, sel)
            for bond in others:
                _apply_bond_value(cmd, name, obj, bond)
        except Exception:
            # The call may have acted before raising, and the error may have cut the repairs short.
            notes += _apply_each_bond_value(cmd, name, obj, others)
            raise
    finally:
        cmd.delete(sel)
    return True


def _apply_bond_values(cmd: Any, name: str, obj: str, bonds: Sequence[Sequence[Any]]) -> list[str]:  # noqa: ANN401
    """Give each bond, ``[ID1, ID2, value]``, its value of a setting, with one call when the values are all equal.

    :returns: Note lines for the bonds not restored.
    """
    pairs = {(int(id1), int(id2)) for id1, id2, _ in bonds}
    notes: list[str] = []
    # repr, so that values differing only in type (1 and 1.0, as JSON may give them) go bond by bond.
    if len(bonds) > 1 and len({repr(value) for _, _, value in bonds}) == 1:
        try:
            if _apply_bond_value_at_once(cmd, name, obj, pairs, bonds[0][2], notes=notes):
                return notes
        except CmdException:
            pass  # bond by bond below, which reports each bond PyMOL refuses
    return notes + _apply_each_bond_value(cmd, name, obj, bonds)


def _clear_atom_property(cmd: Any, prop: str, keys: Collection[tuple[str, int]]) -> None:  # noqa: ANN401
    for model in dict.fromkeys(m for m, _ in keys):
        cmd.alter(f"({model})", f"p.{prop} = None if (model, index) in keys else p.{prop}", space={"keys": keys})


_ATOM_STATE = "(color, vdw, ss, reps, p.hp_st_color, p.hp_st_vdw, p.hp_st_ss, p.hp_st_reps)"
# Colour last: the other three test it to see whether the atom was saved already.
_SAVE_ATOMS = (
    "p.hp_st_vdw = vdw if p.hp_st_color is None else p.hp_st_vdw; "
    "p.hp_st_ss = ss if p.hp_st_color is None else p.hp_st_ss; "
    "p.hp_st_reps = reps if p.hp_st_color is None else p.hp_st_reps; "
    "p.hp_st_color = color if p.hp_st_color is None else p.hp_st_color"
)
_RESTORE_ATOMS = (
    "color, vdw, ss, reps = (color, vdw, ss, reps) if p.hp_st_color is None "
    "else (p.hp_st_color, p.hp_st_vdw, p.hp_st_ss, p.hp_st_reps); "
    "p.hp_st_color = p.hp_st_vdw = p.hp_st_ss = p.hp_st_reps = None"
)


def _put_atoms_back(cmd: Any, before: dict[tuple[str, int], tuple[object, ...]]) -> None:  # noqa: ANN401
    """Return atoms to a snapshot taken with ``_ATOM_STATE``, saved properties included."""
    expression = f"{_ATOM_STATE[1:-1]} = before.get((model, index)) or {_ATOM_STATE}"
    for model in dict.fromkeys(m for m, _ in before):
        cmd.alter(f"({model})", expression, space={"before": before})
        cmd.rebuild(f"({model})")


# The transaction open for each PyMOL instance, keyed by the id of its cmd, which a nested one joins.
_ACTIVE: dict[int, Transaction] = {}


class Transaction:
    """Record every change a styling command makes, and undo them all if the command fails.

    Each method records the original value before it writes. A transaction opened while another is
    open for the same ``cmd`` joins it, so a command called by another commits or rolls back with
    its caller. Only the outermost exit writes the record and runs the commit callbacks; on an
    exception it runs every undo in reverse order and re-raises.

    Example::

        with Transaction(cmd) as tx:
            tx.set_global("ambient", 0.45)
            tx.set_object("cartoon_transparency", 0.35, "1hsg")
    """

    def __init__(self, cmd: Any) -> None:  # noqa: ANN401
        """Prepare a transaction on ``cmd``; it starts when entered.

        :param cmd: The PyMOL command module.
        """
        self.cmd = cmd
        self.record: dict[str, Any] = {}
        self._root: Transaction = self
        self._undo: list[Callable[[], None]] = []
        self._commit: list[Callable[[], None]] = []
        self._checked: set[str] = set()

    def __enter__(self) -> Transaction:  # noqa: PYI034 - typing.Self needs Python 3.11
        """Open the transaction, or join the one already open for the same ``cmd``."""
        active = _ACTIVE.get(id(self.cmd))
        if active is not None:
            self._root = active
            self.record = active.record
        else:
            self.record = read_record(self.cmd)
            _ACTIVE[id(self.cmd)] = self
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        """Commit or roll back, when this is the outermost transaction.

        :raises CmdException: When an undo step fails; the message adds what failed to the
            original error, which stays chained as the cause.
        """
        if self._root is not self:
            return
        del _ACTIVE[id(self.cmd)]
        if exc is None:
            try:
                write_record(self.cmd, self.record)
            except Exception as write_error:  # noqa: BLE001  # a record that cannot be saved is a failed command
                exc = write_error
            else:
                for callback in self._commit:
                    callback()
                return
        failures: list[str] = []
        for undo in reversed(self._undo):
            try:
                undo()
            except Exception as undo_error:  # noqa: BLE001, PERF203  # every undo runs; failures are reported below
                failures.append(str(undo_error))
        if failures:
            raise CmdException(f"{exc}; undoing it failed: {'; '.join(failures)}") from exc
        if isinstance(exc, BaseException) and exc_type is None:
            raise exc

    def add_undo(self, fn: Callable[[], None]) -> None:
        """Run ``fn`` if the outermost transaction fails, after the undos registered later.

        :param fn: The undo step.
        """
        self._root._undo.append(fn)  # noqa: SLF001  # the same class

    def on_commit(self, fn: Callable[[], None]) -> None:
        """Run ``fn`` after the outermost transaction exits normally.

        :param fn: The callback.
        """
        self._root._commit.append(fn)  # noqa: SLF001

    def _object(self, obj: str) -> dict[str, Any]:
        checked = self._root._checked  # noqa: SLF001
        if obj not in checked:
            checked.add(obj)
            # A user's replacement under an owned output's name must have its own originals
            # recorded, not the stale output's, and reset must not drop them with the output's.
            notes = _drop_replaced(self.cmd, self.record, [obj])
            if notes:
                # Printed only when the command commits, so a refused command stays silent.
                self.on_commit(functools.partial(_print_lines, notes))
        entry: dict[str, Any] = self.record["objects"].setdefault(obj, {})
        entry.setdefault("settings", {})
        return entry

    def set_global(self, name: str, value: object) -> None:
        """Change a global setting, keeping its first original value in the baseline.

        ``space`` is applied with ``cmd.space`` and ``bg_color`` with ``cmd.bg_color``.

        :param name: The setting name, ``space`` or ``bg_color``.
        :param value: The new value.
        """
        cmd = self.cmd
        current = _read_global(cmd, name)
        self.record["baseline"].setdefault(name, current)
        self.add_undo(lambda: _write_global(cmd, name, current))
        _write_global(cmd, name, value)

    def _keep_object_setting(self, name: str, obj: str) -> None:
        cmd = self.cmd
        current = object_own_setting(cmd, name, obj)
        self._object(obj)["settings"].setdefault(name, current)
        self.add_undo(lambda: _apply_object_setting(cmd, name, obj, current))

    def set_object(self, name: str, value: object, obj: str) -> None:
        """Change an object-level setting, recording the object's own value once.

        :param name: The setting name.
        :param value: The new value.
        :param obj: The object name.
        """
        self._keep_object_setting(name, obj)
        self.cmd.set(name, value, obj, quiet=1)

    def unset_object(self, name: str, obj: str) -> None:
        """Remove an object-level setting, recording the object's own value once.

        :param name: The setting name.
        :param obj: The object name.
        """
        self._keep_object_setting(name, obj)
        self.cmd.unset(name, obj, quiet=1)

    def set_atoms(self, name: str, value: object, selection: str) -> None:
        """Change an atom-level setting on a selection, recording each atom's own value once.

        The original is kept in the atom property ``p.hp_st_s_<name>`` as ``repr(value)``, or ``""``
        when the atom inherited the setting, so it survives a .pse and follows ``create`` copies.

        :param name: An atom-level setting name, such as ``sphere_scale``.
        :param value: The new value.
        :param selection: The atoms to change.
        :raises CmdException: When ``name`` is a bond-level setting, which ``set_bonds`` handles.
        """
        if name in BOND_SETTINGS:
            raise CmdException(f"{name} is a bond-level setting; use set_bonds, not set_atoms")
        cmd = self.cmd
        sel = f"({selection})"
        prop = f"hp_st_s_{name}"
        own = atom_own_values(cmd, name, sel)
        fresh: list[tuple[str, int]] = []
        cmd.iterate(sel, f"fresh.append((model, index)) if p.{prop} is None else None", space={"fresh": fresh})
        for model in dict.fromkeys(m for m, _ in own):
            names = self._object(model).setdefault("atom_settings", [])
            if name not in names:
                names.append(name)
        fresh_keys = set(fresh)

        def undo() -> None:
            # Back to the values before this call, which may differ from the recorded originals.
            _apply_atom_values(cmd, name, own)
            _clear_atom_property(cmd, prop, fresh_keys)

        self.add_undo(undo)
        stamp = {key: "" if own.get(key) is None else repr(own[key]) for key in fresh}
        cmd.alter(sel, f"p.{prop} = stamp.get((model, index), p.{prop})", space={"stamp": stamp})
        cmd.set(name, value, sel, quiet=1)

    def set_bonds(self, name: str, value: object, selection: str) -> None:
        """Change a bond-level setting on the bonds between selected atoms, recording each bond's own value once.

        The originals are kept under ``objects[obj]["bond_settings"][name]`` as ``[ID1, ID2, value]``,
        IDs ascending, with ``None`` where the bond inherited the setting. Rollback and reset restore
        them with one call per object when they are all equal, and bond by bond otherwise.

        :param name: A bond-level setting name, such as ``stick_radius``.
        :param value: The new value.
        :param selection: The atoms whose bonds to change.
        """
        cmd = self.cmd
        sel = f"({selection})"
        own = bond_own_values(cmd, name, sel)
        for obj, bonds in own.items():
            kept = self._object(obj).setdefault("bond_settings", {}).setdefault(name, [])
            seen = {(id1, id2) for id1, id2, _ in kept}
            kept.extend([id1, id2, value] for (id1, id2), value in bonds.items() if (id1, id2) not in seen)

        def undo() -> None:
            # Back to the values before this call, which may differ from the recorded originals.
            notes: list[str] = []
            for obj, bonds in own.items():
                notes += _apply_bond_values(cmd, name, obj, [(*pair, before) for pair, before in bonds.items()])
            if notes:
                raise CmdException("; ".join(notes))

        self.add_undo(undo)
        cmd.set_bond(name, value, sel, sel)

    def save_atoms(self, selection: str) -> None:
        """Keep the colour, vdw, ss and representations of atoms not saved before.

        Call it before changing any of them. A rollback returns every selected atom to its state at
        this call.

        :param selection: The atoms about to change.
        """
        cmd = self.cmd
        sel = f"({selection})"
        before: dict[tuple[str, int], tuple[object, ...]] = {}
        cmd.iterate(sel, f"before[(model, index)] = {_ATOM_STATE}", space={"before": before})
        for model in dict.fromkeys(m for m, _ in before):
            self._object(model)
        self.add_undo(lambda: _put_atoms_back(cmd, before))
        cmd.alter(sel, _SAVE_ATOMS)

    def set_enabled(self, obj: str, enabled: bool) -> None:
        """Enable or disable an object or group, recording its original flag once.

        :param obj: The object or group name.
        :param enabled: The new flag.
        """
        cmd = self.cmd
        current = obj in cmd.get_names("all", enabled_only=1)
        self._object(obj).setdefault("enabled", current)
        self.add_undo(lambda: _apply_enabled(cmd, obj, current))
        _apply_enabled(cmd, obj, enabled)

    def save_cell(self, obj: str) -> bool:
        """Record whether the object's unit cell was shown, once, for reset to restore.

        :param obj: The object name.
        :returns: Whether the cell was shown before any styling command touched the object.
        """
        cmd = self.cmd
        current = cell_shown(cmd, obj)
        original = bool(self._object(obj).setdefault("cell", current))
        self.add_undo(lambda: _apply_cell(cmd, obj, current))
        return original

    def show_cell(self, obj: str) -> None:
        """Show the object's unit cell, recording whether it was shown once.

        :param obj: The object name.
        """
        self.save_cell(obj)
        self.cmd.show("cell", obj)

    def object_entry(self, obj: str) -> dict[str, Any]:
        """Return the record entry of ``obj``, creating it, for data a command keeps about the object.

        :param obj: The object name.
        :returns: The entry, changed in place.
        """
        return self._object(obj)

    def record_bond(self, obj: str, id1: int, id2: int, order: int) -> None:
        """Record a bond the caller is about to remove, so that reset and rollback put it back.

        Only the first removal of a pair is kept as the durable record, because that is the bond
        from before styling, which reset must restore. A later removal of the same pair, such as a
        bond the user made in between, only registers an undo for this call's rollback.

        :param obj: The object holding both atoms.
        :param id1: The first atom's ``ID``.
        :param id2: The second atom's ``ID``.
        :param order: The bond order.
        """
        cmd = self.cmd
        bonds = self._object(obj).setdefault("bonds", [])
        if not any({a, b} == {int(id1), int(id2)} for a, b, _ in bonds):
            bonds.append([int(id1), int(id2), int(order)])
        self.add_undo(lambda: _restore_bond(cmd, obj, id1, id2, order))


def _restore_atom_setting(cmd: Any, obj: str, name: str) -> list[str]:  # noqa: ANN401
    prop = f"hp_st_s_{name}"
    recorded: dict[tuple[str, int], object] = {}
    cmd.iterate(f"({obj})", f"recorded[(model, index)] = p.{prop}", space={"recorded": recorded})
    values: dict[tuple[str, int], object | None] = {}
    unreadable = 0
    for key, text in recorded.items():
        if text is None:
            continue
        try:
            values[key] = None if text == "" else ast.literal_eval(str(text))
        except (ValueError, SyntaxError):
            unreadable += 1
    _apply_atom_values(cmd, name, values)
    cmd.alter(f"({obj})", f"p.{prop} = None")
    return [f"{obj}: {unreadable} atoms had an unreadable {name} record, left as they were"] if unreadable else []


def _restore_atoms(cmd: Any, obj: str, atom_settings: Iterable[str]) -> list[str]:  # noqa: ANN401
    """Restore a molecule's atom-level settings, colours, vdw, ss and representations from its ``p.hp_st_*`` records."""
    notes: list[str] = []
    for name in atom_settings:
        notes += _restore_atom_setting(cmd, obj, name)
    cmd.alter(f"({obj})", _RESTORE_ATOMS)
    cmd.rebuild(f"({obj})")
    return notes


_ATOM_SETTING_PREFIX = "hp_st_s_"


def copied_atom_records(cmd: Any, record: dict[str, Any]) -> dict[str, list[str]]:  # noqa: ANN401
    """Find molecules outside the record whose atoms carry ``p.hp_st_*`` records.

    ``create`` copies atom properties, so a copy of a styled object holds its source's originals
    without having an entry of its own. Owned output is left to its own deletion, and a molecule
    carrying ``p.hp_st_owner`` under another name is an output the user renamed and now owns.

    :param cmd: The PyMOL command module.
    :param record: The styling record.
    :returns: Each such object's name to the atom-level settings recorded on its atoms.
    """
    known = set(record["objects"]) | set(record["owned"])
    candidates = [obj for obj in cmd.get_names("objects") if obj not in known]
    if not candidates:
        return {}
    # One read of every atom: each separate selection costs a pass over all atoms in the session,
    # so one per object grows with the square of the session size. Only molecules hold atoms.
    held: dict[str, set[str]] = {}
    cmd.iterate("all", "held.setdefault(model, set()).update(p.all)", space={"held": held})
    found: dict[str, list[str]] = {}
    for obj in candidates:
        marks = held.get(obj, set())
        # An owned output the user renamed keeps its owner token and the records it copied from its
        # source; restoring those would undo the user's own edits to what is now their object.
        if _OWNER_PROP in marks:
            continue
        settings = sorted(k[len(_ATOM_SETTING_PREFIX) :] for k in marks if k.startswith(_ATOM_SETTING_PREFIX))
        if settings or "hp_st_color" in marks:
            found[obj] = settings
    return found


def restore_object(cmd: Any, record: dict[str, Any], obj: str) -> list[str]:  # noqa: ANN401
    """Restore everything the record holds for one object.

    Restores object-level settings, atom-level and bond-level settings, atom colours, vdw, ss and
    representations, the enabled flag, the unit cell and removed bonds, and clears the ``p.hp_st_*`` properties it
    read. The record itself is not changed.

    :param cmd: The PyMOL command module.
    :param record: The styling record.
    :param obj: The object name.
    :returns: Note lines for anything not restored.
    """
    if obj not in cmd.get_names("all"):
        return [f"{obj}: no longer exists, skipped"]
    entry = record["objects"].get(obj, {})
    notes: list[str] = []
    for name, value in entry.get("settings", {}).items():
        _apply_object_setting(cmd, name, obj, value)
    # Removed bonds first: PyMOL ignores a bond setting on a bond that does not exist, and a bond
    # styled with set_bonds may have been removed afterwards.
    for id1, id2, order in entry.get("bonds", []):
        try:
            _restore_bond(cmd, obj, id1, id2, order)
        except CmdException as error:  # noqa: PERF203  # one missing atom must not stop the other bonds
            notes.append(f"{obj}: bond {id1}-{id2} not restored ({error})")
    # A group's selection reaches its members' atoms, which their own entries restore.
    if cmd.get_type(obj) == "object:molecule":
        notes += _restore_atoms(cmd, obj, entry.get("atom_settings", []))
        for name, bonds in entry.get("bond_settings", {}).items():
            notes += _apply_bond_values(cmd, name, obj, bonds)
    if "enabled" in entry:
        _apply_enabled(cmd, obj, entry["enabled"])
    if "cell" in entry:
        _apply_cell(cmd, obj, entry["cell"])
    return notes


# The atom property holding an owned molecule's token. PyMOL keeps it through a .pse and set_name.
_OWNER_PROP = "hp_st_owner"
_TEMP_PREFIX = "_hp_st_tmp_"
_BACKUP_PREFIX = "_hp_st_bak_"
# Object types whose marker is their extent: they hold no atoms to carry a token.
_EXTENT_TYPES = ("object:map", "object:surface", "object:measurement")


def require_molecule(cmd: Any, obj: str) -> None:  # noqa: ANN401
    """Refuse a target that is not a molecule object.

    :param cmd: The PyMOL command module.
    :param obj: The target name.
    :raises CmdException: When ``obj`` does not exist or is not a molecule object.
    """
    if obj not in cmd.get_names("objects") or cmd.get_type(obj) != "object:molecule":
        raise CmdException(f"'{obj}' is not a molecule object")


def single_object(cmd: Any, selection: str, argument: str) -> str:  # noqa: ANN401
    """Return the one object holding a selection's atoms.

    :param cmd: The PyMOL command module.
    :param selection: The selection.
    :param argument: The command argument the selection came from, for the error message.
    :returns: The object name.
    :raises CmdException: When the selection matches no atoms or atoms of more than one object.
    """
    models: list[str] = []
    cmd.iterate(f"({selection})", "models.append(model)", space={"models": models})
    found = list(dict.fromkeys(models))
    if not found:
        raise CmdException(f"{argument} matches no atoms: {selection}")
    if len(found) > 1:
        raise CmdException(f"{argument} must select atoms of one object, not {len(found)}: {', '.join(found)}")
    return found[0]


def derived_name(cmd: Any, target: str, suffix: str, base: str = "") -> str:  # noqa: ANN401
    """Return the output name ``<base or target>_<suffix>``.

    :param cmd: The PyMOL command module.
    :param target: The target object name.
    :param suffix: The output's suffix, such as ``surf``.
    :param base: The ``name=`` argument, stripped, replacing the target as the base when given.
    :returns: The name.
    :raises CmdException: When PyMOL would not keep the name as it is.
    """
    # Stripped as ``output_key`` strips it, so a name and its key always share one base.
    name = f"{base.strip() or target}_{suffix}"
    if cmd.get_legal_name(name) != name:
        raise CmdException(f"'{name}' is not a legal PyMOL name; pass name=")
    return name


def output_key(command: str, target: str, base: str) -> str:
    """Return the key filing ``command``'s outputs for ``target`` made under the ``name=`` argument ``base``.

    A rerun replaces only the outputs under its own key, so outputs made under different names
    live side by side. A name that is empty or equal to the target gives the plain command, the
    key of a run without ``name=``.

    :param command: The command's own key, such as ``style_surface``.
    :param target: The target object name.
    :param base: The ``name=`` argument.
    :returns: ``command``, or ``<command>@<base>`` for a stripped base other than the target.
    """
    stripped = base.strip()
    if not stripped or stripped == target:
        return command
    return f"{command}@{stripped}"


# The output names 0.5.0 derived from a base, with every suffix a creating command used; the last
# alternative is a lattice mate's code (``_MATE_CODE``).
_LEGACY_OUTPUT = re.compile(
    r"^(?P<base>.+)_(?:surf|carve|esp_map|esp_ramp|esp_iso|vdw|ts|ts_\d+|mates|iface_asu|iface_mate|m\d{2}(?:00|01|-1){3})$"
)


def upgrade_record_keys(record: dict[str, Any]) -> None:
    """Refile the owned entries of a record from before version 2 under the keys ``output_key`` gives.

    Such a record filed outputs made under ``name=`` under the plain command, so a rerun under the
    same name would find its own output under another key and ``claim`` would refuse it. The base
    is read back from each output name; an entry whose name has no known suffix, or whose base is
    its target, keeps its key.

    :param record: The record, changed in place.
    """
    for name, entry in record["owned"].items():
        match = _LEGACY_OUTPUT.match(name)
        if match is None or match["base"] == entry["target"]:
            continue
        entry["command"] = f"{entry['command']}@{match['base']}"


def _rounded_extent(cmd: Any, name: str) -> list[list[float]]:  # noqa: ANN401
    return [[round(float(v), 2) for v in corner] for corner in cmd.get_extent(name)]


def _owner_tokens(cmd: Any, name: str) -> set[object]:  # noqa: ANN401
    tokens: set[object] = set()
    cmd.iterate(f"({name})", f"tokens.add(p.{_OWNER_PROP})", space={"tokens": tokens})
    return tokens


def owned_marker(cmd: Any, name: str) -> dict[str, Any]:  # noqa: ANN401
    """Mark a new output and return the marker that later proves it is still the same output.

    A molecule gets a fresh token written as ``p.hp_st_owner`` on every atom; a map, isosurface or
    measurement records its extent rounded to 0.01; a named selection its atom count; a group or
    ramp only its type.

    :param cmd: The PyMOL command module.
    :param name: The output name.
    :returns: The marker, plain data only.
    """
    kind = cmd.get_type(name)
    marker: dict[str, Any] = {"type": kind}
    if kind == "object:molecule":
        token = secrets.token_hex(8)
        cmd.alter(f"({name})", f"p.{_OWNER_PROP} = token", space={"token": token})
        marker["token"] = token
    elif kind in _EXTENT_TYPES:
        marker["extent"] = _rounded_extent(cmd, name)
    elif kind == "selection":
        marker["count"] = cmd.count_atoms(name)
    return marker


def is_owned(cmd: Any, record: dict[str, Any], name: str) -> bool:  # noqa: ANN401
    """Whether ``name`` is a recorded output that still exists with its recorded type and marker.

    A molecule passes when some atom carries its token and no atom carries another; atoms with no
    token, such as hydrogens ``h_add`` added later, do not count.

    :param cmd: The PyMOL command module.
    :param record: The styling record.
    :param name: The output name.
    :returns: ``True`` when every check passes.
    """
    entry = record["owned"].get(name)
    if entry is None or name not in cmd.get_names("all"):
        return False
    marker = entry["marker"]
    if cmd.get_type(name) != marker["type"]:
        return False
    if "token" in marker:
        return _owner_tokens(cmd, name) - {None, ""} == {marker["token"]}
    if "extent" in marker:
        return bool(_rounded_extent(cmd, name) == marker["extent"])
    if "count" in marker:
        return bool(cmd.count_atoms(name) == marker["count"])
    return True


def owned_by(record: dict[str, Any], name: str, target: str, command: str) -> bool:
    """Whether the owned entry for ``name`` belongs to ``command`` run on ``target``.

    The caller has already checked :func:`is_owned`.

    :param record: The styling record.
    :param name: The output name.
    :param target: The target object name.
    :param command: The key grouping one command's outputs for one target.
    :returns: ``True`` when both match.
    """
    entry = record["owned"].get(name)
    return entry is not None and entry["target"] == target and entry["command"] == command


def claim(cmd: Any, record: dict[str, Any], name: str, target: str, command: str) -> None:  # noqa: ANN401
    """Refuse to create ``name`` unless it is free or already this command's output for ``target``.

    A recorded name that no longer exists, or fails its marker check, is dropped from
    ``record["owned"]`` first, so an output the user renamed or replaced becomes theirs.

    :param cmd: The PyMOL command module.
    :param record: The styling record, changed in place.
    :param name: The output name.
    :param target: The target object name.
    :param command: The key grouping one command's outputs for one target.
    :raises CmdException: When ``name`` is a foreign object or another command's output.
    """
    owned = record["owned"]
    if name in owned and not is_owned(cmd, record, name):
        del owned[name]
    if name not in cmd.get_names("all"):
        return
    if name not in owned:
        raise CmdException(f"'{name}' exists and was not created by styling; rename it or pass name=")
    if not owned_by(record, name, target, command):
        entry = owned[name]
        raise CmdException(f"'{name}' belongs to styling of {entry['target']} ({entry['command']}); pass name=")


def _group_members(cmd: Any, group: str) -> list[str]:  # noqa: ANN401
    # As ``group_members`` in pymol_interactions.py: ``get_names`` and ``get_object_list`` expand
    # nested groups and leave out measurement objects, and the group is the last field of each entry.
    entries = cmd.get_session(group, partial=1)["names"]
    return [e[0] for e in entries if e and e[-1] == group]


def _delete_outputs(cmd: Any, names: Sequence[str]) -> None:  # noqa: ANN401
    """Delete ``names``, first moving every member of a group among them that is not in ``names`` to the top level.

    PyMOL deletes a group's members with the group, so anything the user put into an output group
    must leave it first.
    """
    doomed = set(names)
    for name in names:
        if name in cmd.get_names("all") and cmd.get_type(name) == "object:group":
            for member in _group_members(cmd, name):
                if member in doomed:
                    continue
                # PyMOL 3.2 ignores ``group <name>, <member>, action=remove``. ``ungroup`` on a group
                # acts on its members, so a nested group is raised instead and keeps its own members
                # (as ``_release_foreign_members`` in pymol_interactions.py).
                if cmd.get_type(member) == "object:group":
                    cmd.group(member, action="raise")
                else:
                    cmd.ungroup(member)
    for name in names:
        # A member is already gone when its group was deleted before it.
        if name in cmd.get_names("all"):
            cmd.delete(name)


def fresh_token(cmd: Any) -> str:  # noqa: ANN401
    """Return 8 hex digits that no existing temporary or backup name uses.

    Every name a replacement stages or sets aside carries the token, so it never builds into,
    renames onto or deletes an object it did not create (as ``_fresh_prefix`` in pymol_interactions.py).

    :param cmd: The PyMOL command module.
    :returns: The token.
    """
    names = cmd.get_names("all")
    while True:
        token = secrets.token_hex(4)
        taken = (f"{_TEMP_PREFIX}{token}_", f"{_BACKUP_PREFIX}{token}_")
        if not any(n.startswith(taken) for n in names):
            return token


def replace_outputs(
    tx: Transaction, target: str, command: str, build: Callable[[Callable[[str], str]], Mapping[str, str]]
) -> list[str]:
    """Replace one command's outputs for one target with new ones, keeping the old ones until the end.

    ``build`` receives ``temp(suffix)``, which returns a temporary name; it creates the new outputs
    under such names and returns each temporary name mapped to its final name. Every final name is
    then claimed (a foreign one aborts the call), the previous outputs of ``command`` for ``target``
    are renamed to backup names, the temporaries are renamed to their final names and recorded as
    owned. The backups are deleted only when the outermost transaction commits; if it fails, the new
    outputs are deleted, the backups renamed back and the owned list restored. A failure inside this
    call does the same at once and re-raises.

    :param tx: The open transaction.
    :param target: The target object name.
    :param command: The key grouping one command's outputs for one target, such as ``style_surface``.
    :param build: Creates the new outputs, as described above.
    :returns: The final names.
    :raises CmdException: When a final name is a foreign object or another command's output, or a
        step fails.
    """
    cmd, record = tx.cmd, tx.record
    token = fresh_token(cmd)
    before = copy.deepcopy(record["owned"])
    # Baselines dropped with the previous outputs; a failure puts them back with the owned entries.
    dropped_baselines: dict[str, Any] = {}
    temp_prefix = f"{_TEMP_PREFIX}{token}_"
    finals: list[str] = []
    backups: dict[str, str] = {}

    def temp(suffix: str) -> str:
        return temp_prefix + suffix

    def undo() -> None:
        failures: list[str] = []
        # A build may derive more names from one temporary, as symexp does from its prefix, so every
        # name carrying the fresh token goes, not only those ``temp`` returned.
        temps = [n for n in cmd.get_names("all") if n.startswith(temp_prefix)]
        for name in finals + temps:
            try:
                # One name at a time through the group-aware path, so one failure does not stop the
                # rest and an object the user put into a new group moves out instead of going with
                # it. A fellow output released from a group is deleted on its own turn.
                if name in cmd.get_names("all"):
                    _delete_outputs(cmd, [name])
            except Exception as error:  # noqa: BLE001, PERF203  # the backups must still come back
                failures.append(f"deleting {name} ({error})")
        for backup, previous in backups.items():
            try:
                if backup in cmd.get_names("all"):
                    cmd.set_name(backup, previous)
            except Exception as error:  # noqa: BLE001, PERF203  # every other backup still comes back
                failures.append(f"renaming {backup} back to {previous} ({error})")
        record["owned"].clear()
        record["owned"].update(copy.deepcopy(before))
        record["objects"].update(dropped_baselines)
        if failures:
            raise CmdException(f"replacing the output of {command} for {target} left: {'; '.join(failures)}")

    try:
        mapping = dict(build(temp))
        for final in mapping.values():
            claim(cmd, record, final, target, command)
        owned = record["owned"]
        previous = [name for name in list(owned) if owned_by(record, name, target, command)]
        for name in previous:
            # What was recorded for a previous output must never be applied to a later object of
            # that name (the user's, or the re-created output, which records its own originals).
            if name in record["objects"]:
                dropped_baselines[name] = record["objects"].pop(name)
            # An output that fails its marker check is the user's now: it is dropped, never renamed.
            if not is_owned(cmd, record, name):
                del owned[name]
                continue
            # The previous name is already legal and unique, so it serves as the backup's suffix.
            backup = f"{_BACKUP_PREFIX}{token}_{name}"
            # Each rename is registered before it is made: a set_name that renames and then raises
            # is still undone, and undo skips a name that does not exist when it did not happen.
            backups[backup] = name
            cmd.set_name(name, backup)
            del owned[name]
        for temporary, final in mapping.items():
            finals.append(final)
            cmd.set_name(temporary, final)
        for final in finals:
            owned[final] = {"target": target, "command": command, "marker": owned_marker(cmd, final)}
    except Exception as error:
        try:
            undo()
        except CmdException as undo_error:
            raise CmdException(f"{error}; {undo_error}") from error
        raise

    def drop_backups() -> None:
        try:
            _delete_outputs(cmd, list(backups))
        except Exception:  # noqa: BLE001  # the new output is in place; only report what is left
            left = [b for b in backups if b in cmd.get_names("all")]
            print(f"styling: left backup objects {', '.join(left)}")

    tx.add_undo(undo)
    tx.on_commit(drop_backups)
    return finals


def _drop_replaced(cmd: Any, record: dict[str, Any], names: Iterable[str]) -> list[str]:  # noqa: ANN401
    """Drop the owned entries among ``names`` whose object exists but fails its check, with their object entries.

    Such an object is the user's replacement under the output's name, so what was recorded for the
    output must never be applied to it.

    :returns: Note lines for the dropped entries.
    """
    present = set(cmd.get_names("all"))
    notes: list[str] = []
    for name in [n for n in names if n in record["owned"] and n in present and not is_owned(cmd, record, n)]:
        del record["owned"][name]
        record["objects"].pop(name, None)
        notes.append(f"{name}: changed since styling created it, left in place")
    return notes


def delete_owned(cmd: Any, record: dict[str, Any], target: str | None) -> tuple[list[str], list[str]]:  # noqa: ANN401
    """Delete the owned outputs of ``target``, or of every target, that pass their ownership check.

    Members of an owned group that are not owned outputs move to the top level first. Entries that
    fail the check are dropped from the record and their objects left alone. The deleted outputs
    leave ``record["owned"]`` and ``record["objects"]``.

    :param cmd: The PyMOL command module.
    :param record: The styling record, changed in place.
    :param target: The target object name, or ``None`` for all.
    :returns: Note lines for the dropped entries, and the names deleted, in the order deleted.
    """
    owned = record["owned"]
    notes: list[str] = []
    doomed: list[str] = []
    for name in [n for n, e in owned.items() if target is None or e["target"] == target]:
        if is_owned(cmd, record, name):
            doomed.append(name)
            continue
        if name in cmd.get_names("all"):
            notes.append(f"{name}: changed since styling created it, left in place")
        else:
            notes.append(f"{name}: no longer exists, dropped")
        del owned[name]
    _delete_outputs(cmd, doomed)
    for name in doomed:
        del owned[name]
        record["objects"].pop(name, None)
    return notes, doomed


def _print_lines(lines: Iterable[str]) -> None:
    for line in lines:
        print(line)


def style_reset(quiet: str = "0") -> None:
    """Undo every styling change recorded in the session and empty the record.

    Restores the baseline global settings, colour space and background, then every recorded object,
    and deletes the outputs styling created that still pass their ownership check.
    Copies made with ``create`` from styled objects get their atoms restored from the records they
    carry, so a later styling command does not take those inherited records as its own originals.
    Notes about objects that could not be restored or deleted are always printed.

    :param quiet: ``1`` to skip the summary line and the lists of restored and deleted objects.
    :raises CmdException: When ``quiet`` is not 0 or 1, or the record is from a newer script.
    """
    cmd = _cmd()
    ensure_session(cmd)
    silent = parse_switch(quiet, "quiet")
    record = read_record(cmd)
    copies = copied_atom_records(cmd, record)
    if _is_empty(record) and not copies:
        if not silent:
            print("style_reset: nothing recorded")
        return
    for name, value in record["baseline"].items():
        _write_global(cmd, name, value)
    present = set(cmd.get_names("all"))
    notes = _drop_replaced(cmd, record, list(record["owned"]))
    for obj in record["objects"]:
        notes += restore_object(cmd, record, obj)
    for obj, atom_settings in copies.items():
        notes += _restore_atoms(cmd, obj, atom_settings)
    # After the restores, so that an output a later command styled is restored before it goes,
    # rather than reported as missing.
    delete_notes, deleted = delete_owned(cmd, record, None)
    notes += delete_notes
    write_record(cmd, _empty_record())
    _print_lines(notes)
    if not silent:
        # The deleted outputs have left ``record["objects"]``, so this lists only what was restored.
        restored = [obj for obj in record["objects"] if obj in present]
        restored += [obj for obj in copies if obj not in restored]
        print(f"style_reset: restored {len(record['baseline'])} global settings and {len(restored)} objects")
        if restored:
            print(f"restored: {', '.join(restored)}")
        if deleted:
            print(f"deleted: {', '.join(deleted)}")


def style_clear(obj: str, quiet: str = "0") -> None:
    """Undo the styling changes recorded for one object, delete the outputs made from it, and drop both from the record.

    :param obj: The object name.
    :param quiet: ``1`` to skip the summary line and the list of deleted outputs.
    :raises CmdException: When ``quiet`` is not 0 or 1, or the record is from a newer script.
    """
    cmd = _cmd()
    ensure_session(cmd)
    silent = parse_switch(quiet, "quiet")
    name = str(obj).strip()
    record = read_record(cmd)
    has_outputs = any(entry["target"] == name for entry in record["owned"].values())
    if name not in record["objects"] and not has_outputs:
        if not silent:
            print(f"style_clear: nothing recorded for {name}")
        return
    present = name in cmd.get_names("all")
    was_owned = name in record["owned"]
    outputs = [n for n, entry in record["owned"].items() if entry["target"] == name]
    notes = _drop_replaced(cmd, record, [name, *outputs])
    # A replaced output is the user's object now, and nothing was restored on it.
    present = present and not (was_owned and name not in record["owned"])
    had_record = name in record["objects"]
    notes += restore_object(cmd, record, name) if had_record else []
    record["objects"].pop(name, None)
    delete_notes, deleted = delete_owned(cmd, record, name)
    notes += delete_notes
    _drop_accents(record, name, outputs)
    write_record(cmd, record)
    _print_lines(notes)
    if not silent:
        if present and had_record:
            print(f"style_clear: restored {name}")
        if deleted:
            print(f"deleted: {', '.join(deleted)}")


# Camera geometry. Camera coordinates are ``(p - o) @ R`` with ``o = view[12:15]`` and ``R`` read
# row-major from ``view[0:9]``, so ``c_j = sum_i (p - o)_i * view[3 * i + j]``. Larger z is nearer the camera.

# Screen-space rotations tried by ``best_rotation``.
FRAME_X_STEPS = tuple(range(0, 360, 15))
FRAME_Y_STEPS = (-30, -15, 0, 15, 30)
# In site mode the front plane removes foreground the framing search does not score. Where it cuts a
# cartoon, the cut faces show ``ray_interior_color``, which every scene preset sets to a light grey.
SITE_FRONT_CLIP = 3.0
SITE_REAR_CLIP = 12.0
# A carve has already removed the foreground of a carved surface, and the 3 A plane sliced the
# surface's near lip into a grey band over the pocket, so the front plane moves this far in front
# of the carved surface's nearest point instead, when that is nearer the camera.
CARVED_FRONT_CLEARANCE = 1.0
# style_frame's default image size, at which style_complex frames and so measures the ligand's coverage.
FRAME_WIDTH = 900
FRAME_HEIGHT = 640
FIT_CLIP_MARGIN = 5.0
FIT_MIN_HALF_EXTENT = 2.0


def to_camera(view: Sequence[float], point: Vec) -> Vec:
    """Express a model-space point in camera space for a PyMOL view.

    :param view: The 18-number view from ``cmd.get_view``.
    :param point: A model-space point.
    :returns: The point in camera space, with the origin of rotation at 0.
    """
    d = [point[i] - view[12 + i] for i in range(3)]
    c = [sum(d[i] * view[3 * i + j] for i in range(3)) for j in range(3)]
    return (c[0], c[1], c[2])


def camera_to_model(view: Sequence[float], c: Vec) -> Vec:
    """Invert :func:`to_camera`.

    :param view: The 18-number view from ``cmd.get_view``.
    :param c: A camera-space point.
    :returns: The model-space point.
    """
    d = [sum(c[j] * view[3 * i + j] for j in range(3)) for i in range(3)]
    return (view[12] + d[0], view[13] + d[1], view[14] + d[2])


def rotate_xy(points: Sequence[Vec], x_deg: float, y_deg: float) -> list[Vec]:
    """Rotate camera-space points about the camera x axis, then about the camera y axis.

    The convention is that of ``cmd.turn``: a right-handed rotation of the scene, so about x
    ``y' = y cos - z sin`` and ``z' = y sin + z cos``, and about y ``x' = x cos + z sin`` and
    ``z' = -x sin + z cos``.

    :param points: Camera-space points.
    :param x_deg: Rotation about x in degrees.
    :param y_deg: Rotation about y in degrees.
    :returns: The rotated points.
    """
    ax, ay = math.radians(x_deg), math.radians(y_deg)
    cx, sx, cy, sy = math.cos(ax), math.sin(ax), math.cos(ay), math.sin(ay)
    rotated: list[Vec] = []
    for x, y, z in points:
        y1, z1 = y * cx - z * sx, y * sx + z * cx
        rotated.append((x * cy + z1 * sy, y1, -x * sy + z1 * cy))
    return rotated


def in_image(view: Sequence[float], c: Vec, fov_deg: float, aspect: float, *, ortho: bool = False) -> bool:
    """Tell whether a camera-space point lies in front of the camera and projects inside the image.

    :param view: The 18-number view the point was computed with.
    :param c: A camera-space point, from :func:`to_camera`.
    :param fov_deg: Vertical field of view in degrees.
    :param aspect: Image width divided by height.
    :param ortho: ``True`` for PyMOL's ``orthoscopic`` camera, whose image is as tall at every depth
        as the perspective image at the origin of rotation.
    :returns: ``True`` when the projection of the point falls within the image.
    """
    # The camera sits view[9:12] from the origin of rotation and looks down -z.
    depth = -(c[2] + view[11])
    if depth <= 0:
        return False
    half_height = (abs(view[11]) if ortho else depth) * math.tan(math.radians(fov_deg) / 2.0)
    return abs(c[0] + view[9]) <= half_height * aspect and abs(c[1] + view[10]) <= half_height


def kept_by_view(view: Sequence[float], c: Vec, fov_deg: float, aspect: float, *, ortho: bool = False) -> bool:
    """Tell whether a camera-space point is drawn: inside the image and between the clip planes.

    :param view: The 18-number view the point was computed with.
    :param c: A camera-space point, from :func:`to_camera`.
    :param fov_deg: Vertical field of view in degrees.
    :param aspect: Image width divided by height.
    :param ortho: ``True`` for PyMOL's ``orthoscopic`` camera.
    :returns: ``True`` when neither the image border nor a clip plane removes the point.
    """
    depth = -(c[2] + view[11])
    return in_image(view, c, fov_deg, aspect, ortho=ortho) and view[15] <= depth <= view[16]


def to_focal_plane(view: Sequence[float], c: Vec, *, ortho: bool = False) -> Vec:
    """Move a camera-space point along its line of sight onto the plane through the origin of rotation.

    Points that share a screen position then share x and y, so on-screen distances read in angstroms
    at the origin's depth. The depth z is kept, for nearer-the-camera tests.

    :param view: The 18-number view the point was computed with.
    :param c: A camera-space point, from :func:`to_camera`.
    :param ortho: ``True`` for PyMOL's ``orthoscopic`` camera, whose lines of sight are parallel.
    :returns: The projected point.
    """
    depth = -(c[2] + view[11])
    # A point at or behind the camera has no projection, and lies behind every point drawn, so
    # leaving it in place cannot make it covered.
    if ortho or depth <= 0:
        return c
    scale = abs(view[11]) / depth
    return ((c[0] + view[9]) * scale - view[9], (c[1] + view[10]) * scale - view[10], c[2])


def covered_fraction(focus: Sequence[Vec], context: Sequence[Vec], radius: float = 1.5) -> float:
    """Return the share of focus points hidden behind a context point on screen.

    :param focus: Camera-space focus points.
    :param context: Camera-space context points.
    :param radius: On-screen distance in angstroms within which a context point covers a focus point.
    :returns: A fraction from 0 to 1; 0 when there are no focus points.
    """
    if not focus:
        return 0.0
    limit = radius * radius
    covered = sum(
        any((cx - fx) ** 2 + (cy - fy) ** 2 <= limit and cz > fz for cx, cy, cz in context) for fx, fy, fz in focus
    )
    return covered / len(focus)


def view_score(focus: Sequence[Vec], context: Sequence[Vec]) -> float:
    """Score a view: the focus's projected box area times the uncovered share, squared.

    :param focus: Camera-space focus points.
    :param context: Camera-space context points.
    :returns: The score; higher is better.
    """
    if not focus:
        return 0.0
    xs = [p[0] for p in focus]
    ys = [p[1] for p in focus]
    # Plain area: any padding would rank thin edge-on projections above larger compact ones.
    area = (max(xs) - min(xs)) * (max(ys) - min(ys))
    return area * (1.0 - covered_fraction(focus, context)) ** 2


def best_rotation(focus: Sequence[Vec], context: Sequence[Vec]) -> tuple[float, float, float]:
    """Search screen rotations for the clearest view of the focus.

    :param focus: Camera-space focus points.
    :param context: Camera-space context points.
    :returns: ``(x_deg, y_deg, covered)`` of the best-scoring rotation; ties keep the first found.
    """
    best = (0.0, 0.0, covered_fraction(focus, context))
    best_score = -1.0
    for x_deg in FRAME_X_STEPS:
        for y_deg in FRAME_Y_STEPS:
            f = rotate_xy(focus, x_deg, y_deg)
            c = rotate_xy(context, x_deg, y_deg)
            score = view_score(f, c)
            if score > best_score:
                best_score = score
                best = (float(x_deg), float(y_deg), covered_fraction(f, c))
    return best


def fit_distance(  # noqa: PLR0917  # each geometric quantity reads best positional
    half_width: float, half_height: float, depth_front: float, fov_deg: float, aspect: float, margin: float
) -> float:
    """Return the camera distance at which a box fills the frame less a margin.

    :param half_width: Half the box's screen width.
    :param half_height: Half the box's screen height.
    :param depth_front: How far the box's nearest face lies in front of the origin of rotation.
    :param fov_deg: Vertical field of view in degrees.
    :param aspect: Image width divided by height.
    :param margin: Fraction of the frame left empty.
    :returns: The distance from the camera to the origin of rotation.
    """
    half = max(half_height, half_width / aspect)
    return half / (1.0 - margin) / math.tan(math.radians(fov_deg) / 2.0) + depth_front


def _coords(cmd: Any, selection: str) -> list[Vec]:  # noqa: ANN401
    """Read a selection's coordinates in the current state; PyMOL answers ``None`` for none."""
    raw = cmd.get_coords(selection, state=cmd.get_state())
    if raw is None:
        return []
    rows = raw.tolist() if hasattr(raw, "tolist") else raw
    return [(float(r[0]), float(r[1]), float(r[2])) for r in rows]


def _place_camera(
    cmd: Any,  # noqa: ANN401
    points: Sequence[Vec],
    *,
    pad: float,
    clip: tuple[float, float],
    width: float,
    height: float,
    margin: float,
) -> None:
    """Centre the view on the projected box of ``points`` and set its distance and clip planes.

    :param pad: Angstroms added around the box on every side.
    :param clip: Front clip in front of the nearest point and rear clip behind the farthest, in angstroms.
    """
    view = list(cmd.get_view())
    cam = [to_camera(view, p) for p in points]
    xs, ys, zs = [p[0] for p in cam], [p[1] for p in cam], [p[2] for p in cam]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    z_near, z_far = max(zs), min(zs)
    fov = float(cmd.get("field_of_view"))
    # Floor the half-extents: a single atom or collinear selection would otherwise put the camera on the atom.
    half_width = max((max(xs) - min(xs)) / 2 + pad, FIT_MIN_HALF_EXTENT)
    half_height = max((max(ys) - min(ys)) / 2 + pad, FIT_MIN_HALF_EXTENT)
    distance = fit_distance(half_width, half_height, z_near + pad, fov, width / height, margin)
    # Only x and y are recentred: the origin keeps its depth, so the rotation centre stays put.
    view[12:15] = camera_to_model(view, (cx, cy, 0.0))
    view[9:12] = [0.0, 0.0, -distance]
    # Clip distances run from the camera, so a point at height z lies distance - z away.
    view[15] = max(distance - z_near - clip[0], 0.1)
    view[16] = distance - z_far + clip[1]
    cmd.set_view(tuple(view))


def carved_surface(cmd: Any, obj: str) -> list[tuple[str, str, float]]:  # noqa: ANN401
    """Return every carved ``style_surface`` output of ``obj``, under any key, with its carve selection and cutoff.

    The carve and cutoff are read from the surface's own ``surface_carve_selection`` and
    ``surface_carve_cutoff``, which ``style_surface`` sets, so they are what PyMOL draws.

    :param cmd: The PyMOL command module.
    :param obj: The object the surfaces were made from.
    :returns: ``(surface, carve, cutoff)`` for each surface whose carve selection is filed under the
        same key and both pass their ownership check; a surface failing either is left out.
    """
    record = read_record(cmd)
    found: list[tuple[str, str, float]] = []
    for name, entry in record["owned"].items():
        command = entry["command"]
        if not (command == "style_surface" or command.startswith("style_surface@")):
            continue
        if entry["marker"]["type"] != "object:molecule" or not owned_by(record, name, obj, command):
            continue
        if not is_owned(cmd, record, name):
            continue
        carve = object_own_setting(cmd, "surface_carve_selection", name)
        cutoff = object_own_setting(cmd, "surface_carve_cutoff", name)
        if not carve or cutoff is None:
            continue
        carve = str(carve)
        if not (owned_by(record, carve, obj, command) and is_owned(cmd, record, carve)):
            continue
        found.append((name, carve, float(cutoff)))  # type: ignore[arg-type]
    return found


def _clear_carved_surfaces(cmd: Any, focus: str) -> None:  # noqa: ANN401
    """Move the front clip plane in front of the carved surfaces of the objects holding ``focus``.

    The plane goes :data:`CARVED_FRONT_CLEARANCE` in front of the nearest atom of each surface
    within the carve cutoff of its carve, less that atom's van der Waals radius, only when this is
    nearer the camera than the plane already is.
    """
    view = list(cmd.get_view())
    distance = -view[11]
    front = view[15]
    for obj in cmd.get_object_list(f"({focus})") or ():
        for surf, carve, cutoff in carved_surface(cmd, obj):
            rows: list[tuple[float, float, float, float]] = []
            cmd.iterate_state(
                cmd.get_state(),
                f"({surf}) within {cutoff} of ({carve})",
                "rows.append((x, y, z, vdw))",
                space={"rows": rows},
            )
            for x, y, z, vdw in rows:
                # Clip distances run from the camera, so a point at height z lies distance - z away.
                near_side = distance - to_camera(view, (x, y, z))[2] - vdw
                front = min(front, near_side - CARVED_FRONT_CLEARANCE)
    if front < view[15]:
        view[15] = max(front, 0.1)
        cmd.set_view(tuple(view))


def style_fit(selection: str, width: str = "900", height: str = "640", margin: str = "0.06") -> None:
    """Fit the camera to the projected extent of a selection, keeping the view direction.

    PyMOL's ``zoom`` fits a bounding sphere and leaves wide borders around elongated systems.

    :param selection: The selection to fit.
    :param width: Image width in pixels, for the aspect ratio.
    :param height: Image height in pixels, for the aspect ratio.
    :param margin: Fraction of the frame left empty, from 0 up to but excluding 1.
    :raises CmdException: When an argument is invalid or the selection holds no atoms.
    """
    cmd = _cmd()
    ensure_session(cmd)
    w = parse_number(width, "width", 1)
    h = parse_number(height, "height", 1)
    m = parse_number(margin, "margin", 0)
    if m >= 1:
        raise CmdException(f"margin must be a number >= 0 and < 1, not {margin!r}")
    points = _coords(cmd, selection)
    if not points:
        raise CmdException(f"{selection} selects no atoms")
    _place_camera(cmd, points, pad=0.0, clip=(FIT_CLIP_MARGIN, FIT_CLIP_MARGIN), width=w, height=h, margin=m)


def style_frame(  # noqa: PLR0917  # PyMOL passes command arguments positionally
    focus: str,
    mode: str = "site",
    context: str = "",
    buffer: str = "4",
    width: str = "900",
    height: str = "640",
    quiet: str = "0",
) -> float:
    """Orient the camera for the clearest view of a selection and fit it to the image.

    In ``site`` mode the front clip plane goes 3 A in front of the focus and the rear plane 12 A behind it.
    When an object holding the focus has a carved ``style_surface`` output, the front plane goes
    1 A in front of the carved surface instead, if that is nearer the camera.

    :param focus: The selection to show.
    :param mode: ``site`` to fit the focus plus ``buffer``; ``overview`` to fit the whole object.
    :param context: Selection that may hide the focus. Empty for the polymer backbone near the focus,
        excluding the focus's own pocket.
    :param buffer: Angstroms around the focus in ``site`` mode.
    :param width: Image width in pixels, for the aspect ratio.
    :param height: Image height in pixels, for the aspect ratio.
    :param quiet: ``1`` to skip the summary line.
    :returns: The fraction of the focus covered in the chosen view.
    :raises CmdException: When an argument is invalid or the focus holds no atoms.
    """
    cmd = _cmd()
    ensure_session(cmd)
    kind = parse_choice(mode, "mode", ("site", "overview"))
    pad = parse_number(buffer, "buffer", 0)
    w = parse_number(width, "width", 1)
    h = parse_number(height, "height", 1)
    silent = parse_switch(quiet, "quiet")
    around = context.strip() or (
        "polymer and name N+CA+C+O and "
        f"(byres (polymer within 12 of ({focus}))) and not (byres (polymer within 4 of ({focus})))"
    )
    cmd.orient(focus)
    focus_points = _coords(cmd, focus)
    if not focus_points:
        raise CmdException(f"{focus} selects no atoms")
    view = list(cmd.get_view())
    x_deg, y_deg, covered = best_rotation(
        [to_camera(view, p) for p in focus_points], [to_camera(view, p) for p in _coords(cmd, around)]
    )
    cmd.turn("x", x_deg)
    cmd.turn("y", y_deg)
    if kind == "site":
        _place_camera(cmd, focus_points, pad=pad, clip=(SITE_FRONT_CLIP, SITE_REAR_CLIP), width=w, height=h, margin=0.0)
        _clear_carved_surfaces(cmd, focus)
    else:
        # Fit every object holding a focus atom, not just the first, so none is cropped.
        style_fit(f"byobj ({focus})", width, height)
    if not silent:
        print(f"style_frame: {covered * 100:.0f}% of the focus covered")
    return covered


def short_segments(residues: Sequence[tuple[str, str]], min_len: int) -> list[str]:
    """Return the residues of every helix or strand run shorter than ``min_len``.

    :param residues: ``(residue key, ss)`` in structural order.
    :param min_len: Shortest run of ``H`` or ``S`` to keep.
    :returns: The keys of the residues in the shorter runs.
    """
    short: list[str] = []
    run: list[str] = []
    code = ""
    # The trailing sentinel closes the last run.
    for key, ss in [*residues, ("", "")]:
        if ss == code:
            run.append(key)
            continue
        if code in ("H", "S") and len(run) < min_len:
            short += run
        code, run = ss, [key]
    return short


def residue_runs(cmd: Any, selection: str) -> list[list[tuple[str, str]]]:  # noqa: ANN401
    """Read the secondary structure of the polymer residues of a selection, chain by chain.

    PyMOL's atom order is the structural order, which handles insertion codes and negative residue
    numbers without sorting them.

    :param cmd: The PyMOL command module.
    :param selection: The atoms to read; only their polymer CA atoms count.
    :returns: One list per model and chain of ``(model/chain/resi, ss)``.
    """
    rows: list[tuple[str, str, str, str]] = []
    cmd.iterate(f"({selection}) and polymer and name CA", "rows.append((model, chain, resi, ss))", space={"rows": rows})
    runs: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for model, chain, resi, ss in rows:
        residues = runs.setdefault((model, chain), [])
        item = (f"{model}/{chain}/{resi}", ss)
        if not residues or residues[-1][0] != item[0]:
            residues.append(item)
    return list(runs.values())


def style_tidy_ss(selection: str, min_len: str = "4") -> int:
    """Set helices and strands shorter than ``min_len`` residues to loop, then rebuild.

    The original assignments are recorded on the atoms; ``style_clear`` restores them.

    :param selection: The atoms to tidy.
    :param min_len: Shortest helix or strand to keep, in residues.
    :returns: The number of residues changed.
    :raises CmdException: When an argument is invalid; nothing is changed.
    """
    cmd = _cmd()
    ensure_session(cmd)
    shortest = int(_whole_pixels(parse_number(min_len, "min_len", 1), "min_len"))
    if cmd.count_atoms(f"({str(selection).strip()})") == 0:
        raise CmdException(f"selection matches no atoms: {selection}")
    short = {key for run in residue_runs(cmd, selection) for key in short_segments(run, shortest)}
    if not short:
        return 0
    # Whole residues, so that every atom of a residue agrees with its CA.
    target = f"byres (({selection}) and polymer and name CA)"
    with Transaction(cmd) as tx:
        tx.save_atoms(target)
        cmd.alter(target, "ss = 'L' if f'{model}/{chain}/{resi}' in short else ss", space={"short": short})
        # Inside the transaction, so a failed rebuild puts the assignments back.
        cmd.rebuild()
    return len(short)


def outline_gain(scale: float) -> float:
    """Return the ``ray_trace_gain`` that keeps outlines a constant width in pixels.

    A power law through two measured points, 0.12 at 0.03 and 0.04 at 0.17 angstrom per pixel.

    :param scale: Angstroms per pixel at the depth of the origin of rotation.
    :returns: The gain, clamped to 0.03 to 0.15.
    """
    if scale <= 0:
        return 0.15
    return float(min(max(0.013 * scale**-0.63, 0.03), 0.15))


def loop_radius(scale: float, current: float) -> float:
    """Return the ``cartoon_loop_radius`` that keeps loops coloured at a coarse image scale.

    Outlines have a fixed width in pixels, so a loop only about 2 px wide is mostly outline.
    The radius keeps a loop at least about 3 px wide, up to 0.5 angstrom, and never goes
    below the user's own value.

    :param scale: Angstroms per pixel at the depth of the origin of rotation.
    :param current: The loop radius set before the render.
    :returns: The radius for the render.
    """
    return max(current, min(1.6 * scale, 0.5))


def image_scale(distance: float, fov_deg: float, height_px: int) -> float:
    """Return angstroms per pixel at the depth of the origin of rotation.

    :param distance: Camera distance to the origin.
    :param fov_deg: Vertical field of view in degrees.
    :param height_px: Image height in pixels.
    :returns: The scale.
    """
    return 2.0 * distance * math.tan(math.radians(fov_deg) / 2.0) / height_px


# Target sizes: width, height (``None`` keeps the window aspect) and the unit of both.
SIZES: dict[str, tuple[float, float | None, str]] = {
    "acs1": (3.33, None, "in"),
    "acs2": (7, None, "in"),
    "acs_toc": (3.25, 1.75, "in"),
    "nature1": (89, None, "mm"),
    "nature2": (183, None, "mm"),
    "cell_ga": (1200, 1200, "px"),
}
_MM_PER_INCH = 25.4


def _pixels(value: float, unit: str, dpi: float) -> float:
    if unit == "in":
        return value * dpi
    if unit == "mm":
        return value / _MM_PER_INCH * dpi
    return value


def _whole_pixels(value: float, name: str) -> float:
    """Return ``value`` if it is a whole number, else raise for argument ``name``."""
    if value != int(value):
        raise CmdException(f"{name} must be a whole number, not {value:g}")
    return value


def _dimension(text: str, name: str, dpi: float) -> float:
    """Read ``600``, ``600px``, ``3.3in`` or ``89mm`` as pixels."""
    lowered = text.strip().lower()
    for unit in ("mm", "in", "px"):
        if lowered.endswith(unit):
            number = parse_number(lowered[: -len(unit)], name, 0)
            return _pixels(_whole_pixels(number, name) if unit == "px" else number, unit, dpi)
    return _whole_pixels(parse_number(lowered, name, 0), name)


def render_size(size: str, width: str, height: str, dpi: float, aspect: float) -> tuple[int, int]:
    """Work out the image size in pixels.

    :param size: A key of ``SIZES``, or empty.
    :param width: A width in px, ``in`` or ``mm``, or empty.
    :param height: A height in px, ``in`` or ``mm``, or empty.
    :param dpi: Resolution for physical sizes.
    :param aspect: Window width divided by height, for a missing dimension.
    :returns: Width and height in pixels. With nothing given, ``acs1``.
    :raises CmdException: When the size is unknown, combined with width or height, or a value is invalid.
    """
    if size.strip() and (width.strip() or height.strip()):
        raise CmdException("size cannot be combined with width or height")
    if size.strip() or not (width.strip() or height.strip()):
        name = parse_choice(size.strip() or "acs1", "size", tuple(SIZES))
        w_value, h_value, unit = SIZES[name]
        w = _pixels(w_value, unit, dpi)
        h = w / aspect if h_value is None else _pixels(h_value, unit, dpi)
    elif width.strip():
        w = _dimension(width, "width", dpi)
        h = _dimension(height, "height", dpi) if height.strip() else w / aspect
    else:
        h = _dimension(height, "height", dpi)
        w = h * aspect
    return max(1, round(w)), max(1, round(h))


def _window_aspect(cmd: Any) -> float:  # noqa: ANN401
    width, height = cmd.get_viewport()
    return float(width / height)


def _outline_override(outline: str) -> float | None:
    """Read ``outline``: ``None`` for ``auto``, else a gain from 0 to 1."""
    text = outline.strip().lower()
    if text == "auto":
        return None
    try:
        gain = float(text)
    except ValueError:
        gain = math.nan
    if not 0.0 <= gain <= 1.0:
        raise CmdException("outline must be auto or a number")
    return gain


def style_render(  # noqa: PLR0917  # PyMOL passes command arguments positionally
    out: str,
    size: str = "",
    width: str = "",
    height: str = "",
    dpi: str = "300",
    transparent: str = "0",
    outline: str = "auto",
) -> tuple[int, int]:
    """Ray-trace to a PNG file without loading it into the session.

    The settings the render needs are changed only while it runs, including a thicker
    ``cartoon_loop_radius`` at a coarse image scale (see :func:`loop_radius`).

    :param out: The output path.
    :param size: ``acs1``, ``acs2``, ``acs_toc``, ``nature1``, ``nature2`` or ``cell_ga``.
    :param width: Width in px, ``in`` or ``mm``, when ``size`` is empty.
    :param height: Height in px, ``in`` or ``mm``; empty keeps the window aspect.
    :param dpi: Resolution for physical sizes.
    :param transparent: ``1`` for a transparent background.
    :param outline: ``auto`` for a gain that follows the image scale, or a number from 0 to 1.
    :returns: The image width and height in pixels.
    :raises CmdException: When an argument is invalid; nothing is changed.
    """
    cmd = _cmd()
    ensure_session(cmd)
    resolution = parse_number(dpi, "dpi", 1)
    clear = parse_switch(transparent, "transparent")
    fixed_gain = _outline_override(outline)
    w, h = render_size(size, width, height, resolution, _window_aspect(cmd))
    scale = image_scale(abs(cmd.get_view()[11]), float(cmd.get("field_of_view")), h)
    overrides: dict[str, object] = {
        "cartoon_sampling": 14,
        "surface_quality": 1,
        "cartoon_loop_radius": loop_radius(scale, float(cmd.get("cartoon_loop_radius"))),
    }
    if clear:
        overrides["ray_opaque_background"] = 0
    if fixed_gain is not None:
        overrides["ray_trace_gain"] = fixed_gain
    # The Goodsell look depends on its preset's gain, which the scale law would replace.
    elif read_record(cmd)["preset"] not in ("goodsell", "toon"):
        overrides["ray_trace_gain"] = outline_gain(scale)
    originals: dict[str, object] = {}
    try:
        for name, value in overrides.items():
            originals[name] = _read_global(cmd, name)
            _write_global(cmd, name, value)
        cmd.png(out, width=w, height=h, dpi=resolution, ray=1)
    finally:
        for name, value in reversed(originals.items()):
            _write_global(cmd, name, value)
    return w, h


def blur_offsets(samples: int, aperture: float) -> list[tuple[float, float]]:
    """Return the camera turns, in degrees, of a Fermat spiral that fills the aperture evenly.

    :param samples: Number of frames, at least 2.
    :param aperture: Diameter of the spiral in degrees.
    :returns: One ``(x, y)`` turn per frame, the first at the centre.
    """
    offsets = []
    for i in range(samples):
        theta = i * math.pi * 110 / 144
        radius = 0.5 * aperture * math.sqrt(i / (samples - 1))
        offsets.append((radius * math.cos(theta), radius * math.sin(theta)))
    return offsets


def style_blur(  # noqa: PLR0917  # PyMOL passes command arguments positionally
    out: str,
    focus: str = "",
    aperture: str = "2.5",
    samples: str = "24",
    budget: str = "300",
    preview: str = "0",
    width: str = "",
    height: str = "",
) -> str:
    """Write a focal-blur image: frames from a spiral of camera turns about the focus, averaged.

    The image is never loaded into the session, and the view and light are restored.

    :param out: The output path.
    :param focus: Selection whose centre stays sharp; empty keeps the rotation origin.
    :param aperture: Diameter of the camera spiral in degrees.
    :param samples: Number of frames, at least 2.
    :param budget: Seconds the render may take, estimated from the first frame.
    :param preview: ``1`` for frames without ray-tracing.
    :param width: Image width in pixels; empty takes the window.
    :param height: Image height in pixels; empty takes the window.
    :returns: The output path.
    :raises CmdException: When an argument is invalid or the estimate exceeds the budget.
    """
    cmd = _cmd()
    ensure_session(cmd)
    count = int(_whole_pixels(parse_number(samples, "samples", 2), "samples"))
    spread = parse_number(aperture, "aperture", 0)
    limit = parse_number(budget, "budget", 0)
    draft = parse_switch(preview, "preview")
    window_w, window_h = cmd.get_viewport()
    w = int(_whole_pixels(parse_number(width, "width", 1), "width")) if width.strip() else window_w
    h = int(_whole_pixels(parse_number(height, "height", 1), "height")) if height.strip() else window_h
    original = tuple(cmd.get_view())
    light = _read_global(cmd, "light")
    folder = tempfile.mkdtemp(prefix="style_blur_")
    try:
        if focus.strip():
            cmd.origin(focus)
        # Taken after origin() so each frame turns about the focus; ``original`` returns the user's camera last.
        per_frame = tuple(cmd.get_view())
        frames = []
        for i, (x_deg, y_deg) in enumerate(blur_offsets(count, spread)):
            frame = str(Path(folder) / f"frame{i:03d}.png")
            started = time.monotonic()
            cmd.turn("x", x_deg)
            cmd.turn("y", y_deg)
            cmd.png(frame, width=w, height=h, ray=0 if draft else 1)
            cmd.set_view(per_frame)
            frames.append(frame)
            if i == 0:
                estimate = (time.monotonic() - started) * count
                if estimate > limit:
                    raise CmdException(f"style_blur: estimated {estimate:.0f} s exceeds budget={limit:g}")
        # Both ship with PyMOL but not with the test environment, so they load only once frames exist.
        import numpy as np
        from PIL import Image

        def load_frames() -> Iterator[Any]:
            for frame in frames:
                with Image.open(frame) as image:
                    yield np.asarray(image.convert("RGBA"), dtype=np.float32)

        Image.fromarray(average_rgba(np, load_frames())).save(out)
    finally:
        cmd.set_view(original)
        _write_global(cmd, "light", light)
        shutil.rmtree(folder, ignore_errors=True)
    return out


# Scene presets. Every preset writes every key, so the outcome never depends on the preset applied
# before it. Columns: publication, goodsell, toon, rubber, xray.
_PRESET_NAMES = ("publication", "goodsell", "toon", "rubber", "xray")
_PRESET_ROWS: tuple[tuple[str, tuple[object, object, object, object, object]], ...] = (
    ("space", ("rgb",) * 5),
    ("bg_color", ("hp_st_white",) * 5),
    ("ray_opaque_background", (1,) * 5),
    ("ray_trace_mode", (1, 1, 3, 1, 1)),
    ("ray_trace_color", ("hp_st_black",) * 5),
    ("ray_trace_gain", (0.06, 0.1, 0.1, 0.06, 0.06)),
    ("ambient", (0.45, 1.0, 1.0, 0.8, 0.45)),
    ("direct", (0.5, 0, 0, 0.2, 0.5)),
    ("specular", (0.2, 0, 0, 0, 0.2)),
    ("shininess", (30,) * 5),
    ("reflect", (0.45, 0, 0, 0.45, 1)),
    ("light_count", (2, 2, 2, 2, 1)),
    ("ray_shadows", (0,) * 5),
    ("depth_cue", (1, 0, 0, 1, 1)),
    ("fog_start", (0.45,) * 5),
    ("antialias", (2,) * 5),
    ("ray_trace_disco_factor", (0.05, 1, 1, 0.05, 0.05)),
    ("ray_trace_depth_factor", (0.1, 1, 1, 0.1, 0.1)),
    ("cartoon_discrete_colors", (1,) * 5),
    ("cartoon_fancy_helices", (1,) * 5),
    ("transparency", (0,) * 5),
    ("valence", (1,) * 5),
    # The faces a clip plane cuts through a cartoon, black by default.
    ("ray_interior_color", ("hp_st_gray70",) * 5),
)
PRESETS: dict[str, dict[str, object]] = {
    name: {key: values[column] for key, values in _PRESET_ROWS} for column, name in enumerate(_PRESET_NAMES)
}
_PRESET_LABEL = ", ".join(_PRESET_NAMES)


def preset_settings(preset: str, ortho: bool, fov: float) -> dict[str, object]:
    """Return every setting a preset writes, with the projection settings.

    :param preset: A key of ``PRESETS``.
    :param ortho: Whether to use an orthographic projection.
    :param fov: Field of view in degrees.
    :returns: The preset's 23 keys plus ``orthoscopic`` and ``field_of_view``.
    """
    return {**PRESETS[preset], "orthoscopic": 1 if ortho else 0, "field_of_view": fov}


def note_on_screen(record: dict[str, Any], names: Iterable[str], owner: str) -> None:
    """Record the colours a command put on screen for one object, so that ligand accents are chosen against them.

    Keeping them per owner lets a later styling of the same object replace its colours, and lets
    ``style_clear`` drop them.

    :param record: The styling record, as held by a transaction.
    :param names: ``hp_st_`` colour names; they replace the owner's earlier ones.
    :param owner: The object, or output object, that shows the colours.
    """
    record["accents"].setdefault("on_screen", {})[owner] = list(dict.fromkeys(names))


def ligand_key(cmd: Any, selection: str) -> tuple[str, list[str]]:  # noqa: ANN401
    """Identify a ligand by its atoms.

    :param cmd: The PyMOL command module.
    :param selection: The ligand selection.
    :returns: The sorted ``cmd.index`` atoms as a string, and the sorted names of the objects they lie in.
    """
    atoms = sorted(cmd.index(selection))
    return str(atoms), sorted({obj for obj, _ in atoms})


def _drop_accents(record: dict[str, Any], target: str, outputs: Collection[str]) -> None:
    """Forget the on-screen colours of ``target`` and its outputs, and the accents of ligands lying in ``target``."""
    on_screen = record["accents"].get("on_screen", {})
    for owner in (target, *outputs):
        on_screen.pop(owner, None)
    taken = record["accents"].get("taken", {})
    for key in [k for k, v in taken.items() if target in v["objects"]]:
        del taken[key]


def style_scene(preset: str = "publication", ortho: str = "0", fov: str = "20", quiet: str = "0") -> None:
    """Set the global look: colour space, background, lighting, ray-tracing and projection.

    :param preset: ``publication``, ``goodsell``, ``toon``, ``rubber`` or ``xray``.
    :param ortho: ``1`` for an orthographic projection.
    :param fov: Field of view in degrees; ``ortho`` and ``fov`` are written on every call.
    :param quiet: ``1`` to skip the summary line.
    :raises CmdException: When an argument is invalid; nothing is changed.
    """
    cmd = _cmd()
    ensure_session(cmd)
    name = parse_choice(preset, "preset", _PRESET_NAMES)
    use_ortho = parse_switch(ortho, "ortho")
    angle = parse_number(fov, "fov", 1, 179)
    silent = parse_switch(quiet, "quiet")
    define_colours(cmd)
    with Transaction(cmd) as tx:
        for key, value in preset_settings(name, use_ortho, angle).items():
            tx.set_global(key, value)
        tx.record["preset"] = name
    if not silent:
        print(f"style_scene: applied {name}")


def _chain_selection(obj: str, chain: str) -> str:
    # An empty chain identifier needs quotes to parse as a chain test at all.
    return f"({obj}) and chain {chain or chr(34) * 2}"


def style_chains(obj: str, palette: str = "Light", quiet: str = "0") -> dict[str, str]:
    """Colour each chain's carbons, cartoon and surface with the next palette colour.

    :param obj: A molecule object.
    :param palette: ``Light``, ``Muted``, ``Tint`` or ``Bright``.
    :param quiet: ``1`` to skip the summary line.
    :returns: A chain to colour-name map.
    :raises CmdException: When ``obj`` is not a molecule or an argument is invalid; nothing is changed.
    """
    cmd = _cmd()
    ensure_session(cmd)
    target = str(obj).strip()
    require_molecule(cmd, target)
    palette_names(palette)
    silent = parse_switch(quiet, "quiet")
    chains = list(cmd.get_chains(f"({target})"))
    if not chains:
        raise CmdException(f"obj matches no atoms: {target}")
    colours, repeated = assign_palette(chains, palette)
    with Transaction(cmd) as tx:
        for chain, name in colours.items():
            chain_sel = _chain_selection(target, chain)
            tx.save_atoms(chain_sel)
            cmd.color(name, f"{chain_sel} and elem C")
            tx.set_atoms("cartoon_color", name, chain_sel)
            tx.set_atoms("surface_color", name, chain_sel)
        note_on_screen(tx.record, colours.values(), target)
    if repeated and not silent:
        print(f"style_chains: palette repeats for chains {', '.join(repeated)}")
    if not silent:
        # The MCP ``do`` tool returns printed output only, so the colours go in the summary.
        empty = '""'
        listing = ", ".join(f"{chain or empty} {name}" for chain, name in colours.items())
        print(f"style_chains: coloured {len(colours)} chains of {target}: {listing}")
    return colours


def style_ligand(selection: str, accent: str = "", radius: str = "0.22", quiet: str = "0") -> str:
    """Colour a ligand's carbons with an accent that stands out from everything on screen.

    :param selection: The ligand atoms.
    :param accent: An accent name, ``hp_st_accent_1`` and so on; empty to choose one.
    :param radius: Stick radius in angstroms.
    :param quiet: ``1`` to skip the summary line.
    :returns: The accent used.
    :raises CmdException: When an argument is invalid or the selection holds no atoms; nothing is changed.
    """
    cmd = _cmd()
    ensure_session(cmd)
    sel = f"({str(selection).strip()})"
    chosen = parse_choice(accent, "accent", ACCENTS) if str(accent).strip() else ""
    r = parse_number(radius, "radius")
    if r <= 0:
        raise CmdException(f"radius must be a number > 0, not {radius!r}")
    silent = parse_switch(quiet, "quiet")
    if cmd.count_atoms(sel) == 0:
        raise CmdException(f"selection matches no atoms: {selection}")
    with Transaction(cmd) as tx:
        key, objects = ligand_key(cmd, sel)
        shown = {n for names in tx.record["accents"].setdefault("on_screen", {}).values() for n in names}
        taken: dict[str, Any] = tx.record["accents"].setdefault("taken", {})
        # The same atoms styled again keep their accent: only the other ligands' accents are excluded.
        others = {v["accent"] for k, v in taken.items() if k != key}
        name = chosen or choose_accent([COLOURS[n] for n in shown], others)
        taken[key] = {"accent": name, "objects": objects}
        tx.save_atoms(sel)
        cmd.color(name, f"{sel} and elem C")
        tx.set_bonds("stick_radius", r, sel)
    if not silent:
        print(f"style_ligand: {name}")
    return name


# The spec's trigger for a transparent cartoon in ``style_complex``.
AUTO_COVERED_LIMIT = 0.30


def auto_transparency(covered: float) -> float:
    """Choose the cartoon transparency from how much of the ligand the view leaves covered.

    :param covered: The covered fraction of the ligand, from :func:`ligand_coverage`.
    :returns: 0.35 when more than 30% is covered, else 0.0.
    """
    return 0.35 if covered > AUTO_COVERED_LIMIT else 0.0


def ligand_coverage(cmd: Any, ligand: str) -> float:  # noqa: ANN401
    """Return the share of ligand atoms that the protein backbone covers in the current view.

    A ligand atom is covered when a backbone atom (``N``, ``CA``, ``C`` or ``O`` of the protein in the
    ligand's object, pocket residues included, as the cartoon draws them) lies within 1.5 A of it on
    screen and nearer the camera. Screen distances are measured at the depth of the origin of
    rotation, under the perspective or ``orthoscopic`` camera the session uses. Only backbone atoms
    the view keeps count: inside the image and between the clip planes. Unlike ``style_frame``'s
    context this includes the pocket, as a transparent cartoon only helps where cartoon covers the
    ligand.

    The image is taken at ``style_frame``'s default size, 900 x 640, the size at which
    ``style_complex`` frames, not at the viewport's aspect.

    :param cmd: The PyMOL command module.
    :param ligand: The ligand selection.
    :returns: A fraction from 0 to 1; 0 when the ligand holds no atoms.
    """
    view = list(cmd.get_view())
    fov = float(cmd.get("field_of_view"))
    # PyMOL answers "on" or "off" for a boolean setting.
    ortho = str(cmd.get("orthoscopic")).lower() in {"on", "1"}
    aspect = FRAME_WIDTH / FRAME_HEIGHT
    backbone = f"(byobj ({ligand})) and polymer.protein and name N+CA+C+O"
    cams = (to_camera(view, p) for p in _coords(cmd, backbone))
    kept = [to_focal_plane(view, c, ortho=ortho) for c in cams if kept_by_view(view, c, fov, aspect, ortho=ortho)]
    focus = [to_focal_plane(view, to_camera(view, p), ortho=ortho) for p in _coords(cmd, f"({ligand})")]
    return covered_fraction(focus, kept)


def water_selection(lig: str, site: str) -> str:
    """Select the waters that bridge a ligand and its site.

    A water counts when its oxygen lies within 3.3 A of an N or O of each, the upper edge of the
    medium band for a water-bridge leg.

    :param lig: The ligand selection.
    :param site: The site selection.
    :returns: A selection expression.
    """
    # PyMOL 3.2 needs a selection on the left of each within, so the waters are named in both clauses.
    oxygens = "resn HOH and name O"
    return f"(({oxygens}) within 3.3 of (({lig}) and elem N+O)) and (({oxygens}) within 3.3 of (({site}) and elem N+O))"


def _parse_transparency(value: object) -> float | None:
    """Read ``transparency``: ``None`` for ``auto``, else a number in [0, 1]."""
    text = str(value).strip()
    if text.lower() == "auto":
        return None
    try:
        number = float(text)
    except ValueError:
        number = math.nan
    if math.isnan(number) or not 0.0 <= number <= 1.0:
        raise CmdException(f"transparency must be auto or a number from 0 to 1, not {value!r}")
    return number


def _grey_cartoon(tx: Transaction, protein: str) -> None:
    """Colour a protein's carbons and cartoon the neutral grey."""
    tx.save_atoms(protein)
    tx.cmd.color("hp_st_gray85", f"({protein}) and elem C")
    tx.set_atoms("cartoon_color", "hp_st_gray85", protein)


def style_complex(  # noqa: PLR0917  # PyMOL passes command arguments positionally; one flow
    lig: str,
    site: str = "",
    chains: str = "0",
    palette: str = "Light",
    transparency: str = "auto",
    frame: str = "1",
    quiet: str = "0",
) -> dict[str, object]:
    """Style a protein-ligand complex: grey cartoon, grey pocket, accented ligand and bridging waters.

    The backbone atoms are never hidden and the hydrogens shown are never changed, so the display
    from ``using-pymol`` stays as it is.

    :param lig: The ligand selection; it must lie in one object.
    :param site: The pocket selection; empty for the protein residues within 4 A of the ligand.
    :param chains: ``1`` to colour each chain from ``palette`` instead of grey.
    :param palette: ``Light``, ``Muted``, ``Tint`` or ``Bright``, used with ``chains=1``.
    :param transparency: ``auto`` to decide from :func:`ligand_coverage` after framing (0 without
        framing), or a cartoon transparency from 0 to 1.
    :param frame: ``1`` to frame the ligand with ``style_frame``.
    :param quiet: ``1`` to skip the summary lines.
    :returns: ``accent``, ``transparency``, ``covered``, ``waters`` and ``site_residues``.
    :raises CmdException: When an argument is invalid or a selection holds no atoms; nothing is changed.
    """
    cmd = _cmd()
    ensure_session(cmd)
    ligand = str(lig).strip()
    if not ligand:
        raise CmdException("lig must not be empty")
    pocket = str(site).strip() or f"byres (polymer.protein within 4 of ({ligand})) and not ({ligand})"
    by_chain = parse_switch(chains, "chains")
    palette_names(palette)
    fixed = _parse_transparency(transparency)
    do_frame = parse_switch(frame, "frame")
    silent = parse_switch(quiet, "quiet")
    obj = single_object(cmd, ligand, "lig")
    if cmd.count_atoms(f"({pocket})") == 0:
        raise CmdException(f"site selects no atoms: {pocket}")
    residues: set[tuple[object, ...]] = set()
    cmd.iterate(f"({pocket})", "residues.add((model, segi, chain, resi, resn))", space={"residues": residues})
    covered = 0.0
    if do_frame:
        style_frame(ligand, "site", quiet="1")
        covered = ligand_coverage(cmd, ligand)
    if fixed is not None:
        chosen, reason = fixed, "set by the transparency argument"
    else:
        chosen = auto_transparency(covered)
        side = "above" if covered > AUTO_COVERED_LIMIT else "within"
        limit = f"{AUTO_COVERED_LIMIT * 100:.0f}%"
        reason = f"{covered * 100:.0f}% of the ligand covered ({side} the {limit} coverage limit)"
    waters = water_selection(ligand, pocket)
    protein = f"({obj}) and polymer.protein"
    # Every object that holds a ligand or site atom, as the bridging query is not limited to one.
    all_waters = f"resn HOH and (byobj (({ligand}) or ({pocket})))"
    with Transaction(cmd) as tx:
        if by_chain:
            cartoon = list(style_chains(obj, palette, quiet="1").values())
        else:
            _grey_cartoon(tx, protein)
            cartoon = ["hp_st_gray85"]
        note_on_screen(tx.record, [*cartoon, "hp_st_gray70", "hp_st_water"], obj)
        tx.set_object("cartoon_transparency", chosen, obj)
        tx.save_atoms(pocket)
        cmd.color("hp_st_gray70", f"({pocket}) and elem C")
        tx.set_bonds("stick_radius", 0.15, pocket)
        accent = style_ligand(ligand, quiet="1")
        for selection in (pocket, ligand):
            tx.save_atoms(selection)
            cmd.color("hp_st_white", f"({selection}) and elem H")
        # Reps are saved first so that a reset brings back the waters this hides.
        tx.save_atoms(all_waters)
        tx.save_atoms(waters)
        cmd.color("hp_st_water", f"({waters})")
        tx.set_atoms("sphere_scale", 0.25, waters)
        cmd.show("spheres", f"({waters})")
        cmd.hide("everything", f"({all_waters}) and not ({waters})")
        shown = cmd.count_atoms(f"({waters})")
    if not silent:
        print(f"style_complex: cartoon transparency {chosen:g}, {reason}")
        print(f"style_complex: accent {accent}, {shown} bridging waters, {len(residues)} site residues")
    return {
        "accent": accent,
        "transparency": chosen,
        "covered": covered,
        "waters": shown,
        "site_residues": len(residues),
    }


_YRB_RED = {("ASP", "OD1"), ("ASP", "OD2"), ("GLU", "OE1"), ("GLU", "OE2")}
_YRB_BLUE = {("LYS", "NZ"), ("ARG", "NE"), ("ARG", "NH1"), ("ARG", "NH2")}
_YRB_COLOURS = {"y": "hp_st_yrb_y", "r": "hp_st_yrb_r", "b": "hp_st_yrb_b", "w": "hp_st_yrb_w"}
# Atoms per ``color`` call, so that no selection string grows with the size of the protein.
_COLOUR_CHUNK = 500


def yrb_class(resn: str, name: str, elem: str, bonded: Collection[str]) -> str:
    """Classify an atom for YRB colouring (Hagemans et al., 2015), in the order of the rules.

    :param resn: Residue name.
    :param name: Atom name.
    :param elem: Element symbol.
    :param bonded: Element symbols of the atoms bonded to it.
    :returns: ``r`` for the acidic oxygens, ``b`` for the basic nitrogens, ``y`` for a carbon bonded
        to no nitrogen or oxygen, else ``w``.
    """
    if (resn, name) in _YRB_RED:
        return "r"
    if (resn, name) in _YRB_BLUE:
        return "b"
    if elem == "C" and not {"N", "O"} & set(bonded):
        return "y"
    return "w"


def _colour_indices(cmd: Any, obj: str, colour: str, indices: Sequence[int]) -> None:  # noqa: ANN401
    for start in range(0, len(indices), _COLOUR_CHUNK):
        chunk = "+".join(str(i) for i in indices[start : start + _COLOUR_CHUNK])
        cmd.color(colour, f"({obj}) and index {chunk}")


def _colour_yrb(cmd: Any, surf: str) -> list[str]:  # noqa: ANN401
    """Colour every atom of the surface copy by ``yrb_class`` and return the colours used."""
    polar: set[int] = set()
    cmd.iterate(f"({surf}) and elem C and neighbor (({surf}) and elem N+O)", "polar.add(index)", space={"polar": polar})
    groups: dict[str, list[int]] = {}

    def classify(index: int, resn: str, name: str, elem: str) -> None:
        # Only whether a polar neighbour exists matters to the rules, so one stands for all.
        bonded = ("N",) if index in polar else ()
        groups.setdefault(yrb_class(resn, name, elem, bonded), []).append(index)

    cmd.iterate(f"({surf})", "classify(index, resn, name, elem)", space={"classify": classify})
    for key, indices in groups.items():
        _colour_indices(cmd, surf, _YRB_COLOURS[key], indices)
    return [_YRB_COLOURS[key] for key in groups]


def style_surface(  # noqa: PLR0917  # PyMOL passes command arguments positionally
    obj: str,
    scheme: str = "yrb",
    carve: str = "",
    cutoff: str = "7",
    ao: str = "10",
    transparency: str = "0",
    cavities: str = "0",
    ligand: str = "",
    name: str = "",
) -> str:
    """Show a surface of the whole polymer on a heavy-atom copy, optionally carved around a selection.

    The copy ``<obj>_surf`` and the carve selection ``<obj>_carve`` are owned outputs, replaced by
    each call under the same ``name=``; a call under another name leaves them and adds its own. A
    carve is always a named selection, as an inline expression made the surface vanish.

    :param obj: A molecule object.
    :param scheme: ``yrb``, ``plain`` or ``chains``.
    :param carve: A selection to carve the surface around; empty for no carving.
    :param cutoff: Carve distance in angstroms.
    :param ao: Ambient occlusion scale; ``0`` turns occlusion off.
    :param transparency: Surface transparency from 0 to 1.
    :param cavities: ``1`` to show only pockets and tunnels.
    :param ligand: A ligand selection to recolour with ``style_ligand`` against the surface colours.
    :param name: A base name replacing ``obj`` in the output names.
    :returns: The surface object's name.
    :raises CmdException: When an argument is invalid or a selection holds no atoms; nothing is changed.
    """
    cmd = _cmd()
    ensure_session(cmd)
    target = str(obj).strip()
    require_molecule(cmd, target)
    kind = parse_choice(scheme, "scheme", ("yrb", "plain", "chains"))
    carve_sel = str(carve).strip()
    carve_cutoff = parse_number(cutoff, "cutoff")
    if carve_cutoff <= 0:
        raise CmdException(f"cutoff must be a number > 0, not {cutoff!r}")
    scale = parse_number(ao, "ao", low=0)
    alpha = parse_number(transparency, "transparency", 0, 1)
    pockets = parse_switch(cavities, "cavities")
    ligand_sel = str(ligand).strip()
    for argument, selection in (("carve", carve_sel), ("ligand", ligand_sel)):
        if selection and cmd.count_atoms(f"({selection})") == 0:
            raise CmdException(f"{argument} matches no atoms: {selection}")
    surf = derived_name(cmd, target, "surf", name)
    carve_name = derived_name(cmd, target, "carve", name)
    chains = list(cmd.get_chains(f"({target}) and polymer and not hydro"))

    def build(temp: Callable[[str], str]) -> dict[str, str]:
        staged = temp("surf")
        cmd.create(staged, f"({target}) and polymer and not hydro")
        cmd.hide("everything", staged)
        cmd.show("surface", staged)
        outputs = {staged: surf}
        if carve_sel:
            carved = temp("carve")
            # Not enabled: a visible selection would draw squares over the atoms.
            cmd.select(carved, f"({carve_sel})", enable=0)
            outputs[carved] = carve_name
        return outputs

    with Transaction(cmd) as tx:
        replace_outputs(tx, target, output_key("style_surface", target, name), build)
        # A copy keeps the atom-level surface colours of its source, which would override the scheme.
        cmd.unset("surface_color", f"({surf})")
        if kind == "yrb":
            used = _colour_yrb(cmd, surf)
        elif kind == "plain":
            cmd.color("hp_st_surface", f"({surf})")
            used = ["hp_st_surface"]
        else:
            colours, _ = assign_palette(chains, "Light")
            for chain, colour in colours.items():
                cmd.color(colour, _chain_selection(surf, chain))
            used = list(colours.values())
        note_on_screen(tx.record, used, surf)
        tx.set_object("two_sided_lighting", 1, surf)
        if carve_sel:
            tx.set_object("surface_carve_selection", carve_name, surf)
            tx.set_object("surface_carve_cutoff", carve_cutoff, surf)
        tx.set_global("ambient_occlusion_mode", 1 if scale > 0 else 0)
        if scale > 0:
            tx.set_global("ambient_occlusion_scale", scale)
        tx.set_object("transparency", alpha, surf)
        if pockets:
            tx.set_object("surface_cavity_mode", 1, surf)
        if ligand_sel:
            style_ligand(ligand_sel, quiet="1")
    return surf


def esp_ramp(kind: str, value_range: float) -> tuple[list[float], list[list[float]]]:
    """Return the levels and colours of an electrostatic ramp, symmetric about zero.

    Every component is a Python ``float``: PyMOL 3.2 crashes in ``ramp_new`` on integer components.

    :param kind: ``rwb`` (red, white, blue) or ``rainbow`` (red, yellow, green at zero, cyan, blue).
    :param value_range: The largest magnitude on the ramp, in the map's units.
    :returns: The levels and the matching RGB lists.
    :raises CmdException: When ``value_range`` is not above zero.
    """
    r = float(value_range)
    if not r > 0:
        raise CmdException(f"range must be a number > 0, not {value_range!r}")
    if kind == "rwb":
        levels = [-r, 0.0, r]
        colours = [list(hex_rgb("#B2182B")), [1.0, 1.0, 1.0], list(hex_rgb("#2166AB"))]
    else:
        levels = [-r, -r / 2, 0.0, r / 2, r]
        colours = [[0.85, 0.0, 0.0], [1.0, 0.85, 0.0], [0.1, 0.75, 0.2], [0.0, 0.7, 0.9], [0.0, 0.15, 0.85]]
    return levels, [[float(c) for c in rgb] for rgb in colours]


def find_tool(name: str) -> str | None:
    """Find an executable next to the running Python (PyMOL's own install), else on ``PATH``.

    :param name: The executable's name.
    :returns: Its path, or ``None``.
    """
    beside = Path(sys.executable).parent / name
    if beside.is_file() and os.access(beside, os.X_OK):
        return str(beside)
    return shutil.which(name)


def _tail(text: str, lines: int = 20) -> str:
    return "\n".join(text.strip().splitlines()[-lines:])


# How long a stopped tool's pipes are read for, in case a process outside its group still holds them.
_DRAIN_SECONDS = 5.0


def _text(data: str | bytes | None) -> str:
    return data.decode(errors="replace") if isinstance(data, bytes) else data or ""


def _stop_tool(name: str, proc: subprocess.Popen[str]) -> tuple[str, str]:
    """Kill a tool with every process it started, then return all it wrote to its pipes.

    A tool or group that has exited already counts as stopped, so neither kill raises: the drain and
    the caller's error with the output tail must follow. A descendant that left the session with
    ``setsid`` is out of reach; the drain gives up on the pipes it holds after ``_DRAIN_SECONDS``.
    A tool that cannot be reaped within ``_DRAIN_SECONDS`` of that is named in the returned stderr.
    """
    killpg = getattr(os, "killpg", None)
    killed = False
    if killpg is not None:
        # An error means the group is gone already, or macOS refused a group whose leader is a zombie.
        with contextlib.suppress(OSError):
            # The tool leads its own session (start_new_session), so its group id is its pid.
            killpg(proc.pid, signal.SIGKILL)
            killed = True
    if not killed:
        # Popen.kill reaps a tool that has exited, but a race can still report it gone.
        with contextlib.suppress(OSError):
            proc.kill()
    try:
        # A repeated communicate returns everything read before the timeout as well.
        stdout, stderr = proc.communicate(timeout=_DRAIN_SECONDS)
    except subprocess.TimeoutExpired as error:
        stdout, stderr = _text(error.stdout), _text(error.stderr)
        for pipe in (proc.stdout, proc.stderr):
            if pipe is not None:
                pipe.close()
        try:
            proc.wait(timeout=_DRAIN_SECONDS)
        except subprocess.TimeoutExpired:
            # A process stuck in the kernel ignores SIGKILL; report it rather than hang the command.
            stderr = f"{stderr}\n{name}: process {proc.pid} could not be reaped"
    return stdout or "", stderr or ""


def _run_tool(name: str, argv: Sequence[str], workdir: Path, deadline: float) -> None:
    """Run one tool in ``workdir`` until ``deadline`` (a ``time.monotonic`` value), or raise with its output tail."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise CmdException(f"style_esp: {name} not started, the time limit was used up")
    try:
        # A session of its own lets a timeout stop the processes the tool started as well: a child
        # left running would hold the pipes open and keep computing after the call gave up.
        proc = subprocess.Popen(  # noqa: S603  # the arguments are paths and fixed options
            list(argv),
            cwd=workdir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
    except OSError as error:
        raise CmdException(f"style_esp: {name} could not run: {error}") from error
    try:
        stdout, stderr = proc.communicate(timeout=remaining)
    except subprocess.TimeoutExpired as error:
        stdout, stderr = _stop_tool(name, proc)
        raise CmdException(f"style_esp: {name} timed out\n{_tail(stdout + stderr)}") from error
    except BaseException:
        # Such as a KeyboardInterrupt, which the tool in its own session never received.
        _stop_tool(name, proc)
        raise
    if proc.returncode != 0:
        raise CmdException(f"style_esp: {name} failed with exit status {proc.returncode}\n{_tail(stdout + stderr)}")


_WRITE_POT_DX = re.compile(r"^\s*write\s+pot\s+dx\s+(\S+)", re.IGNORECASE)


def apbs_map_path(apbs_input: Path) -> Path:
    """Find the map an APBS input file writes, which APBS puts next to the input.

    :param apbs_input: The ``.in`` file ``pdb2pqr30`` wrote.
    :returns: The path of the ``.dx`` map its first ``write pot dx`` line names.
    :raises CmdException: When the input has no such line.
    """
    for line in apbs_input.read_text().splitlines():
        found = _WRITE_POT_DX.match(line)
        if found:
            return apbs_input.parent / f"{found.group(1)}.dx"
    raise CmdException(f"style_esp: no 'write pot dx' line in {apbs_input}")


def run_apbs(cmd: Any, obj: str, workdir: Path, timeout: float = 300) -> Path:  # noqa: ANN401
    """Compute the electrostatic potential of the polymer heavy atoms of ``obj`` with ``pdb2pqr30`` and ``apbs``.

    :param cmd: The PyMOL command module.
    :param obj: A molecule object.
    :param workdir: An existing directory for the files; the caller removes it.
    :param timeout: Seconds for both tools together.
    :returns: The path of the ``.dx`` map.
    :raises CmdException: When a tool is missing, exits non-zero or runs out of time (the message ends
        with the last 20 lines of the tool's output), or when apbs wrote no map its input names.
    """
    deadline = time.monotonic() + timeout
    tools: dict[str, str] = {}
    for tool in ("pdb2pqr30", "apbs"):
        found = find_tool(tool)
        if found is None:
            raise CmdException(f"style_esp: {tool} not found")
        tools[tool] = found
    pdb, pqr, apbs_input = workdir / "esp.pdb", workdir / "esp.pqr", workdir / "esp.in"
    cmd.save(str(pdb), f"({obj}) and polymer and not hydro")
    _run_tool(
        "pdb2pqr30",
        [tools["pdb2pqr30"], "--ff=AMBER", "--apbs-input", str(apbs_input), "--keep-chain", str(pdb), str(pqr)],
        workdir,
        deadline,
    )
    _run_tool("apbs", [tools["apbs"], str(apbs_input)], workdir, deadline)
    dx = apbs_map_path(apbs_input)
    if not dx.is_file():
        raise CmdException(f"style_esp: apbs wrote no map at {dx}")
    return dx


# The owned-output key of the ``style_esp`` ramp, apart from the command's other outputs because
# replace_outputs must never rename a ramp.
_ESP_RAMP = "style_esp_ramp"


def style_esp(  # noqa: PLR0917  # PyMOL passes command arguments positionally
    obj: str,
    source: str = "apbs",
    map: str = "",  # noqa: A002  # the documented argument name
    range: str = "5",  # noqa: A002  # the documented argument name
    ramp: str = "rwb",
    density: str = "",
    iso: str = "0.002",
    name: str = "",
) -> dict[str, object]:
    """Colour a surface by an electrostatic potential map, from APBS or a loaded map.

    The coloured surface is ``<obj>_surf`` (created as ``style_surface`` with the plain scheme when
    missing), or with ``density`` the owned isosurface ``<obj>_esp_iso``. The ramp ``<obj>_esp_ramp``
    and, for ``source=apbs``, the map ``<obj>_esp_map`` are owned outputs, replaced by each call
    under the same ``name=``; a call under another name leaves them and adds its own. Maps given by
    ``map`` and ``density`` are only read.

    :param obj: A molecule object.
    :param source: ``apbs`` to compute the map, or ``map`` to use the one named by ``map``.
    :param map: A loaded map, for ``source=map``.
    :param range: The ramp's largest magnitude, in kT/e for APBS and in the map's units otherwise.
    :param ramp: ``rwb`` or ``rainbow``.
    :param density: A density map to draw the ``iso`` isosurface of and colour instead of the surface.
    :param iso: The isosurface level of ``density``.
    :param name: A base name replacing ``obj`` in the output names.
    :returns: ``surface``, ``map``, ``ramp`` and ``range``.
    :raises CmdException: When an argument is invalid, a tool fails or a name is taken; nothing is left.
    """
    cmd = _cmd()
    ensure_session(cmd)
    target = str(obj).strip()
    require_molecule(cmd, target)
    origin = parse_choice(source, "source", ("apbs", "map"))
    kind = parse_choice(ramp, "ramp", ("rwb", "rainbow"))
    limit = parse_number(range, "range")
    if limit <= 0:
        raise CmdException(f"range must be a number > 0, not {range!r}")
    level = parse_number(iso, "iso")
    if level <= 0:
        raise CmdException(f"iso must be a number > 0, not {iso!r}")
    borrowed_map = str(map).strip()
    density_map = str(density).strip()
    if origin == "map" and not borrowed_map:
        raise CmdException("map is required when source=map")
    for argument, given in (("map", borrowed_map if origin == "map" else ""), ("density", density_map)):
        if given and (given not in cmd.get_names("all") or cmd.get_type(given) != "object:map"):
            raise CmdException(f"{argument} is not a loaded map: {given}")
    levels, colours = esp_ramp(kind, limit)
    map_name = derived_name(cmd, target, "esp_map", name)
    ramp_name = derived_name(cmd, target, "esp_ramp", name)
    iso_name = derived_name(cmd, target, "esp_iso", name)
    surf = derived_name(cmd, target, "surf", name)
    units = "kT/e" if origin == "apbs" else "(map units)"
    # Runs under different names keep their own outputs and ramp side by side.
    outputs_key = output_key("style_esp", target, name)
    ramp_key = output_key(_ESP_RAMP, target, name)

    with Transaction(cmd) as tx:
        # An existing ramp is updated in place (see below), and only its previous map can rebuild it
        # if a later step fails. Without that map a failure could not be undone, so the call is
        # refused here, before APBS runs or anything changes.
        prior = tx.record["owned"].get(ramp_name, {}).get("ramp")
        if (
            prior is not None
            and is_owned(cmd, tx.record, ramp_name)
            and owned_by(tx.record, ramp_name, target, ramp_key)
            and (prior["map"] not in cmd.get_names("all") or cmd.get_type(prior["map"]) != "object:map")
        ):
            raise CmdException(
                f"style_esp: the previous map '{prior['map']}' of {ramp_name} is no longer loaded, so a failed"
                f" rerun could not be undone; run style_clear {target} first"
            )
        # A run under another key may colour with this key's APBS map (source=map). replace_outputs
        # deletes every previous output this run does not make again, which would leave that ramp
        # on a deleted map, so the call is refused before anything changes.
        made = {map_name} if origin == "apbs" else set()
        if density_map:
            made.add(iso_name)
        dropped = {
            n
            for n in tx.record["owned"]
            if owned_by(tx.record, n, target, outputs_key) and n not in made and is_owned(cmd, tx.record, n)
        }
        for other, entry in tx.record["owned"].items():
            used = entry.get("ramp", {}).get("map")
            if (
                used in dropped
                and (entry["command"] == _ESP_RAMP or entry["command"].startswith(f"{_ESP_RAMP}@"))
                and (entry["target"], entry["command"]) != (target, ramp_key)
                and is_owned(cmd, tx.record, other)
            ):
                raise CmdException(
                    f"style_esp: {used} is still used by {other}; rerun that name with another map or run"
                    f" style_clear {entry['target']} first"
                )
        if not density_map:
            if surf in cmd.get_names("all") or surf in tx.record["owned"]:
                claim(cmd, tx.record, surf, target, output_key("style_surface", target, name))
            if surf not in cmd.get_names("all"):
                # Joins this transaction, so a later failure removes the surface as well.
                style_surface(target, scheme="plain", name=name)

        def build(temp: Callable[[str], str]) -> dict[str, str]:
            outputs: dict[str, str] = {}
            if origin == "apbs":
                staged_map = temp("esp_map")
                with tempfile.TemporaryDirectory(prefix="hp_st_esp_") as workdir:
                    dx = run_apbs(cmd, target, Path(workdir))
                    cmd.load(str(dx), staged_map, format="dx")
                outputs[staged_map] = map_name
            if density_map:
                staged_iso = temp("esp_iso")
                cmd.isosurface(staged_iso, density_map, level)
                outputs[staged_iso] = iso_name
            return outputs

        owned = tx.record["owned"]
        # The ramp's owned entry remembers which surface it coloured, so a rerun under the same key
        # with another destination (density mode) can give the old surface its settings back. A
        # surface coloured under another key keeps its colouring.
        earlier = {
            entry["coloured"]
            for entry in owned.values()
            if entry["target"] == target and entry["command"] == ramp_key and "coloured" in entry
        }
        # Checked before replace_outputs moves the old outputs aside. An earlier destination that
        # fails its ownership check was replaced by the user's own object, which is never touched.
        restorable = {old for old in earlier if is_owned(cmd, tx.record, old)}
        # The ramp is never renamed, so it is kept out of replace_outputs under a key of its own:
        # PyMOL 3.2 leaves a renamed ramp's old name on its colour entry, so after the swap the final
        # name still meant the backup's colour, which died with the backup, and renaming any ramp
        # once a renamed one was deleted crashed PyMOL. An existing ramp is updated in place, which
        # keeps its colour entry and so the colour of the surface.
        claim(cmd, tx.record, ramp_name, target, ramp_key)
        old_ramps = [
            n for n, e in owned.items() if e["target"] == target and e["command"] == ramp_key and n != ramp_name
        ]
        previous_ramp = owned[ramp_name].get("ramp") if ramp_name in owned else None
        made_ramp = ramp_name not in cmd.get_names("all")
        # Read before the update: ``ramp_new`` enables the ramp and the run disables it again, so only
        # this tells whether the user had it enabled.
        was_enabled = ramp_name in cmd.get_names("all", enabled_only=1)
        changed = [False]

        def restore_ramp() -> None:
            if not changed[0]:
                return
            if made_ramp:
                cmd.delete(ramp_name)
            elif previous_ramp is not None:
                cmd.ramp_new(ramp_name, previous_ramp["map"], previous_ramp["levels"], previous_ramp["colours"])
                if was_enabled:
                    cmd.enable(ramp_name)
                else:
                    cmd.disable(ramp_name)

        # Registered first so it runs after replace_outputs has put the previous map back.
        tx.add_undo(restore_ramp)
        replace_outputs(tx, target, outputs_key, build)
        potential = map_name if origin == "apbs" else borrowed_map
        changed[0] = True
        cmd.ramp_new(ramp_name, potential, levels, colours)
        # The ramp still colours the surface when disabled; enabled, it draws PyMOL's colour bar,
        # whose labels render garbled, so the range goes in the caption instead.
        cmd.disable(ramp_name)
        coloured = iso_name if density_map else surf
        owned[ramp_name] = {
            "target": target,
            "command": ramp_key,
            "marker": owned_marker(cmd, ramp_name),
            "coloured": coloured,
            "ramp": {"map": potential, "levels": levels, "colours": colours},
        }
        # Another ramp under this key goes when the call succeeds; ramps under other keys stay.
        # Deleting, unlike renaming, leaves the colour entries of the other ramps intact.
        doomed = [n for n in old_ramps if is_owned(cmd, tx.record, n)]
        for old in old_ramps:
            del owned[old]
        if doomed:

            def delete_old_ramps() -> None:
                # The run has succeeded by now, so a failed delete is a note, not an error.
                for old in doomed:
                    try:
                        _delete_outputs(cmd, [old])
                    except Exception as error:  # noqa: BLE001, PERF203  # a PyMOL failure must not undo a finished run
                        _print_lines([f"{old}: old ramp not deleted ({error})"])

            tx.on_commit(delete_old_ramps)
        # Destinations outside this command's outputs (a ``style_surface`` surface), which
        # replace_outputs does not drop baselines for. The record is only written when the
        # outermost transaction commits, so a failure discards this like the rest of the record.
        for old in earlier - restorable - {coloured}:
            tx.record["objects"].pop(old, None)
        present = set(cmd.get_names("all"))
        # An old isosurface was replaced by replace_outputs, so only a surface is still there to restore.
        for old in sorted(restorable - {coloured}):
            if old not in present:
                continue
            originals = tx.record["objects"].get(old, {}).get("settings", {})
            for setting in ("surface_color", "surface_ramp_above_mode"):
                if setting not in originals:
                    continue
                if originals[setting] is None:
                    tx.unset_object(setting, old)
                else:
                    tx.set_object(setting, originals[setting], old)
        tx.set_object("surface_color", ramp_name, coloured)
        tx.set_object("surface_ramp_above_mode", 1, coloured)
    print(f"style_esp: range \u00b1{limit:g} {units}")
    return {
        "surface": coloured,
        "map": map_name if origin == "apbs" else borrowed_map,
        "ramp": ramp_name,
        "range": limit,
    }


def style_grid(objs: str, chains: str = "0") -> None:
    """Compare aligned complexes side by side with the same colours and one shared view.

    :param objs: Molecule objects, separated by spaces.
    :param chains: ``1`` to colour each chain with the ``Light`` palette instead of grey.
    :raises CmdException: When no object is named, one is not a molecule or ``chains`` is invalid;
        nothing is changed.
    """
    cmd = _cmd()
    ensure_session(cmd)
    names = list(dict.fromkeys(str(objs).split()))
    if not names:
        raise CmdException("objs must name at least one object")
    by_chain = parse_switch(chains, "chains")
    for name in names:
        require_molecule(cmd, name)
    with Transaction(cmd) as tx:
        tx.set_global("grid_mode", 1)
        tx.set_global("orthoscopic", 1)
        for name in names:
            if by_chain:
                style_chains(name, quiet="1")
            else:
                _grey_cartoon(tx, f"({name}) and polymer.protein")
                note_on_screen(tx.record, ["hp_st_gray85"], name)
        cmd.zoom(" or ".join(f"({name})" for name in names))


def ts_colour(elem: str) -> str | None:
    """Return the colour ``style_ts`` gives an element.

    :param elem: An atom's ``elem``, in any case.
    :returns: ``hp_st_gray70`` for carbon, ``hp_st_white`` for hydrogen and deuterium,
        ``hp_st_el_<symbol>`` for any other element in ``ELEMENT_RGB``, else ``None``.
    """
    symbol = element_symbol(elem)
    if symbol == "C":
        return "hp_st_gray70"
    if symbol in ("H", "D"):
        return "hp_st_white"
    name = f"hp_st_el_{symbol}"
    return name if name in COLOURS else None


def style_ts(  # noqa: PLR0917  # PyMOL passes command arguments positionally
    obj: str,
    hydrogens: str = "all",
    keep: str = "",
    bonds: str = "uniform",
    vdw_shell: str = "0",
    name: str = "",
) -> None:
    """Style a transition state as balls and sticks with Bondi radii and element colours.

    The atoms of ``obj`` get Bondi van der Waals radii, which ``sphere_scale`` then shrinks to
    balls; the original radii are recorded and come back with ``style_clear`` or ``style_reset``.
    With ``vdw_shell=1`` the owned copy ``<obj>_vdw`` shows full Bondi spheres; each call under the
    same ``name=`` replaces it, and one without ``vdw_shell=1`` removes it. Shells under other
    names stay.

    :param obj: A molecule object.
    :param hydrogens: ``all`` to show every hydrogen, or ``key`` to hide those on carbon.
    :param keep: With ``hydrogens=key``, hydrogens on carbon to show all the same.
    :param bonds: ``uniform`` for grey bonds, or ``element`` for half-bonds coloured by element.
    :param vdw_shell: ``1`` to add the transparent van der Waals shell.
    :param name: A base name replacing ``obj`` in the shell's name.
    :raises CmdException: When an argument is invalid, ``keep`` matches no atoms of ``obj`` or the
        shell's name is taken; nothing is changed.
    """
    cmd = _cmd()
    ensure_session(cmd)
    target = str(obj).strip()
    require_molecule(cmd, target)
    mode = parse_choice(hydrogens, "hydrogens", ("all", "key"))
    keep_sel = str(keep).strip()
    bond_mode = parse_choice(bonds, "bonds", ("uniform", "element"))
    shell = parse_switch(vdw_shell, "vdw_shell")
    if keep_sel and mode != "key":
        raise CmdException("keep applies only with hydrogens=key")
    if keep_sel and cmd.count_atoms(f"({target}) and ({keep_sel})") == 0:
        raise CmdException(f"keep matches no atoms of {target}: {keep_sel}")
    vdw = derived_name(cmd, target, "vdw", name) if shell else ""
    key = output_key("style_ts", target, name)
    sel = f"({target})"
    hydro = f"{sel} and hydro"

    def build(temp: Callable[[str], str]) -> dict[str, str]:
        if not shell:
            return {}
        staged = temp("vdw")
        cmd.create(staged, sel, zoom=0)
        cmd.hide("everything", staged)
        cmd.show("spheres", staged)
        return {staged: vdw}

    with Transaction(cmd) as tx:
        if shell:
            # Refused before anything changes, rather than after the styling is rolled back.
            claim(cmd, tx.record, vdw, target, key)
        tx.save_atoms(sel)
        cmd.alter(sel, "vdw = radius(elem)", space={"radius": bondi_radius})
        cmd.rebuild(sel)
        by_colour: dict[str, list[int]] = {}
        unknown: set[str] = set()

        def sort(index: int, elem: str) -> None:
            colour = ts_colour(elem)
            if colour is None:
                unknown.add(elem)
            else:
                by_colour.setdefault(colour, []).append(index)

        cmd.iterate(sel, "sort(index, elem)", space={"sort": sort})
        for colour, indices in by_colour.items():
            _colour_indices(cmd, target, colour, indices)
        cmd.show("sticks", sel)
        cmd.show("spheres", sel)
        if mode == "key":
            # PyMOL's ``neighbor`` takes everything to its right, so without the outer parentheses
            # the ``and not (keep)`` below would narrow the carbons instead of the hydrogens.
            hidden = f"{hydro} and (neighbor ({sel} and elem C))"
            cmd.hide("everything", f"{hidden} and not ({keep_sel})" if keep_sel else hidden)
        tx.set_atoms("sphere_scale", 0.17, sel)
        if cmd.count_atoms(hydro):
            tx.set_atoms("sphere_scale", 0.11, hydro)
        tx.set_object("stick_radius", 0.10, target)
        if bond_mode == "uniform":
            tx.set_object("stick_color", "hp_st_gray55", target)
        else:
            # Without an object value, each half-bond takes its atom's colour.
            tx.unset_object("stick_color", target)
        tx.set_object("valence", 0, target)
        note_on_screen(tx.record, by_colour, target)
        replace_outputs(tx, target, key, build)
        if shell:
            # A copy keeps its source's atom-level sphere_scale, which would override the object's.
            cmd.unset("sphere_scale", f"({vdw})")
            tx.set_object("sphere_scale", 1.0, vdw)
            tx.set_object("sphere_transparency", 0.7, vdw)
    if unknown:
        print(f"style_ts: no colour for elements {', '.join(sorted(unknown))}; left as they were")
    if not _read_global(cmd, "orthoscopic"):
        print("style_ts: run style_scene ortho=1 for an orthographic view")


TS_LABEL_OFFSET = 1.5
# Below this on-screen length, in angstroms, a bond is seen end on and has no perpendicular.
_END_ON = 1e-6
_TS_KINDS = ("forming", "breaking")
_TS_KIND_COLOURS = {"forming": "hp_st_ts_forming", "breaking": "hp_st_ts_breaking"}
# ``pretty.py``'s ``dash_gap 0.01`` drew forming bonds as solid lines.
_TS_DASH: dict[str, float] = {"dash_radius": 0.06, "dash_length": 0.18, "dash_gap": 0.16}
_TS_LABEL: dict[str, object] = {
    "label_distance_digits": 2,
    "label_font_id": 7,
    "label_size": 22,
    "label_color": "hp_st_black",
    "label_outline_color": "hp_st_white",
}
# The owned-output key prefix of a group holding a target's pair objects, completed with the
# group's name so that groups under different ``name=`` bases do not replace one another.
_TS_GROUP = "ts_group"
# PyMOL's default ``label_position`` depth, which draws a label in front of the atom under it.
_TS_LABEL_DEPTH = 1.75


def label_offset(
    a: tuple[float, float], b: tuple[float, float], centre: tuple[float, float], distance: float = TS_LABEL_OFFSET
) -> tuple[float, float]:
    """Return the screen-space offset that moves a bond's label off the bond, away from the molecule.

    The offset is perpendicular to ``b - a`` and points away from ``centre``; when ``centre`` lies
    on the line through the bond (the midpoint included), the +90 degree perpendicular is taken.
    A bond seen end on has every direction perpendicular, so the offset then points from
    ``centre`` to the bond, or straight up when they coincide.

    :param a: The first atom's camera x and y.
    :param b: The second atom's camera x and y.
    :param centre: The molecule centroid's camera x and y.
    :param distance: The offset's length, in angstroms.
    :returns: The offset's x and y.
    """
    dx, dy = b[0] - a[0], b[1] - a[1]
    mx, my = (a[0] + b[0]) / 2 - centre[0], (a[1] + b[1]) / 2 - centre[1]
    length = math.hypot(dx, dy)
    if length < _END_ON:
        away = math.hypot(mx, my)
        if away < _END_ON:
            return (0.0, distance)
        return (mx / away * distance, my / away * distance)
    px, py = -dy / length, dx / length
    if px * mx + py * my < 0:
        px, py = -px, -py
    return (px * distance, py * distance)


def _atom_coord(cmd: Any, obj: str, atom_id: int) -> Vec:  # noqa: ANN401
    rows = _coords(cmd, f"({obj}) and id {atom_id}")
    if len(rows) != 1:
        raise CmdException(f"atom ID {atom_id} of {obj} matches {len(rows)} atoms, not one")
    return rows[0]


def ts_label_position(cmd: Any, obj: str, id1: int, id2: int) -> tuple[float, float, float]:  # noqa: ANN401
    """Return the ``label_position`` that sets a pair's label off the bond in the current view.

    :param cmd: The PyMOL command module.
    :param obj: The molecule holding both atoms.
    :param id1: The first atom's ``ID``.
    :param id2: The second atom's ``ID``.
    :returns: The screen-space offset from :func:`label_offset`, at PyMOL's default label depth.
    :raises CmdException: When an ID does not select exactly one atom of ``obj``.
    """
    view = cmd.get_view()
    a = to_camera(view, _atom_coord(cmd, obj, id1))
    b = to_camera(view, _atom_coord(cmd, obj, id2))
    points = _coords(cmd, f"({obj})")
    centroid = (
        sum(p[0] for p in points) / len(points),
        sum(p[1] for p in points) / len(points),
        sum(p[2] for p in points) / len(points),
    )
    c = to_camera(view, centroid)
    dx, dy = label_offset((a[0], a[1]), (b[0], b[1]), (c[0], c[1]))
    return (dx, dy, _TS_LABEL_DEPTH)


def _ts_atom(cmd: Any, selection: str, argument: str) -> tuple[str, int]:  # noqa: ANN401
    """Return the object and ``ID`` of the one atom a ``ts_bond`` argument selects.

    :raises CmdException: Naming ``argument``, when the selection is empty, spans objects, holds
        more than one atom, or its atom's ID is shared within the object, so that the bond record
        could not find it again.
    """
    obj = single_object(cmd, selection, argument)
    ids: list[int] = []
    cmd.iterate(f"({selection})", "ids.append(ID)", space={"ids": ids})
    if len(ids) != 1:
        raise CmdException(f"{argument} must select one atom, not {len(ids)}: {selection}")
    atom_id = int(ids[0])
    if cmd.count_atoms(f"({obj}) and id {atom_id}") != 1:
        raise CmdException(f"{argument}: atom ID {atom_id} is not unique in {obj}; give its atoms unique IDs")
    return obj, atom_id


def _ts_pair_name(cmd: Any, record: dict[str, Any], obj: str, command: str, base: str) -> str:  # noqa: ANN401
    """Return the pair's existing object name under ``command``, or ``<base>_ts_<n>`` with the lowest free ``n``.

    ``command`` is the pair's key, which already carries ``base``, so a pair drawn under another
    base is another key's output and is left alone.
    """
    owned: dict[str, dict[str, Any]] = record["owned"]
    for name, entry in owned.items():
        if entry["target"] == obj and entry["command"] == command and is_owned(cmd, record, name):
            return name
    taken = set(cmd.get_names("all"))
    n = 1
    while f"{base}_ts_{n}" in taken:
        n += 1
    return derived_name(cmd, base, f"ts_{n}")


def _forget_empty_ts_groups(cmd: Any, record: dict[str, Any], obj: str, keep: str) -> list[str]:  # noqa: ANN401
    """Drop the record entries of ``obj``'s pair groups other than ``keep`` that hold no pair any more.

    A backup of a replaced pair object does not count as a member: it is deleted on commit. Only
    the record changes here, so a failed transaction restores it by discarding the record; the
    caller deletes the returned groups once the transaction has committed.

    :returns: The names of the groups whose entries were dropped.
    """
    forgotten: list[str] = []
    for name, entry in list(record["owned"].items()):
        if name == keep or entry["target"] != obj or not entry["command"].startswith(f"{_TS_GROUP}:"):
            continue
        if not is_owned(cmd, record, name):
            continue
        if any(not m.startswith(_BACKUP_PREFIX) for m in _group_members(cmd, name)):
            continue
        del record["owned"][name]
        forgotten.append(name)
    return forgotten


def _delete_forgotten_groups(cmd: Any, names: Sequence[str]) -> None:  # noqa: ANN401
    """Delete groups whose ownership entries were dropped, unless one exists again with a member."""
    for name in names:
        if name not in cmd.get_names("all") or cmd.get_type(name) != "object:group":
            continue
        if any(not m.startswith(_BACKUP_PREFIX) for m in _group_members(cmd, name)):
            continue
        _delete_outputs(cmd, [name])


def ts_bond(  # noqa: PLR0917  # PyMOL passes command arguments positionally
    a1: str, a2: str, kind: str = "forming", colour: str = "0", label: str = "1", name: str = ""
) -> str:
    """Draw a forming or breaking bond as a dashed, labelled distance, removing the bond PyMOL guessed.

    The distance object ``<obj>_ts_<n>`` goes into the owned group ``<obj>_ts``. A bond between the
    two atoms is removed and recorded, so ``style_clear <obj>`` and ``style_reset`` put it back with
    its order. Running it again on the same pair under the same ``name=`` replaces that pair's
    object. ``name=`` replaces ``<obj>`` in both names, so the same pair drawn under another name
    gets a second object in that name's group and the first one stays. The pair is still recorded
    under ``<obj>``, so ``ts_relabel``, ``style_clear <obj>`` and ``style_reset`` cover it. A group
    of ``<obj>`` left without pairs is deleted by the next run.

    :param a1: One atom.
    :param a2: Another atom of the same object.
    :param kind: ``forming`` or ``breaking``.
    :param colour: ``1`` to colour the dashes by ``kind``; ``0`` for grey.
    :param label: ``1`` to label the distance, set off the bond on the side away from the molecule;
        ``0`` to hide the label; the label is drawn in front of the atoms.
    :param name: The base of the output names, in place of ``<obj>``.
    :returns: The distance object's name.
    :raises CmdException: When an argument is invalid, a selection is not one atom, the atoms lie in
        different objects, or an output name is not legal or is taken; nothing is changed.
    """
    cmd = _cmd()
    ensure_session(cmd)
    bond_kind = parse_choice(kind, "kind", _TS_KINDS)
    coloured = parse_switch(colour, "colour")
    labelled = parse_switch(label, "label")
    sel1, sel2 = str(a1).strip(), str(a2).strip()
    obj, first = _ts_atom(cmd, sel1, "a1")
    other, second = _ts_atom(cmd, sel2, "a2")
    if other != obj:
        raise CmdException(f"a1 and a2 must select atoms of one object, not {obj} and {other}")
    if first == second:
        raise CmdException("a1 and a2 select the same atom")
    low, high = sorted((first, second))
    command = output_key(f"ts_bond:{low}-{high}", obj, name)
    base = str(name).strip() or obj
    group = derived_name(cmd, base, "ts")
    group_command = output_key(f"{_TS_GROUP}:{group}", obj, name)
    atom1, atom2 = f"({obj}) and id {low}", f"({obj}) and id {high}"
    position = ts_label_position(cmd, obj, low, high) if labelled else None
    dash_colour = _TS_KIND_COLOURS[bond_kind] if coloured else "hp_st_gray25"

    def build_group(temp: Callable[[str], str]) -> dict[str, str]:
        staged = temp("ts")
        cmd.group(staged)
        return {staged: group}

    with Transaction(cmd) as tx:
        record = tx.record
        pair = _ts_pair_name(cmd, record, obj, command, base)
        # Both names are refused before anything changes.
        claim(cmd, record, group, obj, group_command)
        claim(cmd, record, pair, obj, command)

        def build(temp: Callable[[str], str]) -> dict[str, str]:
            staged = temp("ts_bond")
            cmd.distance(staged, atom1, atom2, mode=0, zoom=0)
            for setting, size in _TS_DASH.items():
                cmd.set(setting, size, staged, quiet=1)
            cmd.set("dash_color", dash_colour, staged, quiet=1)
            if position is None:
                cmd.hide("labels", staged)
            else:
                for setting, value in _TS_LABEL.items():
                    cmd.set(setting, value, staged, quiet=1)
                cmd.set("label_position", position, staged, quiet=1)
            return {staged: pair}

        bonds = cmd.get_model(f"({obj}) and id {low}+{high}").bond
        if bonds:
            tx.record_bond(obj, low, high, int(bonds[0].order))
            cmd.unbond(atom1, atom2)
        # The group is made once and kept, so a rerun on one pair leaves the other pairs in it.
        if not (is_owned(cmd, record, group) and owned_by(record, group, obj, group_command)):
            replace_outputs(tx, obj, group_command, build_group)
        # The same pair drawn under another name is another output, so only the entries of the
        # outputs this call replaces leave ``ts_pairs``.
        replaced = [n for n, entry in record["owned"].items() if entry["target"] == obj and entry["command"] == command]
        replace_outputs(tx, obj, command, build)
        cmd.group(group, pair)
        note_on_screen(record, [dash_colour], pair)
        pairs: dict[str, list[int]] = tx.object_entry(obj).setdefault("ts_pairs", {})
        for stale in replaced:
            pairs.pop(stale, None)
        pairs[pair] = [low, high]
        # The record entry goes now, where a failure discards it with the rest of the record. The
        # PyMOL group is deleted only once the outermost transaction has written the record, so an
        # undo never has to recreate a group; the callback skips a group that has gained a member.
        emptied = _forget_empty_ts_groups(cmd, record, obj, group)
        tx.on_commit(functools.partial(_delete_forgotten_groups, cmd, emptied))
    return pair


def ts_relabel(obj: str) -> int:
    """Set the labels of an object's ``ts_bond`` distances off their bonds again, for the current view.

    The side away from the molecule depends on the view, so run it after turning the molecule.
    A recorded pair whose object is gone or was replaced, or one of whose atoms is gone, is skipped
    and forgotten.

    :param obj: The molecule ``ts_bond`` was run on.
    :returns: The number of distance objects relabelled.
    :raises CmdException: When ``obj`` is not a molecule object.
    """
    cmd = _cmd()
    ensure_session(cmd)
    target = str(obj).strip()
    require_molecule(cmd, target)
    count = 0
    # Printed only once the transaction commits, so a rolled-back run reports no skipped pairs.
    skipped: list[str] = []
    with Transaction(cmd) as tx:
        record = tx.record
        pairs = record["objects"].get(target, {}).get("ts_pairs", {})
        for name, (id1, id2) in list(pairs.items()):
            entry = record["owned"].get(name)
            # A pair drawn under ``name=`` is keyed ``ts_bond:<id1>-<id2>@<base>``.
            if not (
                is_owned(cmd, record, name)
                and entry["target"] == target
                and entry["command"].partition("@")[0] == f"ts_bond:{id1}-{id2}"
            ):
                del pairs[name]
                continue
            missing = [i for i in (id1, id2) if cmd.count_atoms(f"({target}) and id {i}") == 0]
            if missing:
                skipped.append(f"ts_relabel: {name} skipped, atom {missing[0]} no longer exists")
                del pairs[name]
                continue
            position = ts_label_position(cmd, target, id1, id2)
            before = object_own_setting(cmd, "label_position", name)
            tx.add_undo(functools.partial(_apply_object_setting, cmd, "label_position", name, before))
            cmd.set("label_position", position, name, quiet=1)
            count += 1
    for line in skipped:
        print(line)
    if not pairs:
        print(f"ts_relabel: no ts_bond pairs recorded for {target}")
    return count


# A mate's name ends in the code ``symexp`` gives it: a two-digit operator and three cell offsets.
_MATE_CODE = re.compile(r"\d{2}(?:00|01|-1){3}")
_LATTICE_MODES = ("cutaway_surface", "cutaway_cartoon", "interface")
# Mates this much nearer the camera than the ASU's centre would hide it.
CUTAWAY_THRESHOLD = 5.0
CUTAWAY_DISCO_FACTOR = 0.3
CONTACT_RESIDUE_RANGE = 4.5


def parse_mate(name: str, prefix: str) -> tuple[int, str]:
    """Split a ``symexp`` object name into its operator number and its 8-character code.

    :param name: The mate's object name, the prefix followed by the code.
    :param prefix: The prefix given to ``symexp``.
    :returns: The operator number and the code, such as ``(3, "0300-1-1")``.
    :raises ValueError: When ``name`` is not the prefix and a code: two digits for the operator and
        three cell offsets, each ``00``, ``01`` or ``-1``.
    """
    code = name[len(prefix) :] if name.startswith(prefix) else ""
    if not _MATE_CODE.fullmatch(code):
        raise ValueError(f"'{name}' is not a symexp mate name ({prefix} plus an operator and cell code)")
    return int(code[:2]), code


def operator_colour(op: int) -> str:
    """Return the colour of a symmetry operator: the ASU's operator 0 grey, the rest cycling through three.

    :param op: The operator number.
    :returns: A colour name defined by this script.
    """
    return "hp_st_gray80" if op == 0 else f"hp_st_op_{(op - 1) % 3 + 1}"


def cutaway_hidden(mate_z: Mapping[str, float], asu_z: float, threshold: float = CUTAWAY_THRESHOLD) -> set[str]:
    """Return the mates that sit in front of the ASU and would hide it.

    :param mate_z: Each mate's name to the camera-space z of its centre; larger is nearer the camera.
    :param asu_z: The camera-space z of the ASU's centre.
    :param threshold: How much nearer, in Angstroms, a mate must be to count.
    :returns: The names whose z exceeds ``asu_z + threshold``.
    """
    return {name for name, z in mate_z.items() if z > asu_z + threshold}


def _centre(cmd: Any, name: str) -> Vec:  # noqa: ANN401
    low, high = cmd.get_extent(name)
    return ((low[0] + high[0]) / 2, (low[1] + high[1]) / 2, (low[2] + high[2]) / 2)


def style_lattice(  # noqa: PLR0917  # PyMOL passes command arguments positionally
    obj: str,
    mode: str = "cutaway_surface",
    cutoff: str = "4",
    cell: str = "",
    mate: str = "",
    name: str = "",
) -> dict[str, object]:
    """Show an object with its crystal-symmetry mates, as a cutaway or as one packing interface.

    ``symexp`` makes the mates as owned objects ``<obj>_m<code>`` in the owned group
    ``<obj>_mates``; each mate's ``segi`` is set to its code so that selections can name an
    operator. The ASU is coloured ``hp_st_asu`` and each mate by its operator. The cutaway modes
    disable mates more than 5 A nearer the camera than the ASU, so they depend on the view: run the
    command again after turning the scene. ``interface`` shows the ASU and one mate with the
    residues of their contact as sticks, in the owned selections ``<obj>_iface_asu`` and
    ``<obj>_iface_mate``, and frames them. A re-run replaces the previous mates made under the same
    ``name``; mates made under another ``name`` stay.

    :param obj: A molecule object with crystal symmetry.
    :param mode: ``cutaway_surface``, ``cutaway_cartoon`` or ``interface``.
    :param cutoff: Angstroms around the ASU within which ``symexp`` makes mates, and in interface
        mode the reach for choosing the mate.
    :param cell: ``1`` to show the unit cell in grey, ``0`` not to. Empty means on for the cutaway
        modes and off for ``interface``, where cell edges cross the close-up. When the cell is off it
        stays shown only if it was shown before any styling command touched the object.
    :param mate: In interface mode, the mate to show; empty for the one with most polymer
        atoms within ``cutoff`` of the ASU's polymer atoms (waters and ligands do not count).
    :param name: A base name replacing ``obj`` in the output names.
    :returns: ``mates`` (all mate names), ``hidden`` (those disabled), ``mate`` (the interface mate,
        else empty) and ``group``.
    :raises CmdException: When an argument is invalid, ``obj`` has no symmetry, the mate does not
        exist or an output name is taken; nothing is changed.
    """
    cmd = _cmd()
    ensure_session(cmd)
    target = str(obj).strip()
    require_molecule(cmd, target)
    kind = parse_choice(mode, "mode", _LATTICE_MODES)
    reach = parse_number(cutoff, "cutoff", 0)
    interface = kind == "interface"
    show_cell = parse_switch(cell, "cell") if str(cell).strip() else not interface
    wanted = str(mate).strip()
    if wanted and not interface:
        raise CmdException("mate applies only with mode=interface")
    symmetry = cmd.get_symmetry(target)
    if not symmetry or not symmetry[-1]:
        raise CmdException(f"'{target}' has no crystal symmetry")
    group = derived_name(cmd, target, "mates", name)
    iface_asu = derived_name(cmd, target, "iface_asu", name) if interface else ""
    iface_mate = derived_name(cmd, target, "iface_mate", name) if interface else ""
    key = output_key("style_lattice", target, name)
    ops: dict[str, int] = {}
    chosen: list[str] = []

    def build(temp: Callable[[str], str]) -> dict[str, str]:
        prefix = temp("m")
        cmd.symexp(prefix, target, f"({target})", reach, quiet=1)
        staged = [n for n in cmd.get_names("objects") if n.startswith(prefix)]
        if not staged:
            raise CmdException(f"no symmetry mates of {target} within {reach:g} A")
        mapping: dict[str, str] = {}
        for staged_name in staged:
            try:
                op, code = parse_mate(staged_name, prefix)
            except ValueError as error:
                raise CmdException(str(error)) from error
            final = derived_name(cmd, target, f"m{code}", name)
            cmd.alter(staged_name, f"segi = '{code}'")
            mapping[staged_name] = final
            ops[final] = op
        staged_group = temp("mates")
        cmd.group(staged_group, " ".join(staged))
        mapping[staged_group] = group
        if interface:
            by_final = {final: staged_name for staged_name, final in mapping.items() if final in ops}
            if wanted and wanted not in by_final:
                raise CmdException(f"no such mate '{wanted}'; the mates are {', '.join(sorted(by_final))}")
            if wanted:
                pick = wanted
            else:
                near = {
                    final: cmd.count_atoms(
                        f"(({staged_name}) and polymer) within {reach:g} of (({target}) and polymer)"
                    )
                    for final, staged_name in sorted(by_final.items())
                }
                pick = max(near, key=lambda final: near[final])
                if near[pick] == 0:
                    raise CmdException(f"no mate has polymer atoms within {reach:g} A of {target}")
            chosen.append(pick)
            staged_asu, staged_mate = temp("iface_asu"), temp("iface_mate")
            reach_text = f"{CONTACT_RESIDUE_RANGE:g}"
            cmd.select(staged_asu, f"byres (({target}) within {reach_text} of ({by_final[pick]}))", enable=0)
            cmd.select(staged_mate, f"byres (({by_final[pick]}) within {reach_text} of ({target}))", enable=0)
            mapping[staged_asu] = iface_asu
            mapping[staged_mate] = iface_mate
        return mapping

    with Transaction(cmd) as tx:
        # Refused before anything changes, rather than after symexp has run.
        for owned in (group, iface_asu, iface_mate):
            if owned:
                claim(cmd, tx.record, owned, target, key)
        replace_outputs(tx, target, key, build)
        mates = list(ops)
        # The rename of the staged group may not carry its members over, so say it again.
        cmd.group(group, " ".join(mates))
        # The original state, not the current one: an earlier run may have shown the cell.
        had_cell = tx.save_cell(target)
        if show_cell:
            tx.set_object("cell_color", "hp_st_gray40", target)
        tx.save_atoms(target)
        tx.set_enabled(target, True)
        shape = "surface" if kind == "cutaway_surface" else "cartoon"
        for shown in (target, *mates):
            cmd.hide("everything", shown)
            cmd.show(shape, shown)
        cmd.color("hp_st_asu", target)
        for final in mates:
            cmd.color(operator_colour(ops[final]), final)
        # ``hide everything`` takes the cell with it.
        _apply_cell(cmd, target, show_cell or had_cell)
        if interface:
            hidden = [final for final in mates if final != chosen[0]]
            for contact, colour in ((iface_asu, "hp_st_iface_asu"), (iface_mate, "hp_st_iface_mate")):
                cmd.show("sticks", contact)
                cmd.color(colour, f"({contact}) and elem C")
        else:
            view = list(cmd.get_view())
            in_front = cutaway_hidden(
                {final: to_camera(view, _centre(cmd, final))[2] for final in mates},
                to_camera(view, _centre(cmd, target))[2],
            )
            hidden = [final for final in mates if final in in_front]
            tx.set_global("ray_trace_disco_factor", CUTAWAY_DISCO_FACTOR)
            tx.set_global("depth_cue", 1)
        cmd.enable(group)
        for final in mates:
            if final in hidden:
                cmd.disable(final)
            else:
                cmd.enable(final)
        if interface:
            style_frame(f"{iface_asu} or {iface_mate}", quiet="1")
    if interface:
        print(
            "style_lattice: next, set formal charges if they are not set (the using-pymol alter lines on "
            f"polymer.protein reach the mates too), then run: interactions {iface_asu}, {iface_mate}"
        )
    return {"mates": mates, "hidden": hidden, "mate": chosen[0] if chosen else "", "group": group}


try:
    from pymol import cmd as _pymol_cmd
except ImportError:
    pass
else:
    # A load after ``reinitialize`` must not keep the old record either.
    ensure_session(_pymol_cmd)
    _pymol_cmd.extend("style_reset", style_reset)
    _pymol_cmd.extend("style_clear", style_clear)
    _pymol_cmd.extend("style_frame", style_frame)
    _pymol_cmd.extend("style_fit", style_fit)
    _pymol_cmd.extend("style_tidy_ss", style_tidy_ss)
    _pymol_cmd.extend("style_render", style_render)
    _pymol_cmd.extend("style_blur", style_blur)
    _pymol_cmd.extend("style_scene", style_scene)
    _pymol_cmd.extend("style_chains", style_chains)
    _pymol_cmd.extend("style_ligand", style_ligand)
    _pymol_cmd.extend("style_complex", style_complex)
    _pymol_cmd.extend("style_grid", style_grid)
    _pymol_cmd.extend("style_surface", style_surface)
    _pymol_cmd.extend("style_esp", style_esp)
    _pymol_cmd.extend("style_ts", style_ts)
    _pymol_cmd.extend("ts_bond", ts_bond)
    _pymol_cmd.extend("ts_relabel", ts_relabel)
    _pymol_cmd.extend("style_lattice", style_lattice)
