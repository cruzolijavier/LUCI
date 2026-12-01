# LUCI

LUCI (Layered Unified Computational Interfaces) brings many cheminformatics
programs together behind one command line and one desktop interface.

LUCI is organised in **layers named after what you get back**, not after the
internal steps a program takes:

| Layer | You get | Programs |
|---|---|---|
| **LUCI-STRUCT** | 3D structures | AQME CSEARCH, racerTS, MolSimplify, AQME CMIN, FAMEX MINIMA |
| **LUCI-THERMO** | Energies and thermochemistry | GoodVibes, ThermoMLIP, universal_thermoGNN |
| **LUCI-REACT** | Transition states and reaction profiles | TS-tools (GFN2-xTB, g-xTB, MLIP), FAMEX TS |
| **LUCI-FEAT** | Descriptors | AQME QDESCP, DBSTEP, Morfeus, Auto-QChem |
| **LUCI-PRED** | Models and predictions | ROBERT |
| **LUCI-DESIGN** | Next experiments | EDBO+, ScopeBO, BoReact |

A program that runs a whole pipeline (ThermoMLIP: SMILES → conformers → MLIP →
G) lives in the layer of its result. Every program also carries **tags**: the
inputs it accepts (SMILES, 3D structures, QM outputs, reactions, tables), its
cost (CPU, GPU, HPC, licensed software), whether it is a single run or a loop
with the lab, and the systems it runs on. The GUI's *What do you have?* filter
uses them to show only what you can run with the files you have.

The full, generated list is in [docs/programs.md](docs/programs.md).

## Installation

LUCI itself is light: pure Python plus the PySide6 interface.

```bash
python -m pip install ".[gui]"
luci-gui
```

