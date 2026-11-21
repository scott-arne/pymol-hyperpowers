import math
import socket
import types

import pytest

from pymol_hyperpowers import plugin


class FakeArray:
    def __init__(self, data):
        self.data = data
        self.shape = (len(data), len(data[0]))
        self.dtype = "float32"

    def tolist(self):
        return self.data


class FakeAtom:
    name = "CA"
    resn = "ALA"
    resi = "1"
    chain = "A"
    b = float("nan")
    index = 7
    coord = (1.0, 2.0, 3.0)


class FakeIndexed:
    def __init__(self, atoms):
        self.atom = atoms


def test_plain_values_pass_through():
    assert plugin.serialize(None) is None
    assert plugin.serialize(True) is True
    assert plugin.serialize(3) == 3
    assert plugin.serialize("x") == "x"
    assert plugin.serialize(1.5) == 1.5


def test_non_finite_floats_become_none_recursively():
    assert plugin.serialize(math.nan) is None
    assert plugin.serialize([math.inf, {"a": -math.inf}]) == [None, {"a": None}]


def test_tuples_become_lists_and_dict_keys_become_strings():
    assert plugin.serialize((1, (2, 3))) == [1, [2, 3]]
    assert plugin.serialize({1: "a", (2, 3): "b"}) == {"1": "a", "(2, 3)": "b"}


def test_ndarrays_carry_shape_dtype_and_data(monkeypatch):
    monkeypatch.setattr(plugin, "_maybe_numpy", lambda: types.SimpleNamespace(ndarray=FakeArray))
    value = plugin.serialize(FakeArray([[1.0, math.nan]]))
    assert value == {"_kind": "ndarray", "shape": [1, 2], "dtype": "float32", "data": [[1.0, None]]}


def test_chempy_models_list_their_atoms(monkeypatch):
    monkeypatch.setattr(plugin, "_maybe_chempy_indexed", lambda: FakeIndexed)
    value = plugin.serialize(FakeIndexed([FakeAtom()]))
    assert value == {
        "_kind": "model",
        "atoms": [
            {"name": "CA", "resn": "ALA", "resi": "1", "chain": "A", "b": None, "index": 7, "coord": [1.0, 2.0, 3.0]}
        ],
        "n_atoms": 1,
    }


def test_other_objects_become_a_clipped_repr():
    class Odd:
        def __repr__(self):
            return "x" * 5000

    value = plugin.serialize(Odd())
    assert value == {"_kind": "repr", "value": "x" * plugin.REPR_LIMIT}


def test_plugin_framing_round_trips():
    left, right = socket.socketpair()
    with left, right:
        plugin.send_frame(left, {"op": "hello", "token": "t"})
        assert plugin.recv_frame(right) == {"op": "hello", "token": "t"}


def test_plugin_framing_reports_oversized_and_closed():
    left, right = socket.socketpair()
    with right:
        left.sendall(plugin.LENGTH_HEADER.pack(plugin.MAX_FRAME_BYTES + 1))
        with pytest.raises(plugin.FrameTooLargeError):
            plugin.recv_frame(right)
        left.close()
        with pytest.raises(plugin.PeerClosedError):
            plugin.recv_exactly(right, 4)


def test_response_shapes():
    assert plugin.ok_response([1], "out") == {"ok": True, "value": [1], "stdout": "out"}
    assert plugin.error_response("BadRequest", "no", "tb", "out") == {
        "ok": False,
        "error": {"type": "BadRequest", "message": "no", "traceback": "tb"},
        "stdout": "out",
    }


def test_env_float_falls_back_on_unset_or_malformed(monkeypatch):
    monkeypatch.delenv("PYMOL_HP_TEST_VALUE", raising=False)
    assert plugin.env_float("PYMOL_HP_TEST_VALUE", 2.5) == 2.5
    monkeypatch.setenv("PYMOL_HP_TEST_VALUE", "nonsense")
    assert plugin.env_float("PYMOL_HP_TEST_VALUE", 2.5) == 2.5
    monkeypatch.setenv("PYMOL_HP_TEST_VALUE", " 7 ")
    assert plugin.env_float("PYMOL_HP_TEST_VALUE", 2.5) == 7.0
