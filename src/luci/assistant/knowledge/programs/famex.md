# FAMEX: upstream documentation

Source: https://github.com/rlaplaza-lab/famex (docs: https://famex.readthedocs.io/en/latest/)

## How LUCI runs FAMEX

- Two programs, one environment (`famex`: Python 3.12, famex 0.3.1 from PyPI with UMA/fairchem, AIMNet2 (PyTorch), Orb v3 (orb-models 0.6.2), PET-MAD (upet), GFN2-xTB through tblite 0.6 from conda-forge, RDKit and Open Babel). MACE and SO3LR are not installed (MACE conflicts with UMA on e3nn; SO3LR is not on PyPI). OrbMol-v2 is not available (orb-models 0.7 conflicts with fairchem). About 6 GB on Linux (CUDA libraries), 2 GB on Windows.
- **FAMEX MINIMA** (LUCI-STRUCT, key `famex_minima`): geometry optimization to a minimum (`famex minima --strategy local`). Inputs: molecules (CSV with smiles and code_name, or one SMILES; FAMEX builds the 3D structure with RDKit ETKDGv3 by default) or a folder of 3D structures (LUCI hands them over as SDF; every structure of every file is optimized, so a CSEARCH ensemble gives one result per conformer, or only the first with "Structures per file: Only the first").
- **FAMEX TS** (LUCI-REACT, key `famex_ts`): transition states and reaction paths. Method `ts_local` (TS optimization from a guess) and `path_irc` (IRC from a TS) take a folder of 3D structures, one run per structure. `ts_interpolate`, `ts_cineb`, `ts_growing_string`, `ts_dhs` (Dewar-Healy-Stewart), `path_neb`, `path_cineb` and `path_interpolate` take the input "Reactant and product": two single files (any format LUCI reads, converted to SDF first; Gaussian/ORCA outputs give their last geometry, charge and multiplicity) with the same atoms in the same order. Without an output folder, results go next to the reactant.
- LUCI's runner calls FAMEX's own command line once per molecule/structure, in one Python process (the potential is loaded once). Each result is `<name>_famex_<method>.xyz` (for example `ethanol_famex_minima_local.xyz`, `ts1_famex_ts_local.xyz`, `rxn_famex_path_neb.xyz`); minima and transition states get an SDF copy (paths do not: they are trajectories, one frame per image). With Frequencies, `<name>_famex_<method>.json` holds FAMEX's full frequency analysis.
- `famex_results.csv` (in LUCI_STRUCT/FAMEX_MINIMA or LUCI_REACT/FAMEX_TS) has one row per run: name, method, backend, status (ok, failed, not converged, "not a TS (n imaginary)", "not a minimum (n imaginary)"), converged, steps, energy_eV and energy_Eh, n_imaginary and imaginary_cm-1 (with Frequencies), G_correction_eV and G_Eh (= E + free-energy correction), and for paths highest_image, barrier_kcal_mol (highest image minus the first) and reverse_barrier_kcal_mol (minus the last). Running again replaces the rows with the same name and method.
- Options: Potential (UMA default, AIMNet2, Orb v3, PET-MAD, GFN2-xTB), Model / checkpoint, UMA task (omol default), Device (automatic / CPU / CUDA), Charge / multiplicity (empty = from the structure, the CSV columns or the SMILES), Force threshold (0.05 eV/Angstrom), Maximum steps, Optimizer, Constraints (FAMEX syntax, 0-based atoms: "fix 0,1; harmonic_bond 2,3 k=5.0"), Frequencies, Temperature, Remove spurious imaginary modes (--cleanup-frequencies), Write mode animations, Save the optimization history, No symmetry, Optimizer settings (--optimizer-kw), Finite-difference Hessian, Detailed log. FAMEX TS adds Method, Images (--npoints), Interpolation, Spring constant, Images (growing string), Step size, Distance threshold, IRC direction, Require a true TS, TS optimizer settings (--ts-kw), and Reactant / Product / Name for the pair input.
- UMA's weights are gated on Hugging Face: the token in Tools > Settings must have access to facebook/UMA (LUCI passes it as HF_TOKEN). AIMNet2, Orb and PET-MAD download their weights the first time (internet needed once). GFN2-xTB (tblite) needs nothing and runs on CPU only; it uses finite-difference Hessians, so frequencies and TS searches are slow with it.
- CLI examples: luci struct --backend famex_minima --molecules mols.csv -- --backend aimnet2 --freq ; luci react --backend famex_ts --structures ts_guesses/ -- --method ts_local --freq ; luci react --backend famex_ts --structures results/LUCI_REACT/FAMEX_TS -- --method path_irc ; luci react --backend famex_ts -- --method ts_cineb --reactant r.xyz --product p.xyz --name sn2 --npoints 11
- AQME CMIN also uses FAMEX internally (conformer optimization with AQME's duplicate and energy filters). FAMEX MINIMA gives direct access to FAMEX for any structure, with frequencies and free energies.


## famex/README.md

# FAMEX: Fast Mechanistic Explorer

**FAMEX** is a command-line and Python API for molecular geometry optimization with machine learning potentials. It supports minima optimization, transition state searches, and reaction path calculations.

[![Documentation Status](https://img.shields.io/readthedocs/famex)](https://famex.readthedocs.io/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![PyPI](https://img.shields.io/pypi/v/famex.svg)](https://pypi.org/project/famex/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

## Quick Start

### Installation

```bash
pip install famex
# Or from source:
git clone https://github.com/rlaplaza-lab/famex.git && cd famex && pip install -e .
```

Install a machine learning backend separately. When `--model-name` is omitted, each backend keyword loads the checkpoint below:

| Backend | Installation | Default checkpoint | Notes |
|---------|--------------|--------------------|-------|
| `aimnet2` | `pip install torch` | `aimnet2` → `aimnet2_wb97m_0` | torch only; no `e3nn` conflict; analytical Hessian |
| `uma` | `pip install "fairchem-core>=2.25.0"` or `pip install famex[uma]` | `uma-s-1p2` | Default CLI/`Explorer` backend (task `omol`); analytical Hessian; see [UMA tasks](https://famex.readthedocs.io/en/latest/USER_GUIDE.html#uma-task-heads-and-fine-tunes) |
| `mace` | `pip install mace-torch` | `mace-omol-0` | Conflicts with UMA; analytical Hessian |
| `orb` | `pip install "orb-models>=0.7.0"` or `pip install famex[orb]` | `orb-v3-conservative-omol` | Also `orbmol-v2`; Python 3.12+; analytical Hessian for conservative models; finite-difference otherwise |
| `so3lr` | `git clone https://github.com/general-molecular-simulations/so3lr.git && cd so3lr && pip install .` | `so3lr.So3lrCalculator` | Not on PyPI. Analytical Hessian via JAX. `--model-name` and `--model-path` are not passed through |
| `pet` | `pip install upet` or `pip install famex[pet]` | `pet-mad-s` | PET-MAD potential; analytical Hessian |

Optional classical quantum chemistry, CPU only: `tblite` (`pip install tblite`, default method `GFN2-xTB`, finite-difference Hessians) and `pyscf` (`pip install famex[pyscf]`, default `b3lyp-d3bj/def2-svp`, analytical Hessian). Both reject `--device cuda`.

SMILES and PubChem are optional structure inputs (not separate CLI modes). Install an embedder and pass SMILES or `pubchem:NAME` / `cid:` / a numeric CID to `minima`, `ts`, or `path`:

```bash
pip install famex[smiles]   # UFF distance geometry (default --embedder)
pip install famex[rdkit]    # RDKit ETKDGv3
famex minima --strategy local "CCO" --backend aimnet2
famex minima --strategy local "CCO" --embedder rdkit --backend aimnet2
famex minima --strategy local pubchem:aspirin --backend aimnet2
```

Python 3.11+. UMA and MACE conflict on `e3nn`; use separate environments.

### Your First Optimization

**Command Line:**
```bash
# Create a test structure
echo "3
Water
O 0.0 0.0 0.0
H 0.0 0.0 1.0
H 0.0 1.0 0.0" > water.xyz

# Optimize it (default backend is uma; use aimnet2 for torch-only install)
famex minima --strategy local water.xyz
# famex minima --strategy local water.xyz --backend aimnet2
```

**Python API:**
```python
import famex

# Load and optimize
explorer = famex.Explorer.from_file("water.xyz", backend="aimnet2", target="minima", strategy="local")
result = explorer.run(fmax=0.05, steps=1000)

# Save results
explorer.save_structure(result["optimized_atoms"], "water_optimized.xyz")
print(f"Final energy: {result['optimized_atoms'].get_potential_energy():.6f} eV")
```

## Key Features

- Multiple machine learning backends (UMA, AIMNet2, MACE, SO3LR, Orb, PET); optional xTB/DFT via TBLite/PySCF
- CUDA for the machine-learning backends (`tblite` and `pyscf` are CPU-only)
- Target/strategy commands (`minima`, `ts`, `path`)
- Transition-state strategies: local, interpolate, CI-NEB, DHS, growing string
- Path strategies: NEB, CI-NEB, IRC, interpolate
- Frequency analysis, thermodynamics, and vibrational-mode XYZ animations
- Command-line and Python API
- Geometry files via the Atomic Simulation Environment (ASE): XYZ, CIF, PDB, and others
- SMILES / PubChem as structure inputs (`pip install famex[smiles]` or `famex[rdkit]`; use `pubchem:NAME`, `cid:`, or a numeric CID)

## Examples

Runnable demos and benchmarks: **[examples/README.md](examples/README.md)**.

```bash
# Transition state search
famex ts --strategy interpolate reactant.xyz --product product.xyz

# NEB reaction path
famex path --strategy neb reactant.xyz product.xyz --npoints 11

# IRC from transition state
famex path --strategy irc ts.xyz --direction both
```

## Community and Support

- **GitHub Repository**: [https://github.com/rlaplaza-lab/famex](https://github.com/rlaplaza-lab/famex)
- **Issues**: [Report bugs and request features](https://github.com/rlaplaza-lab/famex/issues)
- **License**: MIT License

## Citation

```bibtex
@software{famex2026,
  title={FAMEX: Fast Mechanistic Explorer},
  author={FAMEX Development Team},
  year={2026},
  url={https://github.com/rlaplaza-lab/famex}
}
```

## famex/docs/USER_GUIDE.md

# User Guide

Reference for CLI, Python API, and backends.

## Core Concepts

```{list-table}
:class: fit-table nowrap-col2
:header-rows: 1

* - Target
  - Strategy
  - Description
* - `minima`
  - `local`
  - Direct local optimization
* - `minima`
  - `interpolate`
  - Minima from interpolated path
* - `ts`
  - `local`
  - Local transition-state (TS) search
* - `ts`
  - `interpolate`
  - TS guess from Image-Dependent Pair Potential (IDPP) interpolation + local refinement
* - `ts`
  - `cineb`
  - IDPP path, energy-weighted Climbing-Image Nudged Elastic Band (CI-NEB; looser band `fmax`), then local TS refinement
* - `ts`
  - `dhs`
  - Dewar–Healy–Stewart (DHS) two-image bracket + local TS refinement
* - `ts`
  - `growing_string`
  - Double-ended growing string method (DE-GSM)
* - `path`
  - `neb`
  - Nudged Elastic Band (NEB) path optimization
* - `path`
  - `cineb`
  - CI-NEB path optimization
* - `path`
  - `irc`
  - Intrinsic Reaction Coordinate (IRC) path from transition state
* - `path`
  - `interpolate`
  - Generate path only (no optimization)
```

## Installation

```bash
pip install famex
# Or from source:
git clone https://github.com/rlaplaza-lab/famex.git && cd famex && pip install -e .

# UMA backend (CLI and Explorer default):
pip install famex[uma]
# equivalent to: pip install "fairchem-core>=2.25.0"

# Development / testing:
pip install -e ".[dev,uma]"
```

Install commands are in the [README](https://github.com/rlaplaza-lab/famex#readme). Checkpoints are in [Default models](#default-models).

Python 3.11+. UMA and MACE need separate environments ([Dependency Conflicts](#dependency-conflicts)).

CLI and `Explorer` default to `uma`, checkpoint `uma-s-1p2`, task `omol`. `--backend aimnet2` needs only `torch` and loads `aimnet2_wb97m_0`.

## CLI Reference

Structure inputs for `minima`, `ts`, and `path` can be a geometry file, a SMILES string, `pubchem:NAME`, `cid:`, or a bare numeric CID. A bare non-numeric name on those commands is treated as SMILES. Use `--embedder pysmiles` (default, `pip install famex[smiles]`) or `--embedder rdkit` (`pip install famex[rdkit]`) when coordinates are built from SMILES.

### Global Options

`minima`, `ts`, and `path` share these options. `famex cache` does not take them. `--freq`, `--temperature`, `--cleanup-frequencies`, and the vibrational-mode animation flags apply to `minima` and `ts` only.

```{list-table}
:class: options-table
:header-rows: 1

* - Option
  - Default
  - Description
* - `--backend`
  - `uma`
  - Backend: `uma`, `aimnet2`, `mace`, `orb`, `so3lr`, `tblite`, `pet`, `pyscf`, `mock`
* - `--model-name`
  - backend default
  - Override model (see [Default models](#default-models) when omitted)
* - `--model-path`
  - `None`
  - Path to model file (if applicable)
* - `--device`
  - `None`
  - `cpu` or `cuda`. Omitted: CUDA when PyTorch sees a GPU, otherwise CPU. `tblite` and `pyscf` stay on CPU and reject CUDA
* - `--task-name`
  - `omol` (UMA)
  - UMA task head: `omol`, `omat`, `omc`, `oc20`, `oc25`, `odac`, `oc22` (ignored for other backends)
* - `--dftd3-functional`
  - `None`
  - Optional FairChem DFT-D3(BJ) wrap for UMA: `r2scan` or `pbe`
* - `--default-charge`
  - `0`
  - Default molecular charge
* - `--default-spin`
  - `1`
  - Default spin multiplicity (use `0` for non-`omol` UMA tasks)
* - `--local-optimizer`
  - `default`
  - Local optimizer: `default`, `lbfgs`, `bfgs`, `fire`, `sella`, `sella-analytical`, `trust-krylov`, `trust-ncg`, `trust-exact`, `newton-cg`, `rfo`. `default` selects `lbfgs` for minima and path, and `rfo` for TS. `newton-cg` is minima-only.
* - `--optimizer-kw`
  - `None`
  - Optimizer kwargs as key=value, repeatable
* - `--ts-kw`
  - `None`
  - TS optimizer kwargs as key=value, repeatable
* - `--constraints`
  - `None`
  - Constraints spec string; e.g., `'fix 0,1; harmonic_bond 2,3 k=5.0; fixinternals_bond 4,5 value=1.25'`
* - `--verbose`, `-v`
  - `0` (quiet)
  - `0` quiet / `1` normal / `2+` debug. Same scale as `Explorer(verbose=…)`; CLI default is `0`, Python default is `1`.
* - `--temperature`
  - `298.15`
  - `minima` and `ts` only. Temperature in Kelvin for thermodynamic calculations
* - `--dry-run`
  - `False`
  - Validate inputs and show strategy selection without running
* - `--no-symmetry`
  - off (symmetry on)
  - Disable point-group detection and force/Hessian symmetrization (libmolsymm)
* - `--point-group`
  - `None`
  - Enforce this point group (e.g. `C2v`). Projects input geometry onto the group within `--symmetry-tolerance`, or errors if incompatible
* - `--symmetry-tolerance`
  - `1e-3`
  - libmolsymm primary geometry tolerance in Å
* - `--freq`, `--frequencies`
  - `False`
  - `minima` and `ts` only. Perform frequency analysis after optimization (includes thermodynamic properties)
* - `--write-modes`
  - `False`
  - `minima` and `ts` only. Write each vibrational mode as a multi-frame XYZ animation. Implies `--freq`
* - `--modes`
  - `all`
  - `all` or `imaginary`. Which modes `--write-modes` animates. `imaginary` keeps frequencies below -50 cm⁻¹. Ignored when `--mode-index` is set
* - `--mode-index`
  - `None`
  - Vibrational mode index to write. Repeatable. Overrides `--modes`
* - `--mode-frames`
  - `20`
  - Frames in each mode animation
* - `--mode-amplitude`
  - `0.3`
  - Largest atomic displacement in each animation, in angstroms
* - `--cleanup-frequencies`
  - `False`
  - `minima` and `ts` only. After optimization, Hessian cleanup until there are 0 (minimum) or 1 (TS) relevant imaginary frequencies
* - `--force-finite-diff-hessian`
  - `False`
  - Force finite-difference Hessians for TS optimizers and frequency calculations. When disabled (default), backends with analytical Hessian support (`uma`, `mace`, `aimnet2`, `orb` conservative models, `pet`, `so3lr`, `pyscf`) use the analytical Hessian automatically. `tblite` and non-conservative Orb models fall back to finite differences.
```

### Minima Optimization

Optimize molecular structures to find energy minima.

#### Options

```{list-table}
:class: options-table
:header-rows: 1

* - Option
  - Default
  - Description
* - `INPUT`
  - required
  - Geometry file, SMILES, `pubchem:NAME`, `cid:2244`, or a bare numeric CID. A missing path that looks like a file is an error. A bare name is SMILES, not a PubChem lookup. (positional)
* - `--strategy`
  - `local`
  - Optimization strategy: `local`, `interpolate`
* - `--product`
  - `None`
  - Product geometry, SMILES, or PubChem (`pubchem:NAME`, `cid:`, or a bare CID) for interpolate
* - `--embedder`
  - `pysmiles`
  - SMILES 3D method: `pysmiles` or `rdkit`
* - `--output`
  - auto
  - Output optimized XYZ path. Replaces only the default file
* - `--history`
  - `False`
  - Also write the optimizer step history
* - `--fmax`
  - `0.05`
  - Convergence threshold
* - `--steps`
  - `1000`
  - Max optimization steps
* - `--npoints`
  - `11`
  - Number of interpolation points (interpolate strategy only)
* - `--interp`
  - `geodesic`
  - Interpolation method: `linear`, `geodesic`, `idpp`
```

#### Examples

```bash
# Basic local optimization
famex minima --strategy local molecule.xyz

# With specific backend and convergence
famex minima --strategy local molecule.xyz --backend aimnet2 --fmax 0.01

# Two-ended minima search via interpolation
famex minima --strategy interpolate reactant.xyz --product product.xyz --npoints 21

# With constraints
famex minima --strategy local molecule.xyz --constraints "fix 0,1,2"

# Dry run to check strategy selection
famex minima --strategy local molecule.xyz --dry-run

# Animate every vibrational mode (also runs the frequency analysis)
famex minima --strategy local molecule.xyz --write-modes
```

#### Output Files

The default file follows the target. `local` omits the strategy name.

- Local optimization: `{input}.minima.xyz` (one structure)
- Interpolate optimization: `{input}.minima.interpolate.xyz` (one optimized minimum per image)

`--history` also writes optimizer steps: `{input}.minima_trajectory.xyz` or `{input}.minima.interpolate_trajectory.xyz`. Frames from an interpolated minima search are tagged with `image` and `step` in the XYZ comment.

`--write-modes` writes one multi-frame XYZ per mode under `{output_stem}_modes/` (e.g. `water.minima_modes/mode_000_1234.5cm-1.xyz`). Frame 0 is the optimized geometry; peak displacement is `--mode-amplitude`. Interpolated minima use an `image{i}_` prefix and skip images without frequency analysis.

### Transition State Optimization

Find and optimize transition state structures.

#### Options

```{list-table}
:class: options-table
:header-rows: 1

* - Option
  - Default
  - Description
* - `INPUT`
  - required
  - Geometry file, SMILES, `pubchem:NAME`, `cid:2244`, or a bare numeric CID. A missing path that looks like a file is an error. A bare name is SMILES, not a PubChem lookup. (positional)
* - `--strategy`
  - `local`
  - Optimization strategy: `local`, `interpolate`, `cineb`, `growing_string`, `dhs`
* - `--product`
  - `None`
  - Product geometry, SMILES, or PubChem (`pubchem:NAME`, `cid:`, or a bare CID) for interpolate/cineb/growing_string/dhs
* - `--embedder`
  - `pysmiles`
  - SMILES 3D method: `pysmiles` or `rdkit`
* - `--output`
  - auto
  - Output TS XYZ path. Replaces only the default file
* - `--history`
  - `False`
  - Also write the search path and the local TS optimizer history
* - `--fmax`
  - `0.05`
  - Convergence threshold for local TS refinement
* - `--steps`
  - strategy default
  - Max optimization steps. `1000` for local, interpolate, and cineb; `200` for growing_string and dhs
* - `--npoints`
  - strategy default
  - Images: `11` for interpolate and cineb; `15` for growing_string
* - `--interp`
  - `idpp`
  - Interpolation method (interpolate/cineb; default IDPP)
* - `--spring-constant`
  - `5.0`
  - Upper spring constant for energy-weighted CI-NEB (`cineb`)
* - `--max-images`
  - `None`
  - Growing-string image count. Overrides `--npoints`. When both are omitted, growing string uses 15
* - `--distance-threshold`
  - strategy default
  - growing_string: 0.1; dhs `dist_tol`: 0.5
* - `--step-size`
  - strategy default
  - growing_string: 0.1; dhs `large_step`: 0.2
* - `--dhs-small-step`
  - `0.05`
  - DHS small step when images are close
* - `--dhs-switch-thresh`
  - `1.5`
  - DHS distance below which small_step is used
* - `--require-ts/--allow-ts`
  - `--allow-ts`
  - For all `famex ts` strategies: raise unless the result is vibrationally a first-order saddle (exactly one imaginary mode). For growing string, whether the two sides formally met does not affect this check.
```

#### Examples

```bash
# Basic local TS optimization
famex ts --strategy local ts_guess.xyz

# With frequency analysis
famex ts --strategy local ts_guess.xyz --freq

# Animate the imaginary mode
famex ts --strategy local ts_guess.xyz --write-modes --modes imaginary

# With custom optimizer
famex ts --strategy local ts_guess.xyz --local-optimizer rfo --fmax 0.02

# TS from IDPP interpolation
famex ts --strategy interpolate reactant.xyz --product product.xyz

# With custom settings
famex ts --strategy interpolate reactant.xyz --product product.xyz --npoints 15 --interp idpp

# CI-NEB TS guess (IDPP + energy-weighted springs, looser band fmax)
famex ts --strategy cineb reactant.xyz --product product.xyz

# Dewar–Healy–Stewart bracket
famex ts --strategy dhs reactant.xyz --product product.xyz

# Growing string method
famex ts --strategy growing_string reactant.xyz --product product.xyz --npoints 20 --step-size 0.1

# Strict validation (raises unless vibrationally a first-order saddle)
famex ts --strategy local ts_guess.xyz --require-ts
famex ts --strategy growing_string reactant.xyz --product product.xyz --require-ts

# Interpolated TS with frequency analysis
famex ts --strategy interpolate reactant.xyz --product product.xyz --freq
```

#### Output Files

The default file is always the single optimized saddle.

- Local TS: `{input}.ts.xyz`
- Interpolated TS: `{input}.ts.interpolate.xyz`
- CI-NEB TS: `{input}.ts.cineb.xyz`
- DHS TS: `{input}.ts.dhs.xyz`
- Growing string TS: `{input}.ts.growing_string.xyz`

`--history` also writes:

- Local optimizer steps: `{input}.ts_trajectory.xyz`, or `{input}.ts.{strategy}_trajectory.xyz` for the refinement inside another TS method
- The search geometry that is not the default file: `{input}.ts.{strategy}_path.xyz` (interpolation guess, CI-NEB band, DHS bracket images, or the growing-string path from reactant to product)

`--write-modes` writes the same mode animations as `minima`, in a directory beside the TS geometry file (`{output_stem}_modes/`).

### Reaction Path Optimization

Generate and optimize reaction pathways.

#### Options

```{list-table}
:class: options-table
:header-rows: 1

* - Option
  - Default
  - Description
* - `STRUCTURES...`
  - required
  - One or more endpoints. Each may be a geometry file, a SMILES string, `pubchem:NAME`, `cid:2244`, or a bare numeric CID. A bare name is SMILES. A single multi-frame XYZ is used as the path guess. Endpoints must have the same number of atoms. (positional)
* - `--strategy`
  - `neb`
  - Path optimization strategy: `interpolate`, `neb`, `cineb`, `irc`
* - `--embedder`
  - `pysmiles`
  - SMILES 3D method: `pysmiles` or `rdkit`
* - `--output`
  - auto
  - Output trajectory XYZ path. Replaces only the default file
* - `--history`
  - `False`
  - Also write the NEB or CI-NEB iteration history, or IRC forward and reverse branches
* - `--fmax`
  - `0.05`
  - Convergence threshold
* - `--steps`
  - strategy default
  - Max optimization steps. `1000` for neb and cineb; `100` for irc. interpolate does not optimize
* - `--npoints`
  - `11`
  - Number of images in path
* - `--interp`
  - `geodesic`
  - Initial interpolation method
* - `--spring-constant`
  - `5.0`
  - Spring constant for NEB/CI-NEB (same default as the Python strategies)
* - `--step-size`
  - `0.1`
  - IRC step size in amu^(1/2) Å (IRC only)
* - `--direction`
  - `both`
  - Direction: `forward`, `backward`, `both` (IRC strategy only)
```

#### Examples

```bash
# Raw interpolation (two structures)
famex path --strategy interpolate reactant.xyz product.xyz

# NEB path optimization (two structures)
famex path --strategy neb reactant.xyz product.xyz

# NEB with multiple intermediate structures
famex path --strategy neb reactant.xyz intermediate.xyz product.xyz --npoints 11

# CI-NEB path optimization
famex path --strategy cineb reactant.xyz product.xyz

# IRC from transition state (single structure)
famex path --strategy irc ts.xyz --direction both
```

#### Output Files

The default file is the path from one end to the other. NEB, CI-NEB, and interpolation run from reactant to product. IRC with `--direction both` is the reversed backward branch, then the transition state, then the forward branch. A one-sided IRC writes that side plus the transition state under the same default name.

- Interpolation: `{input}.path.interpolate.xyz`
- NEB: `{input}.path.neb.xyz`
- CI-NEB: `{input}.path.cineb.xyz`
- IRC: `{input}.path.irc.xyz`

`--history` also writes `{input}.path.neb_trajectory.xyz` or `{input}.path.cineb_trajectory.xyz` (one frame per image per iteration, with `iteration` and `image` in the XYZ comment), and `{input}.path.irc_forward.xyz` / `{input}.path.irc_reverse.xyz` for the IRC branches that were followed.

### Cache Management

Manages the on-disk model cache (downloaded checkpoints for any backend that uses it). Calculator instances are cached separately in memory for the session.

```bash
famex cache info              # Show cache directory, size, and cached models
famex cache verify            # Checksum-verify cached model files
famex cache clear             # Clear entire cache (prompts for confirmation)
famex cache clear --model M   # Clear one model entry
famex cache clear --yes       # Skip confirmation prompt
```

### Structure Inputs (File, SMILES, PubChem)

`famex minima`, `famex ts`, and `famex path` accept a geometry file, a SMILES string, `pubchem:NAME`, `cid:2244`, or a bare numeric CID anywhere a structure is expected (including `--product` and path endpoints). A bare non-numeric name is SMILES, not a PubChem lookup. Endpoints of one calculation must have the same number of atoms.

When the input is SMILES (or PubChem has no 3D conformer), coordinates are built internally. `--embedder` selects the method:

```{list-table}
:class: fit-table nowrap-col2
:header-rows: 1

* - Embedder
  - Install
  - What it does
* - `pysmiles` (default)
  - `pip install famex[smiles]`
  - Universal Force Field (UFF) distance geometry, then a short UFF-like cleanup
* - `rdkit`
  - `pip install famex[rdkit]`
  - RDKit ETKDGv3 distance-geometry embedder
```

Either result is a starting geometry: pass it straight into optimization (for example `famex minima`).

```bash
famex minima --strategy local "CCO" --backend aimnet2 --embedder pysmiles
famex minima --strategy local "CCO" --embedder rdkit --backend aimnet2
famex minima --strategy local pubchem:aspirin --backend aimnet2
famex minima --strategy local cid:2244 --backend aimnet2
```

```python
from famex import Explorer, smiles_to_atoms
from famex.io.geometry import Geometry

geom = smiles_to_atoms("CCO")
rdkit_geom = smiles_to_atoms("CCO", embedder="rdkit")
explorer = Explorer.from_smiles(
    "CCO", backend="uma", target="minima", strategy="local", embedder="pysmiles"
)
pubchem_geom = Geometry.from_pubchem("aspirin")
explorer = Explorer.from_pubchem("aspirin", backend="uma", target="minima", strategy="local")
```

Limits of the pysmiles embedder:

- Four-coordinate centers are embedded as tetrahedral. Square-planar versus tetrahedral, and octahedral chirality, are not in ordinary SMILES.
- Write metal charges and ligand bonds explicitly. Dative `A->B` is not OpenSMILES; use a normal bond, with charge separation when you need it (`[C-]#[O+]`).
- No periodic crystals. Dot-disconnected fragments (salts) are embedded separately and placed at a van der Waals contact.
- 1–4 distances use generic cis/gauche/trans windows, not element-specific torsion terms. `@` / `@@` and `/` `\` stereo are enforced when the SMILES contains them.

RDKit ETKDGv3 follows RDKit's own valence and UFF atom types. It can reject metal SMILES that the pysmiles path embeds, including `[Ni](C#[O])4`. Disconnected salts can be left on top of each other. The PubChem conformer is a computed model, not a crystal structure.

## Python API

### Explorer Class

```python
from famex import Explorer

explorer = Explorer(
    atoms,                     # Atoms or Sequence[Atoms]
    backend="uma",             # Backend name
    target="minima",           # Target: minima|ts|path
    strategy="local",          # Strategy: local|neb|cineb|interpolate|growing_string|dhs|irc
    device=None,               # Device: cpu|cuda (auto-detected if None)
    local_optimizer="default", # Optimizer (auto-selects based on target)
    default_charge=0,
    default_spin=1,
)
```

**Targets/Strategies:** see [Core Concepts](#core-concepts)

**Optimizers:** `default` selects `lbfgs` for minima and path, and `rfo` for TS. First-order: `lbfgs`, `bfgs`, `fire`. Second-order: `sella`, `sella-analytical`, `trust-krylov`, `trust-ncg`, `trust-exact`, `newton-cg`, `rfo`. `newton-cg` is minima-only.

### Key Methods

```python
# Run optimization
result = explorer.run(fmax=0.05, steps=1000, calculate_frequencies=False)

# Keep optimizer steps and search paths on the result. Write them with
# famex.io.run_output.write_run_outputs(..., history=True).
result = explorer.run(record_history=True)

# Load from file
explorer = Explorer.from_file("molecule.xyz", backend="uma", target="minima")
explorer = Explorer.from_smiles("CCO", backend="uma", target="minima", strategy="local")

# Calculate frequencies (after optimization or on any structure)
freq_result = explorer.calculate_frequencies(atoms=None, delta=0.01, method="auto")
# TS check: freq_result["is_ts"] or freq_result["ts_analysis"]["n_imaginary_frequencies"] == 1

# Save results
explorer.save_structure(result["optimized_atoms"], "output.xyz")
path = result.get("trajectory", result["optimized_atoms"])
explorer.save_trajectory(path, "path.xyz")

# One multi-frame XYZ per mode. which="imaginary" keeps frequencies below -50 cm⁻¹.
# famex.io.write_vibrational_modes writes the same files without an Explorer.
explorer.save_vibrational_modes(freq_result, "water.minima_modes")
```

### Run Result Keys

Strategy results always include `optimized_atoms` and `strategy`. Common optional keys:

```{list-table}
:class: fit-table
:header-rows: 1

* - Key
  - When present
* - `optimized_atoms`
  - Single `Atoms` (minima/TS) or `list[Atoms]` (path, and minima interpolation)
* - `trajectory`
  - End-to-end path for `neb`, `cineb`, `irc`, `interpolate`, and growing string
* - `optimization_trajectory`
  - Optimizer steps, or NEB/CI-NEB iteration frames, when `record_history=True`
* - `search_path`
  - TS search band or string when `record_history=True`. Growing string also keeps the string on `trajectory`
* - `forward_path`, `backward_path`
  - IRC branches
* - `converged`, `steps_taken`
  - After optimization. Path NEB/CI-NEB: the band reached `fmax` (images are still returned). `ts` CI-NEB and growing string: the local refinement
* - `frequency_analysis`
  - When `calculate_frequencies=True` or `--freq` (also computed when `--require-ts` needs frequencies)
* - `ts_validation`
  - When `validate_ts=True` (soft check; does not raise). CLI `--require-ts` / `run(require_ts=True)` raises instead of only attaching this key
```

### Frequencies and Thermochemistry

`--freq` and `calculate_frequencies=True` attach `frequency_analysis`. Frequencies are in cm⁻¹, with imaginary modes negative. `zero_point_energy` is the harmonic value in eV. Imaginary and zero modes are omitted from the vibrational sums.

```python
from famex.analysis import ThermodynamicProperties

thermo = ThermodynamicProperties(
    freq["frequencies"],
    optimized,
    temperature=298.15,
    pressure=101325.0,
    method="rrho",
    solvent="none",
)
props = thermo.calculate_complete_thermodynamics(energy=energy)
```

`pressure` is in pascal (default 1 atm). `method` is `rrho`, `grimme`, or `truhlar`. `freq_scale_factor` (default 1) is applied before the zero-point energy, vibrational entropy, and heat capacity. `gibbs_free_energy` is the enthalpy minus temperature times entropy, in eV. `free_energy_correction` is that value minus the electronic energy.

```{list-table}
:class: fit-table
:header-rows: 1

* - `method`
  - Vibrational treatment
* - `rrho`
  - Harmonic oscillator. `zpe` is the scaled zero-point energy; `enthalpy_vib` is the thermal part
* - `truhlar`
  - Same energy as `rrho`. Modes at or below `freq_cutoff` (default 100 cm⁻¹) use that cutoff for entropy, after scaling
* - `grimme`
  - Low modes are damped toward a free rotor (cutoff 100 cm⁻¹). `zpe` here is 0; that energy is already in `enthalpy_vib`. The frequency report keeps the harmonic zero-point energy
```

Gas phase uses the ideal-gas concentration at `pressure`. Solution defaults to 1.0 mol/L. A set `concentration` overrides both. Solvents: `none`, `H2O`, `toluene`, `DMF`, `AcOH`, `chloroform`. The symmetry number comes from the geometry unless `symmetry_number` is set. A linear molecule uses one rotational temperature. See `examples/thermochemistry.py`.

### Point-group force and Hessian symmetrization

By default, FAMEX uses [libmolsymm](https://github.com/rlaplaza-lab/libmolsymm/) 2.0 to detect the molecular point group and project forces and Hessians onto that group. Coordinates are left unchanged in auto mode.

- Disable with `--no-symmetry` / `Explorer(..., symmetry=False)`.
- Enforce a group with `--point-group C2v` / `point_group="C2v"`: the input must fit within `--symmetry-tolerance` (default `1e-3` Å); FAMEX then projects the geometry onto that group, or raises a clear error if it does not fit.
- Path strategies (NEB, CI-NEB, GSM, DHS, IRC, interpolate) only keep projection active when the endpoints share the same point group and principal axis; otherwise path forces/Hessians are left alone.

### Default Models

When `--model-name` / `model_name` is omitted, each backend keyword loads this checkpoint (or method / DFT level):

```{list-table}
:class: fit-table nowrap-col2
:header-rows: 1

* - Backend keyword
  - Default `--model-name`
  - Checkpoint / method loaded
* - `uma`
  - `uma-s-1p2`
  - fairchem UMA-S 1.2 (task head default `omol`)
* - `aimnet2`
  - `aimnet2`
  - `aimnet2_wb97m_0` (aliases: `aimnet2_wb97m`; also `aimnet2_b973c`, `aimnet2-qr`)
* - `mace`
  - `mace-omol-0`
  - MACE omol pretrained (molecules / TMs)
* - `pet`
  - `pet-mad-s`
  - PET-MAD small
* - `orb`
  - `orb-v3-conservative-omol`
  - Orb-v3 conservative molecular
* - `so3lr`
  - library default
  - `so3lr.So3lrCalculator`. `--model-name` and `--model-path` are not passed through
* - `tblite`
  - `GFN2-xTB`
  - xTB method (also e.g. `GFN1-xTB`)
* - `pyscf`
  - `b3lyp-d3bj/def2-svp`
  - DFT as `xc/basis`
* - `mock`
  - `mock-model`
  - Built-in harmonic mock (testing)
```

OrbMol-v2 is selected with `--model-name orbmol-v2`. That checkpoint ships in `orb-models>=0.7.0`, which requires Python 3.12.

UMA and related backends also read `atoms.info["charge"]` and `atoms.info["spin"]` when set, overriding `--default-charge` / `--default-spin`. For non-`omol` UMA tasks, prefer `--default-spin 0`.

#### UMA Task Heads and Fine-Tunes

UMA routes through a Mixture-of-Linear-Experts head selected by `--task-name` / `task_name` (default `omol`). Requires `fairchem-core>=2.25.0`.

```{list-table}
:class: fit-table nowrap-col2
:header-rows: 1

* - Task
  - Typical use
  - Notes
* - `omol`
  - Molecules, organics, homogeneous catalysis
  - Needs charge/spin; FAMEX default
* - `omat`
  - Inorganic materials
  - Prefer spin `0`; no dispersion in base labels
* - `omc`
  - Molecular crystals / organic electronics
  - Prefer spin `0`
* - `oc20`
  - Heterogeneous catalysis
  - Prefer spin `0`
* - `oc25`
  - (Electro)catalysis (UMA-1.2+)
  - Prefer spin `0`
* - `oc22`
  - Oxide catalysis (UMA-1.2+)
  - Prefer spin `0`; validated by the checkpoint
* - `odac`
  - MOFs / direct air capture
  - Prefer spin `0`
```

Optional newer checkpoints (defaults stay `uma-s-1p2` + `omol`):

```bash
# Patch release of UMA-S 1.2 (multi-task)
famex minima --strategy local mol.xyz --model-name uma-s-1p2p1 --task-name omol

# Fine-tune: ωB97M-D4rev molecules (dispersion included — do not add D3)
famex minima --strategy local mol.xyz \
  --model-name uma-s-1p2p1-ft-d4rev --task-name omol

# Fine-tune: r²SCAN materials + recommended D3(BJ)
famex minima --strategy local crystal.xyz \
  --model-name uma-s-1p2p1-ft-r2scan --task-name omat \
  --dftd3-functional r2scan --default-spin 0
```

Python equivalents: `Explorer(..., task_name="omat", dftd3_functional="r2scan", default_spin=0)` or `get_uma_calculator(task_name=..., dftd3_functional=...)`.

## Backend Guide

Machine-learning potentials are the main backends. `tblite` and `pyscf` are optional and CPU-only. Checkpoints: [Default models](#default-models).

Install commands below track `famex.backends.constants.format_install_command`
/ `INSTALL_COMMANDS` (source of truth for runtime error messages).

```{list-table}
:class: fit-table
:header-rows: 1

* - Backend
  - Installation
  - Default checkpoint
  - Use when
  - Notes
* - `aimnet2`
  - `pip install torch`
  - `aimnet2` → `aimnet2_wb97m_0`
  - Molecules; torch only
  - No `e3nn` conflict with other backends; analytical Hessian
* - `uma`
  - `pip install "fairchem-core>=2.25.0"` or `pip install famex[uma]`
  - `uma-s-1p2`
  - Materials and molecules (CLI default; task `omol`)
  - Conflicts with MACE; analytical Hessian; see [UMA task heads](#uma-task-heads-and-fine-tunes)
* - `mace`
  - `pip install mace-torch`
  - `mace-omol-0`
  - Molecules
  - Conflicts with UMA; analytical Hessian
* - `orb`
  - `pip install "orb-models>=0.7.0"` or `pip install famex[orb]`
  - `orb-v3-conservative-omol`
  - Molecules (`orbmol-v2`) and materials
  - Python 3.12+; analytical Hessian for conservative models; finite-difference otherwise
* - `so3lr`
  - `git clone https://github.com/general-molecular-simulations/so3lr.git && cd so3lr && pip install .`
  - library default
  - `so3lr.So3lrCalculator`
  - Analytical Hessian via JAX. `--model-name` and `--model-path` are not passed through
* - `pet`
  - `pip install upet` or `pip install famex[pet]`
  - `pet-mad-s`
  - PET-MAD potential
  - Analytical Hessian
* - `tblite`
  - `pip install tblite`
  - `GFN2-xTB`
  - Semi-empirical xTB
  - CPU only. `--model-name` selects the xTB method; finite-difference Hessian
* - `pyscf`
  - `pip install famex[pyscf]`
  - `b3lyp-d3bj/def2-svp`
  - Small-system DFT
  - CPU only. `--model-name` as `xc/basis`; analytical Hessian
* - `mock`
  - Built-in
  - `mock-model`
  - Testing
  - Development only
```

### Dependency Conflicts

UMA and MACE conflict due to incompatible `e3nn` versions. Use separate environments:

```bash
# UMA environment
conda create -n famex-uma python=3.12
conda activate famex-uma && pip install famex[uma]

# MACE environment
conda create -n famex-mace python=3.12
conda activate famex-mace && pip install famex mace-torch
```

### Interpolation Methods

```{list-table}
:class: fit-table
:header-rows: 1

* - Method
  - Description
  - Use when
* - `geodesic`
  - Distance-preserving with bond refinement
  - Default path guesses
* - `idpp`
  - Image-Dependent Pair Potential
  - Large geometry changes
* - `linear`
  - Straight-line interpolation in Cartesian coordinates
  - Quick initial guesses
```

## Examples

Workflow scripts and benchmarks: [`examples/README.md`](https://github.com/rlaplaza-lab/famex/tree/main/examples).

## famex/docs/FAQ.md

# FAQ and Troubleshooting

## Installation and Setup

### Which backend should I choose?

CLI and `Explorer` default to UMA. `--backend aimnet2` needs only `torch`. Checkpoints: [Default models](USER_GUIDE.md#default-models).

### Can I install multiple backends?

UMA and MACE conflict on `e3nn`. Use separate environments ([Dependency Conflicts](USER_GUIDE.md#dependency-conflicts)).

### What Python version do I need?

Python 3.11+ required. The **Orb** backend (`pip install famex[orb]`) requires Python 3.12+.

### Backend not available after installation?

Install backend dependencies. UMA: `pip install famex[uma]` or `pip install "fairchem-core>=2.25.0"`. Other backends: see [README](https://github.com/rlaplaza-lab/famex#readme) and [User Guide](USER_GUIDE.md#backend-guide). Runtime install hints come from `famex.backends.constants.format_install_command`.

### Missing optional dependency errors?

`deps.require(...)` raises `DependencyError`, which subclasses `ImportError`, so either exception type works in `except` clauses.

### Embedding FAMEX in another app — logging?

`Explorer` calls `setup_famex_logging`. Existing `famex` logger handlers are kept unless you pass `force=True`. Host apps can attach handlers before constructing `Explorer`.

## Using FAMEX

### What's the difference between target and strategy?

See [Core Concepts](USER_GUIDE.md#core-concepts). Target (`minima`, `ts`, `path`) is what you want; strategy (`local`, `interpolate`, `neb`, etc.) is how to get there.

### How is the free energy computed?

See [Frequencies and thermochemistry](USER_GUIDE.md#frequencies-and-thermochemistry). The default is RRHO at 298.15 K and 1 atm.

### NEB finished but the path is not converged?

The band did not reach `--fmax` within `--steps`. The images are still written. Raise `--steps` or loosen `--fmax`.

### How do I choose convergence criteria?

See [Convergence](TUTORIALS.md#convergence). `--fmax 0.1 --steps 100` for a short run, `--fmax 0.05 --steps 1000` (default), `--fmax 0.01 --steps 2000` for a tighter threshold.

### What file formats are supported?

Formats supported by the Atomic Simulation Environment (ASE) I/O layer (XYZ, CIF, PDB, VASP, and others). `famex minima`, `famex ts`, and `famex path` also accept a SMILES string when the argument is not an existing file, or `pubchem:NAME`, `cid:`, and a bare numeric CID to download a conformer. A bare name on those commands is SMILES. `--embedder pysmiles` (default, `pip install famex[smiles]`) is distance geometry. `--embedder rdkit` (`pip install famex[rdkit]`) is ETKDGv3.

### Can SMILES embedding replace a force-field or ML minimization?

No. Both embedders only produce a starting geometry — run `famex minima` (or the Python API) to relax. Details: [Structure inputs](USER_GUIDE.md#structure-inputs-file-smiles-pubchem).

### How do I specify charge and spin?

CLI: `--default-charge` and `--default-spin`. Python: `Explorer(..., default_charge=0, default_spin=1)`. Values are written to `atoms.info` when missing. Required for consistent UMA/MACE/Orb results on charged or open-shell systems. For non-`omol` UMA tasks (`omat`, `oc20`, …), use `--default-spin 0`.

### How do I choose a UMA task or fine-tune?

Defaults stay `uma-s-1p2` + `--task-name omol`. Pass `--task-name` for materials/catalysis heads, or `--model-name uma-s-1p2p1-ft-d4rev` / `uma-s-1p2p1-ft-r2scan` for the 1.2.1 fine-tunes. Use `--dftd3-functional r2scan` with the r²SCAN fine-tune; do **not** add D3 to `ft-d4rev`. See [UMA task heads and fine-tunes](USER_GUIDE.md#uma-task-heads-and-fine-tunes).

### How do I use constraints?

`--constraints` accepts semicolon-separated specs, for example:

```bash
famex minima --strategy local molecule.xyz --constraints "fix 0,1,2"
famex minima --strategy local molecule.xyz --constraints "fix 0,1; harmonic_bond 2,3 k=5.0"
```

Supported types: `fix`, `harmonic_position`, `harmonic_bond`, `harmonic_angle`, `fixinternals_bond`, `fixinternals_angle`, `fixinternals_dihedral`. See [Global Options](USER_GUIDE.md#global-options).

## Troubleshooting

### Optimization doesn't converge?

Try:
- Increase steps: `--steps 2000`
- Loosen convergence: `--fmax 0.1`
- Change optimizer: `--local-optimizer bfgs`
- Check input structure quality

### Forces too large or unrealistic energies?

Check:
- Backend compatibility with your elements
- Input structure quality (atoms too close?)
- Charge/spin settings
- System size limits

### CUDA out of memory?

Use CPU (`--device cpu`), reduce system size, or use LBFGS optimizer (`--local-optimizer lbfgs`).

### Transition state validation issues?

- Multiple imaginary frequencies: poor TS guess. Try interpolation, growing string, or `rfo` / `sella`
- No imaginary frequencies: the structure may be a minimum. Check the TS guess
- Use `--freq` or `calculate_frequencies()`; check `ts_analysis["n_imaginary_frequencies"]`
- Animate that mode with `--write-modes --modes imaginary`, or `save_vibrational_modes(..., which="imaginary")`
- Use `--require-ts` to raise if the result is not a first-order saddle

### UMA and MACE both installed but one fails?

They require incompatible `e3nn` versions. Use separate conda environments (see [Dependency Conflicts](USER_GUIDE.md#dependency-conflicts)).

## Performance

### How do I speed up calculations?

Use a GPU (`--device cuda`) when available, or relax `--fmax` / `--steps` while prototyping.

### Which backend is fastest?

Depends on system size, hardware, and task. AIMNet2 is typically fast for small organic molecules; UMA is the default machine learning potential. Profile your workload with [`examples/timing_benchmark.py`](https://github.com/rlaplaza-lab/famex/blob/main/examples/timing_benchmark.py).

## Getting Help

### Where can I get help?

[User Guide](USER_GUIDE.md), [Tutorials](TUTORIALS.md), [examples](https://github.com/rlaplaza-lab/famex/tree/main/examples), or [GitHub Issues](https://github.com/rlaplaza-lab/famex/issues).

### How do I report a bug?

Include `famex --version`, Python version, OS, backend and model name, full error message, and a minimal reproducing example.

### Where can I find examples?

See [`examples/README.md`](https://github.com/rlaplaza-lab/famex/tree/main/examples). Quick start: `python examples/optimize_minimum.py` from the `examples/` directory.

## famex/docs/TUTORIALS.md

# Tutorials

**Defaults:** CLI and `Explorer` use UMA (`uma-s-1p2`, task `omol`). Examples below often pass `--backend aimnet2`, which needs only `torch`. Checkpoints and UMA tasks: [User Guide](USER_GUIDE.md#default-models). Target and strategy names: [Core Concepts](USER_GUIDE.md#core-concepts).

## Basic Optimization

### Local Optimization

**Command line:**

```bash
famex minima --strategy local molecule.xyz --fmax 0.05
# torch only:
famex minima --strategy local molecule.xyz --backend aimnet2 --fmax 0.05
```

**Python API:**

```python
import famex

explorer = famex.Explorer.from_file("molecule.xyz", target="minima", strategy="local")
result = explorer.run(fmax=0.05, steps=1000)
explorer.save_structure(result["optimized_atoms"], "optimized.xyz")
```

### From SMILES

Install one embedder, or both. `pysmiles` is the default. Pass SMILES directly to `minima`, `ts`, or `path`; coordinates are built internally before optimization.

```bash
pip install famex[smiles]   # default distance geometry
pip install famex[rdkit]    # optional ETKDGv3
famex minima --strategy local "CCO" --backend aimnet2 --fmax 0.05
famex minima --strategy local "CCO" --embedder rdkit --backend aimnet2 --fmax 0.05
```

```python
import famex

geom = famex.smiles_to_atoms("CCO")
rdkit_geom = famex.smiles_to_atoms("CCO", embedder="rdkit")
explorer = famex.Explorer.from_smiles("CCO", backend="aimnet2", target="minima", strategy="local")
result = explorer.run(fmax=0.05, steps=1000)
```

Embedding only builds a starting guess — always minimize afterward. Limitations and embedder details: [User Guide](USER_GUIDE.md#structure-inputs-file-smiles-pubchem).

### From PubChem

`pubchem:NAME`, `cid:`, and a bare numeric CID work as `minima`, `ts`, and `path` inputs. When PubChem has a computed 3D conformer, those coordinates are used; otherwise the deposited SMILES is embedded. A bare non-numeric name on those commands is SMILES.

```bash
famex minima --strategy local pubchem:aspirin --backend aimnet2 --fmax 0.05
famex minima --strategy local cid:2244 --backend aimnet2 --fmax 0.05
```

```python
import famex

geom = famex.Geometry.from_pubchem("aspirin")
explorer = famex.Explorer.from_pubchem("aspirin", backend="aimnet2", target="minima", strategy="local")
```

### Optimizers

```{list-table}
:class: fit-table nowrap-col2
:header-rows: 1

* - Optimizer
  - Type
  - Use when
* - `default`
  - Auto-select
  - `lbfgs` for minima/path, `rfo` for TS
* - `lbfgs`
  - First-order
  - Large systems, default for minima
* - `bfgs`
  - First-order
  - General purpose
* - `fire`
  - First-order
  - Fast initial relaxation
* - `sella`
  - Second-order
  - Transition states, finite-difference Hessian
* - `sella-analytical`
  - Second-order
  - Transition states when the backend has an analytical Hessian
* - `trust-krylov`
  - Second-order
  - When Hessians are cheap
* - `trust-ncg`
  - Second-order
  - Trust-region with nonlinear conjugate gradient
* - `trust-exact`
  - Second-order
  - Trust-region with exact Hessian
* - `newton-cg`
  - Second-order
  - Newton–CG method (minima only)
* - `rfo`
  - Second-order
  - Restricted-step partitioned RFO for TS. The trust radius sets the step length
```

### Convergence

```bash
# Quick testing
famex minima --strategy local molecule.xyz --fmax 0.1 --steps 100

# Standard (default)
famex minima --strategy local molecule.xyz --fmax 0.05 --steps 1000

# High precision
famex minima --strategy local molecule.xyz --fmax 0.01 --steps 2000
```

### Two-Ended Optimization

```bash
famex minima --strategy interpolate reactant.xyz --product product.xyz --npoints 11
```

## Transition State Search

### Local TS Optimization

```bash
famex ts --strategy local ts_guess.xyz --freq
```

```python
explorer = famex.Explorer.from_file("ts_guess.xyz", target="ts", strategy="local")
result = explorer.run(fmax=0.01, calculate_frequencies=True)
```

### TS from Interpolation

```bash
famex ts --strategy interpolate reactant.xyz --product product.xyz --npoints 15 --freq
```

```python
from ase.io import read

reactant = read("reactant.xyz")
product = read("product.xyz")
explorer = famex.Explorer([reactant, product], target="ts", strategy="interpolate")
result = explorer.run(npoints=15)
```

### Growing String (DE-GSM)

Omitting `--npoints` and `--steps` uses 15 images and 200 steps, the same defaults as `Explorer.run` for `growing_string`. `--max-images` overrides `--npoints` when you set it.

```bash
famex ts --strategy growing_string reactant.xyz --product product.xyz --npoints 20 --step-size 0.1
famex ts --strategy growing_string reactant.xyz --product product.xyz --require-ts --freq
```

See also `examples/growing_string.py`.

### Validation

A valid TS is vibrationally characterized as a first-order saddle: exactly one
significant imaginary frequency. Path-search details (e.g. whether growing-string
sides formally met) do not define validity:

```bash
famex ts --strategy local ts_guess.xyz --freq
famex ts --strategy local ts_guess.xyz --write-modes --modes imaginary
```

```python
freq_result = explorer.calculate_frequencies(result["optimized_atoms"])
if freq_result["is_ts"]:
    print("Valid transition state")
# or explicitly:
n_imag = freq_result["ts_analysis"]["n_imaginary_frequencies"]
explorer.save_vibrational_modes(freq_result, "ts_modes", which="imaginary")
```

Gas-phase free energies: [Frequencies and thermochemistry](USER_GUIDE.md#frequencies-and-thermochemistry). See `examples/thermochemistry.py`.

## Reaction Paths

### Nudged Elastic Band (NEB) / Climbing-Image NEB (CI-NEB)

The NEB and CI-NEB spring constant defaults to `5.0`, and both default to 1000 steps, on the CLI and in Python. `result["converged"]` is whether the band reached `fmax`.

```bash
famex path --strategy neb reactant.xyz product.xyz --npoints 11
famex path --strategy cineb reactant.xyz product.xyz --spring-constant 5.0
```

```python
explorer = famex.Explorer([reactant, product], target="path", strategy="neb")
result = explorer.run(npoints=11, fmax=0.05)
path = result.get("trajectory", result["optimized_atoms"])
explorer.save_trajectory(path, "neb_path.xyz")
```

### Intrinsic Reaction Coordinate (IRC) from a Transition State

IRC defaults to 100 steps and a step size of 0.1 amu^(1/2) Å. It computes frequencies first (imaginary cutoff 50 cm^-1), warns if the start is not a first-order saddle, and still runs.

```bash
famex path --strategy irc ts.xyz --direction both
# --direction: forward | backward | both (default: both)
```

See `examples/irc.py`.

### Interpolation Only (No Optimization)

```bash
famex path --strategy interpolate reactant.xyz product.xyz --npoints 15 --interp idpp
# --interp: linear | geodesic | idpp (default: geodesic)
```

## Quick Reference

### Common Commands

```bash
# Minima
famex minima --strategy local molecule.xyz --fmax 0.05

# Transition state
famex ts --strategy interpolate reactant.xyz --product product.xyz --npoints 15 --freq

# NEB path
famex path --strategy neb reactant.xyz product.xyz --npoints 11

# IRC from TS
famex path --strategy irc ts.xyz --direction both

# Model cache
famex cache info
```

Python equivalents are in the sections above. More scripts: [`examples/README.md`](https://github.com/rlaplaza-lab/famex/tree/main/examples).