Each program runs in **its own isolated environment**, created the first time
you use it (an *Install* button in the window, or `luci env install <program>`).
Environments are built with [pixi](https://pixi.sh). You do not need to install
pixi: if it is not on your PATH, LUCI downloads a pinned copy into its own
folder the first time. Every program has its own environment, so EDBO+ (torch
1.10, Python 3.9) and thermoGNN (torch 2, Python 3.11) live side by side, and
AQME and ROBERT never constrain each other. Each environment ships with a lock
file: everyone in the group installs exactly the same versions.

AQME 2.1 and ROBERT are installed from GitHub, so they need
[Git](https://git-scm.com/download/win) (default options) on Windows.

Environments, program sources and settings live in the LUCI folder:
`%LOCALAPPDATA%\LUCI` on Windows, `~/.local/share/luci` on Linux (change it with
the `LUCI_HOME` variable).

Developers who already use pixi get the same behaviour: LUCI uses the `pixi`
on the PATH and the same manifests.

## Command line

```bash
luci programs                         # every program, with its tags
luci programs --have smiles,table     # only what can start from these inputs
luci env list                         # environments and their state
luci env install dbstep               # create the environment a program needs
luci env uninstall dbstep             # delete it again (your files and results are kept)

luci <layer> --backend <program> [input] [--variant V] [--output-dir DIR] -- <program flags>
luci check molecules.csv              # check the CSV and the names without running anything
```

### Inputs

Every program that starts from molecules or structures takes them the same way:

- `--molecules mols.csv`: a CSV with the columns `smiles` and `code_name`, one
  molecule per row (other columns such as `charge` and `mult` are kept). The
  `code_name` becomes the name of each molecule's output files.
- `--molecule "CCO" --code-name ethanol`: one SMILES.
- `--structures folder/`: a folder of 3D structures (SDF, XYZ, MOL, MOL2, PDB,
  Gaussian .gjf/.com, Gaussian or ORCA outputs). LUCI always hands programs SDF
  files, converting the rest; structures programs write as XYZ also get an SDF copy.

Before the run LUCI checks the CSV (its columns, empty cells), the names (empty,
repeated, or with characters that break file names) and the structure files,
and says what is wrong and how to fix it. The SMILES themselves are passed on
as written: the programs check them. Files that are not SDF are converted with
Open Babel inside the program's environment. Errors stop the run;
`--skip-invalid` runs the rest. Without `--output-dir`, results go next to the
input. Tables (ROBERT, EDBO+, ScopeBO) are CSV files.

### Where the results go

Every run writes into `<results>/LUCI_<LAYER>/<Program>/`, and
`<results>/LUCI_<LAYER>/LUCI_data.dat` explains each run of that layer: program,
input, options, the exact command, exit code, duration, files written and the
inputs that gave no result. `<results>` is `--output-dir`, or the input's folder.

```
results/
├── LUCI_STRUCT/
│   ├── LUCI_data.dat
│   ├── AQME_CSEARCH/      conformers (the program's own output, unchanged)
│   └── AQME_CMIN/         xTB-optimized conformers
└── LUCI_FEAT/
    ├── LUCI_data.dat
    └── Morfeus/           morfeus_descriptors.csv
```

When the input is an earlier step's folder (`--structures results/LUCI_STRUCT/AQME_CSEARCH`),
the next step goes to the same `results/` folder, so a workflow stays side by side.
Running a program again reuses its folder (ROBERT's steps and the rounds of EDBO+
and ScopeBO need that), and adds a block to `LUCI_data.dat`.

Everything after `--` is passed to the program unchanged, with its own flag
names, so each program's documentation applies as is:

```bash
luci struct --backend aqme_csearch --molecules mols.csv -- --program rdkit --sample 25
luci struct --backend aqme_csearch --molecule "CCO" --code-name ethanol --output-dir results
luci feat   --backend dbstep --structures ligands/ -- --sterimol --vbur --atom1 1 --atom2 2
luci struct --backend racerts --structures ts_guesses/ -- --task ts --reacting_atoms "2 3 4"
luci struct --backend famex_minima --molecules mols.csv -- --backend aimnet2 --freq
luci react  --backend famex_ts --structures ts_guesses/ -- --method ts_local --freq
luci react  --backend famex_ts -- --method ts_cineb --reactant r.xyz --product p.xyz --name sn2
luci feat   --backend morfeus --structures conformers/ -- --descriptors "[sterimol,sasa]" --atom_1 1 --atom_2 2
luci thermo --backend goodvibes -- "outputs/*.log" -q --temp 353.15 --json thermo.json
luci react  --backend ts_tools --variant xtb -- --input-file reactions.txt --solvent water
luci design --backend edboplus -- --filename scope.csv --objectives "['yield']" --objective_mode "['max']"
```

`--dry-run` prints the exact command without running it.

### LUCI 0.1 commands

The commands of the first version keep working:

```bash
python -m luci --conf --aqme --input molecules.csv --program rdkit --sample 25   # -> struct / aqme_csearch
python -m luci --gopt --aqme --files "LUCI_STRUCT/AQME_CSEARCH/*.sdf" --program xtb   # -> struct / aqme_cmin
python -m luci --feat --aqme --files "LUCI_STRUCT/AQME_CMIN/*.sdf" --program xtb      # -> feat / aqme_qdescp
python -m luci --pred --robert --csv_name train.csv --y target --names code_name   # -> pred / robert --predict
luci conf --molsimplify --metal fe --ligands "['nh3']" --counts "[6]"     # -> struct / molsimplify
```

Saved workflows from LUCI 0.1 (`"module": "conf"`, `"backend": ...`) load in the
new interface.

## Workflows

Several programs in a row, in one project folder, with one command. LUCI hands each
step's results to the next one: 3D structures become the next program's
`--structures` input; descriptor tables go to ROBERT joined (by code_name) with the
measured values of the molecule CSV, conformers Boltzmann-averaged.

```bash
# Every chain from what you have to what you want, with the command for each
luci workflow --have smiles --want pred

# Run one: SMILES -> conformers -> descriptors -> model
luci workflow --molecules mols.csv --output-dir project \
    --step aqme_csearch --program rdkit --sample 10 \
    --step morfeus --descriptors "[sasa,dispersion]" \
    --step robert --y yield
```

Everything after `--step <program>` is that program's own flags. `--dry-run` shows what
each step would run. Results go to `project/LUCI_<LAYER>/<Program>/` as usual; every
step's block in `LUCI_data.dat` names the workflow, and `project/LUCI_workflows.dat`
keeps one block per workflow: the route, the whole command, each step (folder, input,
exit code) and every reference to cite. The chains LUCI allows are in
`luci/workflows.py` (`FLOW`). In the window: the **Workflows** button in the sidebar (or
**Build a workflow** on the home page) shows every route as a flow diagram, the chosen one
in orange, with each step's form, the command and Run.

## Graphical interface

- **Sidebar:** the six layers, each with what it delivers. With the input filter
  on, each layer shows how many of its programs match.
- **What do you have?** toggles above every layer page filter the program cards.
- **Program cards:** description, input tags (blue, like the filter), installation state and
  an Install button. A program that cannot run on this system has a red pill (*Linux / WSL only*).
- **Inputs:** a molecule CSV, one SMILES or a folder of structures. The CSV
  and the folder are checked as soon as they are chosen: a verdict and the
  list of problems with how to fix them.
- **Program pages:** a form built from the registry (only changed options are
  sent), a version selector for programs with several methods, a live command
  preview, run / stop, and a console. Banners say when an environment is
  missing, which external software is needed, or when a program cannot run on
  this system.
- **Uninstall:** every installed program has an *Uninstall* button on its card and on
  its page; it asks for confirmation, deletes only that program's environment
  and keeps your files and results.
- **Tools → Environments** lists every environment with install / update / uninstall.
- **Tools → Settings** holds what LUCI cannot install: Gaussian and ORCA folders,
  a g-xTB binary, a Hugging Face token for UMA weights, the default results
  folder, and a *restricted network* switch for firewalls.
- **Help → Tutorials** has three guided tours made of real screenshots: *Run a program*,
  *Build a workflow* and *Use the assistant*. *Play* moves on by itself (the part that
  matters is outlined), *Previous* / *Next* (or the arrow keys) go step by step, and
  *Read as manual* shows every step on one page.

## Assistant

The robot at the bottom right of the window opens **LUCI Assistant** (OpenAI,
model Luna). It knows LUCI, every program in it (generated from the registry,
so always current) and their upstream documentation (bundled from each
program's GitHub and the installed versions), and it sees the screen: it pays
special attention to the program you have open and tells you when something
does not fit. It can read your input files and logs, search the web (globe
button) and take dictation (microphone). With the small switch under the robot
on (*Control*), it fills the forms for you: input, options, method, advanced
flags, output folder; it only runs or installs when you ask.

Paste the OpenAI key in **Tools → Settings → OpenAI API key**, or save it in a
file `openai_key.txt` in the LUCI folder (next to this README) so everyone using
that folder shares it. `openai_key.txt` is ignored by git: a key pushed to a
public GitHub repository is revoked automatically by OpenAI.

## Windows executable

Double-click `packaging\build_exe.bat` (Python 3.11+ needed only on the computer that builds it). It makes
`dist\LUCI\` (`LUCI.exe`, the window; `luci-cli.exe`, the command line the window runs; `_internal\`)
and `dist\LUCI_windows.zip` to share. Whoever receives it unzips it anywhere and opens `LUCI.exe`:
no Python needed. The program environments are not inside; LUCI installs them with pixi on first
use (internet needed, as in a normal install).

The OpenAI key LUCI uses on the building computer (Tools > Settings or `openai_key.txt`) is packed
into the executable, so the assistant works for everyone who gets it, and their use is charged to
that key. Anyone can extract it from the executable. A user's own key in Tools > Settings takes
precedence. Rebuild after changing LUCI or the key.

## macOS and Linux executables

Every release (tag `vX.Y.Z`, see `publish.ps1`) is built by GitHub Actions for the three systems. The run
shows three jobs, **LUCI_Windows**, **LUCI_MacOS** and **LUCI_Linux**, and the release has the three
downloads:

| System | Download | Open it |
|---|---|---|
| Windows | `LUCI_windows.zip` | unzip, open `LUCI.exe` |
| macOS (Apple silicon) | `LUCI_macos.zip` | unzip, open `LUCI.app`. The app is not signed with an Apple developer certificate, so the first time use right-click > Open (or `xattr -dr com.apple.quarantine LUCI.app`) |
| Linux (64 bit) | `LUCI_linux.tar.gz` | `tar xzf LUCI_linux.tar.gz`, run `LUCI/LUCI` (Qt needs the usual desktop libraries, e.g. `libxcb-cursor0` on Ubuntu) |

To build on your own Mac or Linux machine run `packaging/build_unix.sh`. The in-app "Update LUCI"
button works on Windows only for now; on macOS and Linux download the new release by hand.

## Platform notes

LUCI targets Windows laptops and Linux machines. Some programs are Linux only
(TS-tools, ThermoMLIP, CREST inside AQME); on Windows they are marked
*Linux / WSL only* and cannot be installed. TS-tools g-xTB, TS-tools MLIP and
BoReact are registered but marked *Coming soon* until their code is public.

## Development

```bash
python -m pip install -e ".[dev]"
python -m pytest -m "not programs"          # fast tests (about a minute)
python -m pytest -m programs                # real runs of every installed program
QT_QPA_PLATFORM=offscreen python tools/gui_screenshots.py screenshots   # every screen at 4 sizes
QT_QPA_PLATFORM=offscreen python tools/tutorial_frames.py               # redraw Help > Tutorials
python tools/gen_programs_doc.py                                        # refresh docs/programs.md
```

### Tests

`tests/programs/` runs every program for real, the way a user would
(`luci <layer> --backend <program> ...` in its pixi environment), on real inputs in
`tests/programs/inputs/` (molecule CSVs, SDF/MOL/XYZ/Gaussian structures, Gaussian
outputs, a regression table) and checks the results: atoms and charges of the
conformers, GFN2-xTB energies, Sterimol values against the literature and between
DBSTEP and Morfeus, FAMEX minima, transition states and IRC, GoodVibes free energies,
ROBERT's predictions, EDBO+ and ScopeBO rounds, and the `LUCI_<LAYER>/<Program>` layout with its `LUCI_data.dat`. A program
whose environment is not installed is skipped (`luci env install <program>` first).
`tests/test_program_coverage.py` fails if a program has no real-run test or no CI job.

CircleCI (`.circleci/config.yml`) runs the fast tests and one job per group of
programs on every push; the groups are in `tools/ci_programs.py`, and
`python tools/ci_programs.py install aqme && python tools/ci_programs.py test aqme`
reproduces a job locally. TS-tools (needs Gaussian 16) and ThermoMLIP (needs a
Hugging Face token) only run when their pipeline parameter is set.

See [docs/architecture.md](docs/architecture.md) and
[docs/adding_a_program.md](docs/adding_a_program.md).
