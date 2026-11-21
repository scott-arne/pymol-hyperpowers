import subprocess
from importlib.metadata import version

from pymol_hyperpowers import plugin, protocol
from support.py310 import PLUGIN_PATH, python310

IMPORT_AS_MODULE = (
    "import importlib.util, sys\n"
    "spec = importlib.util.spec_from_file_location('pymol_hyperpowers.plugin', sys.argv[1])\n"
    "module = importlib.util.module_from_spec(spec)\n"
    "sys.modules[spec.name] = module\n"
    "spec.loader.exec_module(module)\n"
    "print(module.PLUGIN_VERSION)\n"
)


def test_protocol_constants_match_the_server_copy():
    assert plugin.PROTOCOL_VERSION == protocol.PROTOCOL_VERSION
    assert plugin.MAX_FRAME_BYTES == protocol.MAX_FRAME_BYTES
    assert plugin.LENGTH_HEADER.format == protocol.LENGTH_HEADER.format


def test_plugin_version_matches_the_package_version():
    assert version("pymol-hyperpowers") == plugin.PLUGIN_VERSION


def test_plugin_frames_decode_with_the_server_framing_and_back():
    payload = {"ok": True, "value": ["Ångström", 1.5, None], "stdout": ""}
    assert plugin.encode_frame(payload) == protocol.encode_frame(payload)


def test_plugin_compiles_under_python_310():
    interpreter = python310()
    result = subprocess.run(
        [interpreter, "-I", "-m", "py_compile", str(PLUGIN_PATH)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


def test_plugin_imports_under_python_310_without_starting_anything():
    interpreter = python310()
    result = subprocess.run(
        [interpreter, "-I", "-c", IMPORT_AS_MODULE, str(PLUGIN_PATH)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == plugin.PLUGIN_VERSION
