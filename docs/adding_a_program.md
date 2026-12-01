# Adding a program to LUCI

The answers from a *LUCI program request* form map almost one to one onto the
registry. Nothing outside the files below needs to change: the CLI, the GUI
card, the form, the preview, the install button and saved workflows follow.

## 1. Pick the layer by what the user gets

| The program gives back | Layer |
|---|---|
| 3D structures (conformers, optimized geometries, complexes) | `struct` |
| Energies, thermochemistry | `thermo` |
| Transition states, reaction paths | `react` |
| Descriptors | `feat` |
| Trained models, predictions from the user's data | `pred` |
| The next experiments to run | `design` |

## 2. Give it an environment

Each program gets its own environment (never share one between programs):

1. Add an `EnvSpec` in `registry/environments.py` (platforms, `source=` when it is
   installed from a repository, `postinstall=True` when it needs a setup step).
2. Create `envs/manifests/<key>/pixi.toml`. Conda-forge for compiled tools
   (xtb, openbabel, rdkit), `[pypi-dependencies]` for the rest. List only the
   platforms you can solve. Keep conda-side Python packages to what is needed:
   when a conda package and a PyPI pin name the same package (cffi, numpy),
   pin the conda one to the same version, or the solve fails.
3. Generate the lock with the real mapping and ship it next to the manifest:
   `MAPPING=<compressed_mapping.json> tools/lock_check.sh <key>` then copy
   `/tmp/luci_lock_check/<key>/pixi.lock` into the manifest folder.
4. When the code is cloned, it lives in `src/` next to the manifest; a
   `[tasks] postinstall` can `pip install -e src` or unpack data.

## 3. Describe it

In the layer file (`registry/<layer>.py`) add a `ProgramSpec`:

- `tags`: inputs, cost, mode.
- `variants`: usually one `Variant("default", ..., env="<key>", launch=...)`.
  - Command-line program: `Launch("cli", ("python", "-m", "tool"))`,
    or `("python", "{source}/script.py")` for a cloned script.
    `default_args` adds flags the program always needs (with `{source}`,
    `{output}`); `output_flag` names the flag receiving the output folder.
  - Python API only: `Launch("runner", runner="tool_runner")` and write
    `runners/tool_runner.py` (standard library + the program, Python 3.8 syntax).
- `input_modes`: one per kind of input. Use LUCI's standard inputs whenever the
  program starts from molecules or 3D structures, so it is checked and fed
  like every other program:
  - `molecules_input("--input", columns=(("code_name", "id"), ("smiles", "smiles")))`:
    the molecule CSV, rewritten with the program's column names
    (`keep_extra=False` drops the other columns);
  - `smiles_input("--smiles", name_flag="--mol-id")`: one typed SMILES; with no
    flag it is passed as a one-row CSV through the molecules input;
  - `structures_input("--files")`: a folder of 3D structures, given as SDF
    (`"{folder}/*.sdf"`, or positional with `""`). The program's environment
    must contain Open Babel (`openbabel = "*"` in its manifest), which does the
    conversion.

  A program that takes single 3D structure files in options (FAMEX's reactant and
  product) declares them as `opt(..., "path", structure=True)`: LUCI reads and converts
  each file like the files of a structures folder and passes the SDF (in
  `<output>/input_sdf/<option>/`). Without another input, results go next to the first one.

  For anything else, `InputMode(...)`: `flag=""` makes it positional,
  `dialog="directory"` with `pattern="*.log"` selects a folder, `dialog="none"`
  means no input file.
- In the `Launch`: `structure_outputs=("**/*.xyz",)` when the program writes
  structures in another format (LUCI adds SDF copies with the environment's
  Open Babel), and
  `per_input_output="{name}_*.sdf"` when each molecule gives one file (LUCI
  names the molecules that gave nothing).
- `options`: one `OptionSpec` per flag a researcher changes. `native_flag` for
  spellings like `input-file` or `-q`; `FLAG_ONLY` for "flag without value";
  `multi_value` for `nargs="+"`; `visible_if` to show options only for some
  inputs, variants or other option values; `required=True` to block the run
  while empty.
- `notes`, `docs_url`.
- `citation`: the program's own reference, as its "how to cite" section asks (keep the
  texts in `registry/citations.py`). `uses`: what the program runs on the way, cited when
  the run used it, e.g. `C.Uses(C.CREST, "program", ("crest",))`, `C.Uses(C.UMA,
  "@variant", ("mlip",))`, `C.Uses(C.RDKIT)` (always). LUCI_data.dat lists them all for
  every run, plus Open Babel when LUCI converted structures. A program without a citation
  fails `tests/test_inputs_and_citations.py`.

## 3b. Keep the program's own format working

LUCI's standard inputs come on top of the program's own; they never replace it:

- Its own flags still work after `--` (`luci struct --backend aqme_csearch -- --input
  mols.csv`). A runner should accept the program's own files too: XYZ for FAMEX and
  Morfeus, an `.inp` for molSimplify.
- A molecule CSV in the program's own layout (`columns=`, e.g. ThermoMLIP's `id,smiles`) is
  also accepted as `--molecules`: LUCI reads its columns as code_name and smiles.
- A text list of reactions (`InputMode(..., table="reactions")`, TS-tools) also takes a CSV
  with code_name and reaction columns; LUCI writes the text file.
- Add a real run with the program's own format to `tests/programs/test_native_formats.py`
  (inputs in `tests/programs/inputs/native/`).

Then add it to that file's `PROGRAMS` tuple.

## 4. Check

```bash
python -m pytest
python -c "from luci.registry import validate; print(validate())"
python tools/gen_programs_doc.py
QT_QPA_PLATFORM=offscreen python tools/gui_screenshots.py screenshots 1366x768 760x520
QT_QPA_PLATFORM=offscreen python tools/tutorial_frames.py   # if a screen of the tutorials changed
luci env install <program>
luci <layer> --backend <program> --dry-run -- <flags>
```

Compare the flags against the program's own `--help` (the tests do this for
DBSTEP, GoodVibes, AQME and ROBERT when their environments are installed).
