# pymol-hyperpowers

An MCP server and PyMOL plugin that let agents in Claude Code, Codex and Antigravity control any open PyMOL session.

Each PyMOL that runs the plugin announces itself under a scientist's name when it starts:

```
pymol-hyperpowers: this session is "Franklin" (127.0.0.1:50123)
```

The window title shows the same name. An agent lists the open sessions (newest first) with `list_sessions` and picks one with `use_session`; the listing also shows which other agent conversations are using each session. With one session open, tools use it without asking, unless another conversation is already using it, in which case the call asks the agent to call `use_session` to share it or to ask you. With several open and none chosen, a tool call fails with the list and asks the agent to choose or to ask you.

The package contains no prescriptive science. It gives an agent PyMOL's commands and data, and leaves the science to the agent and to you. Display conventions live in an optional skill outside the package (see The using-pymol skill).

## Install

Requires [uv](https://docs.astral.sh/uv/) and PyMOL 3 (which embeds Python 3.10 or newer).

```bash
uv tool install git+https://github.com/scott-arne/pymol-hyperpowers
pymol-hyperpowers install-plugin
```

The first command installs the MCP server and the plugin together, from the repository's default branch. `install-plugin` adds a marked block to `~/.pymolrc.py` that loads the plugin from that installation whenever PyMOL starts; restart PyMOL afterwards. Re-running it rewrites the block in place. `uninstall-plugin` removes the block and leaves the rest of the file alone. Your `~/.pymolrc` is not touched; PyMOL reads every `~/.pymolrc*` file. Both commands take `--pymolrc PATH` to edit another file.

To start the plugin in one PyMOL without the rc block, run `pymol -r "$(pymol-hyperpowers plugin-path)"`.

### Updating

```bash
uv tool upgrade pymol-hyperpowers
```

uv fetches the latest commit on the branch it was installed from. This one command updates both halves: PyMOL loads the plugin file inside the installed package, so upgrading the package replaces the plugin too. Then restart PyMOL so it loads the new plugin, and restart your agent sessions so their servers load the new code. `list_sessions` and `pymol-hyperpowers sessions` add a note to any session whose plugin version differs from the server's, saying which of the two to restart.

The plugin's path includes the tool's Python version, so reinstalling the tool on another Python moves the file. When the server starts and finds that the block in `~/.pymolrc.py` loads a file that no longer exists, it points the block at its own plugin and says so; restart PyMOL once more to load it. A block that loads a file that still exists, such as a development checkout, is left alone.

## Register the server with your agent

```bash
claude mcp add --scope user pymol -- ~/.local/bin/pymol-hyperpowers
codex mcp add pymol -- ~/.local/bin/pymol-hyperpowers
agy mcp add pymol ~/.local/bin/pymol-hyperpowers
```

`pymol-hyperpowers sessions` prints the sessions the server can see, newest first, with the conversations using each and their process IDs, for checking from a terminal.

### The using-pymol skill

`skills/using-pymol/SKILL.md` tells an agent how to display structures whenever it uses PyMOL: bond orders on (`valence`), polar hydrogens shown and nonpolar ones hidden for proteins and protein-ligand complexes (adding polar hydrogens after setting formal charges when the structure has none), whole residues joined to the cartoon through `cartoon_side_chain_helper`, backbone atoms only where they take part in a highlighted interaction, and polar contacts drawn from the hydrogen. A request from you overrides any of these. The skill is not part of the Python package or the wheel. The repository is also a Claude Code plugin that carries it:

```
/plugin marketplace add /path/to/pymol-hyperpowers
/plugin install pymol-hyperpowers@pymol-hyperpowers
```

Codex and Antigravity read personal skills from `~/.agents/skills/`; link the skill there with `ln -s /path/to/pymol-hyperpowers/skills/using-pymol ~/.agents/skills/using-pymol`.

### The highlighting-interactions skill

`skills/highlighting-interactions/SKILL.md` tells an agent how to find, grade and draw the interactions between a ligand and its site, such as hydrogen bonds, salt bridges and pi stacking, in Maestro's colours, with the Poor ones hidden. It ships its own script, `scripts/pymol_interactions.py`, which runs inside PyMOL. Like using-pymol, it is not part of the Python package, and the Claude Code plugin carries it. For Codex and Antigravity, link it with `ln -s /path/to/pymol-hyperpowers/skills/highlighting-interactions ~/.agents/skills/highlighting-interactions`.

### The styling skills

Six skills, in `skills/`, tell an agent how to make publication figures in PyMOL:

- `styling-core`: scene presets, chain palettes, colour-blind-safe colours, framing, journal figure sizes, outlines, ray tracing and focal blur.
- `styling-complexes`: protein-ligand complex figures, such as binding-site and pocket views, ligand close-ups, bridging waters and aligned series.
- `styling-surfaces`: molecular surfaces, carved pockets, hydrophobicity colouring, electrostatic potential and ambient occlusion.
- `styling-transition-states`: transition-state and reaction-mechanism figures, with forming and breaking bonds and CYLview or HoukMol style balls and sticks.
- `styling-lattices`: crystal packing, symmetry mates, the unit cell and the interfaces between molecules of a lattice.
- `styling-illustrative`: graphical abstracts, TOC graphics, Goodsell and toon looks, and large assemblies drawn as spheres or surfaces.

A styling command rerun under a different `name=` keeps its earlier output, so one object can carry two surfaces.

The shared script is `skills/styling-core/scripts/pymol_styling.py`. It runs inside PyMOL (`run <path>`), and the other styling skills load it from there. Like the other skills, these are not part of the Python package, and the Claude Code plugin carries them. For Codex and Antigravity, link each skill directory:

```bash
ln -s /path/to/pymol-hyperpowers/skills/styling-core ~/.agents/skills/styling-core
ln -s /path/to/pymol-hyperpowers/skills/styling-complexes ~/.agents/skills/styling-complexes
ln -s /path/to/pymol-hyperpowers/skills/styling-surfaces ~/.agents/skills/styling-surfaces
ln -s /path/to/pymol-hyperpowers/skills/styling-transition-states ~/.agents/skills/styling-transition-states
ln -s /path/to/pymol-hyperpowers/skills/styling-lattices ~/.agents/skills/styling-lattices
ln -s /path/to/pymol-hyperpowers/skills/styling-illustrative ~/.agents/skills/styling-illustrative
```

### Agents running without prompts

`codex exec` and `agy -p` cannot ask you to approve a tool call, so a pymol tool that needs approval fails instead of running. Approve the pymol tools beforehand. This includes `run`, which executes arbitrary Python inside PyMOL with your permissions.

- Codex: add `default_tools_approval_mode = "approve"` under `[mcp_servers.pymol]` in `~/.codex/config.toml`, or pass it for one run with `codex exec -c 'mcp_servers.pymol.default_tools_approval_mode="approve"' ...`. To approve only some tools, set `mcp_servers.pymol.tools.<tool>.approval_mode = "approve"` for each.
- Antigravity: add `"mcp(pymol/*)"` to `permissions.allow` in `~/.gemini/antigravity-cli/settings.json`, and remove any `permissions.ask` rule that matches the pymol tools. An ask rule wins over an allow rule, and `agy -p` cannot answer it. For one run, pass `agy --settings '{"permissions":{"allow":["mcp(pymol/*)"],"ask":[]}}' -p ...`: each list given there replaces the saved one, so the empty `ask` list lifts every saved ask rule for that run, not only the pymol ones.

### Coexistence with agentic-pymol

The two plugins use different rc files, ports and state directories, so both can run in one PyMOL. They clash only on the MCP server name `pymol`: when switching, remove agentic-pymol's registration first (for example `claude mcp remove pymol`), or register this server under another name, such as `pymol-hp`, while you try it.

## Tools

| Group | Tools |
|---|---|
| Sessions | `list_sessions`, `use_session`, `status` |
| Commands | `do` (PyMOL command language, one command per line), `run` (Python inside PyMOL) |
| Query | `iterate`, `alter`, `get_model`, `get_fastastr`, `get_coords`, `get_chains`, `get_names`, `get_object_list`, `count_atoms`, `count_states`, `get_extent`, `select` |
| Geometry | `get_distance`, `get_angle`, `get_dihedral`, `get_area` |
| Alignment | `align`, `cealign`, `rms` |
| View | `get_view`, `set_view` |
| Files | `fetch`, `load`, `save` |
| Images | `render` (PNG file), `screenshot` (PNG returned to the agent) |

Display work (`show`, `color`, `label`, settings, scenes, movies) goes through `do`. `run` executes arbitrary Python inside PyMOL with your permissions.

## PyMOL commands

- `mcp_status`: the session name, port, state file and connected clients.
- `mcp_stop`: stop listening and revoke every agent's access to this PyMOL.
- `mcp_start`: listen again, under a new name.

The plugin listens on 127.0.0.1 only, and every request must carry the session's token, which is stored in a file only your user can read.

## Configuration

| Variable | Side | Default | Effect |
|---|---|---|---|
| `PYMOL_HP_STATE_DIR` | both | `$XDG_STATE_HOME/pymol-hyperpowers` or `~/.local/state/pymol-hyperpowers` | parent of `sessions/` |
| `PYMOL_HP_AUTOSTART` | plugin | `1` | `0` loads without listening |
| `PYMOL_HP_MAIN_THREAD_START_TIMEOUT` | plugin | `120` s | how long a `do` or `run` waits for the main thread to start it |
| `PYMOL_HP_MAX_OUTPUT_CHARS` | plugin | `8000` | output kept from `do` and `run` |
| `PYMOL_HP_APP_NAP_IDLE_S` | plugin | `900` s | App Nap guard idle release; `0` disables |
| `PYMOL_HP_TIMEOUT` | server | `60` s | default per-call timeout |
| `PYMOL_HP_SLOW_TIMEOUT` | server | `600` s | timeout for `do`, `run`, `render`, `save`, `fetch`, `load` and ray-traced screenshots |
| `PYMOL_HP_MAX_IMAGE_BYTES` | server | `3500000` | largest inline screenshot |
| `PYMOL_HP_PYMOL` | live tests | `~/Applications/PyMOL.app/Contents/MacOS/MacPyMOL` | PyMOL executable for live tests |

## Development

To run the server and plugin from a checkout, install it editable and point PyMOL at the checkout:

```bash
uv tool install --editable /path/to/pymol-hyperpowers
pymol-hyperpowers install-plugin
```

Re-run `install-plugin` if the checkout moves. With the editable install, `pymol-hyperpowers --version` keeps reporting the version from install time; the version notes use the version in the checkout.

```bash
uv sync
uv python install 3.10                 # a test compiles and runs plugin.py under PyMOL's Python version
uv run pytest                          # unit tests; no PyMOL needed
uv run pytest -m live                  # starts headless PyMOLs; set PYMOL_HP_PYMOL if PyMOL is elsewhere
uv run pytest -m live --run-network    # adds a fetch from RCSB
uv run ruff format src tests skills && uv run ruff check src tests skills && uv run mypy
```

`pytest -m live` fails when no live test passed, so a run that found no PyMOL does not look like a pass.

The live APBS test runs the `pdb2pqr30` and `apbs` that PyMOL 3 bundles next to its Python, or the ones found on `PATH`, and fails with `style_esp: pdb2pqr30 not found` when neither has them.

Bump versions with `vrzn bump patch` (or `minor`, `major`); it keeps `pyproject.toml` and the plugin's `PLUGIN_VERSION` in step. Bump whenever the plugin's behaviour changes: the server compares its `PLUGIN_VERSION` with each session's to tell users which side to restart, and an unbumped change goes unnoticed. Change `PROTOCOL_VERSION` (in both `protocol.py` and `plugin.py`) only when the wire format changes.

### Manual GUI checklist

The live tests run headless PyMOL. Check these by hand in the GUI before a version bump reaches `main`:

1. PyMOL started normally after `install-plugin` prints its session name in the console, and the window title shows it.
2. From an agent, `do` with a window-touching command (for example `viewport 800, 600`) and `screenshot` with `ray=False` both work while the GUI is open.
3. A ray-traced `render` with PyMOL in the background finishes in roughly the time it takes in the foreground (the App Nap guard).
4. Two GUI PyMOLs started seconds apart get distinct names, and both appear in `list_sessions`.
5. In each of Claude Code, Codex and Antigravity, `list_sessions` shows the open PyMOLs.
