"""Release tasks, run with ``uv run inv <task>``."""

from __future__ import annotations

import re
import sys
import tomllib
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from invoke.context import Context
from invoke.exceptions import Exit
from invoke.tasks import task

ROOT = Path(__file__).parent
DIST = ROOT / "dist"
PACKAGE = "pymol-hyperpowers"
PYPI = "https://pypi.org"
TEST_PYPI = "https://test.pypi.org"


def project_version() -> str:
    """The version in ``pyproject.toml``, which vrzn keeps in step with the plugin's ``PLUGIN_VERSION``."""
    with (ROOT / "pyproject.toml").open("rb") as handle:
        version: str = tomllib.load(handle)["project"]["version"]
    return version


def require_releasable_checkout(c: Context) -> None:
    """Refuse to release anything but a clean ``main``, so the tag names exactly what was uploaded."""
    branch = c.run("git branch --show-current", hide=True).stdout.strip()
    if branch != "main":
        raise Exit(f"publish runs on main; this checkout is on {branch or 'a detached HEAD'}.")
    if c.run("git status --porcelain", hide=True).stdout.strip():
        raise Exit("the working tree has uncommitted changes; commit or stash them first.")


def is_published(index: str, version: str) -> bool:
    """Whether ``version`` is already on ``index``; an index can never take the same version twice."""
    url = f"{index}/pypi/{PACKAGE}/{version}/json"
    try:
        with urllib.request.urlopen(url, timeout=30):  # noqa: S310 - the URL is one of two fixed https indexes
            return True
    except urllib.error.HTTPError as e:
        if e.code == 404:  # noqa: PLR2004 - HTTP Not Found
            return False
        raise Exit(f"could not check {url}: HTTP {e.code}.") from e
    except urllib.error.URLError as e:
        raise Exit(f"could not check {url}: {e.reason}.") from e


def check_wheel(version: str) -> Path:
    """Return the built wheel after checking it carries a plugin of the same version.

    ``install-plugin`` points PyMOL at the ``plugin.py`` inside the installed package, so the plugin
    users get after ``uv tool upgrade`` is the one in this wheel.
    """
    wheels = list(DIST.glob("*.whl"))
    if len(wheels) != 1:
        raise Exit(f"expected one wheel in {DIST}, found {len(wheels)}.")
    [wheel] = wheels
    with zipfile.ZipFile(wheel) as archive:
        try:
            plugin = archive.read("pymol_hyperpowers/plugin.py").decode()
        except KeyError as e:
            raise Exit(f"{wheel.name} has no pymol_hyperpowers/plugin.py.") from e
    match = re.search(r'^PLUGIN_VERSION = "([^"]+)"$', plugin, re.MULTILINE)
    found = match.group(1) if match else None
    if found != version:
        raise Exit(f"{wheel.name} carries plugin version {found}, not {version}; run vrzn to bring them in step.")
    return wheel


@task(
    help={
        "test": "upload to TestPyPI instead of PyPI, and create no tag",
        "dry_run": "do everything except the upload and the tag",
    }
)
def publish(c: Context, test: bool = False, dry_run: bool = False) -> None:
    """Check, build and upload this version to PyPI, then tag the release commit locally.

    uv reads the token from ``UV_PUBLISH_TOKEN``, or asks for it.
    """
    version = project_version()
    index = TEST_PYPI if test else PYPI
    require_releasable_checkout(c)
    tag = f"v{version}"
    if not test and c.run(f"git rev-parse -q --verify refs/tags/{tag}", hide=True, warn=True).ok:
        raise Exit(f"the tag {tag} already exists; bump the version with vrzn first.")
    if is_published(index, version):
        raise Exit(f"{PACKAGE} {version} is already on {index}; bump the version with vrzn first.")

    c.run("uv run ruff format --check src tests tasks.py")
    c.run("uv run ruff check src tests tasks.py")
    c.run("uv run mypy")
    c.run("uv run pytest")

    # --no-sources builds the way PyPI users will install, without any local path overrides.
    c.run(f"uv build --clear --no-sources --out-dir {DIST}")
    wheel = check_wheel(version)
    print(f"Built {wheel.name} with plugin version {version}.")

    upload = f"uv publish {DIST}/*"
    if test:
        upload += f" --publish-url {TEST_PYPI}/legacy/ --check-url {TEST_PYPI}/simple/"
    if dry_run:
        upload += " --dry-run"
    # A pty lets uv prompt for a token; without a terminal there is no one to answer, and no pty to get.
    c.run(upload, pty=sys.stdin.isatty())
    if dry_run:
        print(f"Dry run: nothing was uploaded to {index}, and no tag was created.")
        return
    if test:
        print(f"Uploaded {PACKAGE} {version} to TestPyPI.")
        return
    c.run(f"git tag -a {tag} -m '{PACKAGE} {version}'")
    print(f"Uploaded {PACKAGE} {version} to PyPI and tagged it {tag}. Push the tag with:\n  git push origin {tag}")
