"""FAMEX inside its environment: minima, transition states and reaction paths.

LUCI hands over a molecule CSV (smiles, code_name), a folder of SDF files or, for
the double-ended searches, a reactant and a product SDF. This runner calls FAMEX's
own command line once per molecule or structure, in this one process, so the
machine-learned potential is loaded only once. Every result is
``<name>_famex_<method>.xyz`` in the output folder (LUCI adds an SDF copy), and
``famex_results.csv`` sums them up: energy, convergence, imaginary frequencies and
free energy.

Methods (``method``): minima_local; ts_local, ts_interpolate, ts_cineb,
ts_growing_string, ts_dhs; path_neb, path_cineb, path_interpolate, path_irc.
Atom indices in constraints are FAMEX's own: 0-based.
"""

import csv
import glob
import os
import re
import sys
import time

from _luci_job import fail, load_job, say, sniff_delimiter

# method -> (FAMEX command, strategy, needs reactant + product)
METHODS = {
    "minima_local": ("minima", "local", False),
    "ts_local": ("ts", "local", False),
    "ts_interpolate": ("ts", "interpolate", True),
    "ts_cineb": ("ts", "cineb", True),
    "ts_growing_string": ("ts", "growing_string", True),
    "ts_dhs": ("ts", "dhs", True),
    "path_neb": ("path", "neb", True),
    "path_cineb": ("path", "cineb", True),
    "path_interpolate": ("path", "interpolate", True),
    "path_irc": ("path", "irc", False),
}
# LUCI option -> (FAMEX flag, commands that accept it)
ALL = ("minima", "ts", "path")
VALUE_FLAGS = (
    ("backend", "--backend", ALL), ("model_name", "--model-name", ALL), ("device", "--device", ALL),
    ("task_name", "--task-name", ALL), ("local_optimizer", "--local-optimizer", ALL),
    ("constraints", "--constraints", ALL), ("fmax", "--fmax", ALL), ("steps", "--steps", ALL),
    ("point_group", "--point-group", ALL), ("embedder", "--embedder", ALL),
    ("temperature", "--temperature", ("minima", "ts")),
    ("npoints", "--npoints", ("ts", "path")), ("interp", "--interp", ("ts", "path")),
    ("spring_constant", "--spring-constant", ("ts", "path")),
    ("step_size", "--step-size", ("ts", "path")),
    ("max_images", "--max-images", ("ts",)), ("distance_threshold", "--distance-threshold", ("ts",)),
    ("direction", "--direction", ("path",)),
)
SWITCHES = (
    ("freq", "--freq", ("minima", "ts")), ("cleanup_frequencies", "--cleanup-frequencies", ("minima", "ts")),
    ("write_modes", "--write-modes", ("minima", "ts")), ("history", "--history", ALL),
    ("require_ts", "--require-ts", ("ts",)), ("force_finite_diff_hessian", "--force-finite-diff-hessian", ALL),
)
REPEATED = (("optimizer_kw", "--optimizer-kw"), ("ts_kw", "--ts-kw"))
HARTREE_EV = 27.211386245988
KCAL_EV = 23.060548
RESULTS = "famex_results.csv"
COLUMNS = ("name", "method", "backend", "status", "converged", "steps", "energy_eV", "energy_Eh",
           "n_imaginary", "imaginary_cm-1", "G_correction_eV", "G_Eh", "highest_image",
           "barrier_kcal_mol", "reverse_barrier_kcal_mol", "output")


def truthy(value):
    return str(value).strip().lower() in ("true", "1", "yes", "on")


def safe_name(text):
    return re.sub(r"[^\w.-]+", "_", str(text)).strip("._") or "molecule"


# ------------------------------------------------------------------ inputs
def molecules_from_csv(path):
    """(name, smiles, charge, mult) for every row of LUCI's molecule CSV."""
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle, delimiter=sniff_delimiter(path))
        fields = {name.lower().strip(): name for name in (reader.fieldnames or [])}
        smiles_col, name_col = fields.get("smiles"), fields.get("code_name")
        if not smiles_col:
            fail("the molecule CSV has no smiles column")
        for number, row in enumerate(reader, 1):
            smiles = (row.get(smiles_col) or "").strip()
            if smiles:
                name = (row.get(name_col) or "").strip() if name_col else ""
                rows.append((name or "mol_{}".format(number), smiles,
                             (row.get(fields.get("charge", ""), "") or "").strip(),
                             (row.get(fields.get("mult", ""), "") or "").strip()))
    return rows


def sdf_records(path):
    """(title, symbols, coords, charge, mult) of every record of an SDF file (V2000/V3000)."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    records = []
    for block in text.split("$$$$"):
        lines = block.strip("\n").splitlines()
        if len(lines) < 4:
            continue
        title = lines[0].strip()
        symbols, coords, atom_charges = [], [], 0
        if "V3000" in lines[3]:
            inside = False
            for line in lines[4:]:
                if "BEGIN ATOM" in line:
                    inside = True
                elif "END ATOM" in line:
                    break
                elif inside:
                    parts = line.split()
                    # M  V30 index symbol x y z ...
                    symbols.append(parts[3])
                    coords.append(tuple(float(v) for v in parts[4:7]))
                    found = re.search(r"\bCHG=([+-]?\d+)", line)
                    atom_charges += int(found.group(1)) if found else 0
        else:
            count = int(lines[3][:3])
            old_style = 0  # the charge field of the atom block (used when there is no M  CHG)
            for line in lines[4:4 + count]:
                coords.append((float(line[0:10]), float(line[10:20]), float(line[20:30])))
                symbols.append(line[31:34].strip())
                code = line[36:39].strip()
                old_style += {"1": 3, "2": 2, "3": 1, "5": -1, "6": -2, "7": -3}.get(code, 0)
            chg = [line for line in lines if line.startswith("M  CHG")]
            if chg:
                for line in chg:
                    values = line.split()[3:]
                    atom_charges += sum(int(v) for v in values[1::2])
            else:
                atom_charges = old_style
        props = dict(re.findall(r"^>\s*<([^>]+)>.*\n(.*)", block, re.M))
        # AQME's / LUCI's properties first, then the formal charges on the atoms.
        charge = props.get("Real charge", "").strip() or (str(atom_charges) if atom_charges else "")
        records.append((title, symbols, coords, charge, props.get("Mult", "").strip()))
    return records


def write_xyz(path, symbols, coords, charge, mult):
    """An XYZ file whose comment line carries charge and spin (FAMEX reads them)."""
    comment = []
    if charge not in (None, ""):
        comment.append("charge={}".format(int(float(charge))))
    if mult not in (None, ""):
        comment.append("spin={}".format(int(float(mult))))
    lines = [str(len(symbols)), " ".join(comment)]
    lines += ["{} {:.8f} {:.8f} {:.8f}".format(s, *xyz) for s, xyz in zip(symbols, coords)]
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def sdf_files(pattern):
    """The structure files of a glob, a folder (SDF, or XYZ: FAMEX's own format) or one file."""
    if any(c in pattern for c in "*?["):
        return sorted(glob.glob(pattern))
    if os.path.isdir(pattern):
        found = sorted(glob.glob(os.path.join(pattern, "*.sdf")))
        return found or sorted(glob.glob(os.path.join(pattern, "*.xyz")))
    return [pattern]


def xyz_records(path):
    """(title, symbols, coords, charge, mult) of every frame of a (multi-)XYZ file."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        lines = handle.read().splitlines()
    records, index = [], 0
    while index < len(lines):
        if not lines[index].strip():
            index += 1
            continue
        count = int(lines[index].split()[0])
        comment = lines[index + 1] if index + 1 < len(lines) else ""
        symbols, coords = [], []
        for line in lines[index + 2:index + 2 + count]:
            parts = line.split()
            symbols.append(parts[0])
            coords.append(tuple(float(v) for v in parts[1:4]))
        if len(symbols) != count:
            raise ValueError("frame {} is cut short".format(len(records) + 1))
        charge = re.search(r"\b(?:charge|chrg)\s*[=:]\s*([+-]?\d+)", comment, re.I)
        mult = re.search(r"\b(?:mult|multiplicity|spin)\s*[=:]\s*(\d+)", comment, re.I)
        records.append(("", symbols, coords, charge.group(1) if charge else "",
                        mult.group(1) if mult else ""))
        index += 2 + count
    return records


def structure_entries(pattern, scratch, kwargs, first_only=False):
    """(name, structure file) for every structure. SDF and XYZ files with several
    structures give one entry each; other formats FAMEX reads itself (ASE) are passed on."""
    entries = []
    os.makedirs(scratch, exist_ok=True)
    for path in sdf_files(pattern):
        stem = safe_name(os.path.splitext(os.path.basename(path))[0])
        suffix = os.path.splitext(path)[1].lower()
        if suffix not in (".sdf", ".xyz"):
            if not os.path.isfile(path):
                say("{}: not found; skipped".format(path))
                continue
            entries.append((stem, os.path.abspath(path)))  # FAMEX (ASE) reads it directly
            continue
        try:
            records = sdf_records(path) if suffix == ".sdf" else xyz_records(path)
        except (ValueError, IndexError, OSError) as exc:
            say("{}: cannot be read ({}); skipped".format(os.path.basename(path), exc))
            continue
        if not records:
            say("{}: no structure in the file; skipped".format(os.path.basename(path)))
            continue
        if first_only and len(records) > 1:
            say("{}: {} structures, only the first is used".format(stem, len(records)))
            records = records[:1]
        for number, (_title, symbols, coords, charge, mult) in enumerate(records, 1):
            name = stem if len(records) == 1 else "{}_{}".format(stem, number)
            target = os.path.join(scratch, name + ".xyz")
            write_xyz(target, symbols, coords, pick_charge(kwargs, charge), pick_mult(kwargs, mult))
            entries.append((name, target))
    return entries


def pick_charge(kwargs, found):
    user = kwargs.get("charge")
    return user if user not in (None, "") else found


def pick_mult(kwargs, found):
    user = kwargs.get("mult")
    return user if user not in (None, "") else found


# ------------------------------------------------------------------ FAMEX
def shared_args(kwargs, command):
    args = []
    for key, flag, commands in VALUE_FLAGS:
        value = kwargs.get(key)
        if command in commands and value not in (None, ""):
            args += [flag, str(value)]
    for key, flag, commands in SWITCHES:
        if command in commands and truthy(kwargs.get(key, "")):
            args.append(flag)
    for key, flag in REPEATED:
        value = kwargs.get(key)
        if value in (None, ""):
            continue
        items = value if isinstance(value, (list, tuple)) else re.split(r"[,;\s]+", str(value))
        for item in items:
            if str(item).strip():
                args += [flag, str(item).strip()]
    if truthy(kwargs.get("no_symmetry", "")):
        args.append("--no-symmetry")
    if kwargs.get("charge") not in (None, ""):
        args += ["--default-charge", str(kwargs["charge"])]
    if kwargs.get("mult") not in (None, ""):
        args += ["--default-spin", str(kwargs["mult"])]
    if truthy(kwargs.get("verbose", "")):
        args.append("-v")
    return args


class Famex:
    """FAMEX's command line, called in this process; keeps each run's results."""

    def __init__(self):
        try:
            import famex.cli.cli as cli
        except ImportError as exc:
            fail("FAMEX is not installed in this environment ({}). Reinstall it: "
                 "luci env update famex".format(exc))
        self.cli = cli
        self.results = None
        original = getattr(cli, "_save_run_output", None)
        if original is not None:
            def keep(results, *args, **kwargs):
                self.results = results
                return original(results, *args, **kwargs)
            cli._save_run_output = keep

    def run(self, argv):
        self.results = None
        try:
            self.cli.main.main(args=argv, standalone_mode=False, prog_name="famex")
            return 0, ""
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
            return code, "" if code == 0 else str(exc.code)
        except KeyboardInterrupt:
            raise
        except Exception as exc:  # click errors, backend errors: report and go on
            message = getattr(exc, "format_message", None)
            return 1, message() if callable(message) else "{}: {}".format(type(exc).__name__, exc)


def energy_of(atoms):
    if atoms is None:
        return None
    for getter in (lambda a: a.info.get("potential_energy"), lambda a: a.info.get("energy"),
                   lambda a: a.get_potential_energy()):
        try:
            value = getter(atoms)
            if value is not None:
                return float(value)
        except Exception:
            continue
    return None


def summarise(results, method):
    """The row values FAMEX's results dictionary gives (empty when unknown)."""
    row = {}
    if not isinstance(results, dict):
        return row
    if "converged" in results:
        row["converged"] = results.get("converged")
    if results.get("steps_taken") is not None:
        row["steps"] = results.get("steps_taken")
    optimized = results.get("optimized_atoms")
    frames = results.get("trajectory") if method.startswith("path") else None
    if isinstance(frames, (list, tuple)) and frames:
        energies = [energy_of(frame) for frame in frames]
        known = [e for e in energies if e is not None]
        if known:
            top = max(known)
            row["energy_eV"] = top
            row["highest_image"] = energies.index(top)
            if energies[0] is not None:
                row["barrier_kcal_mol"] = (top - energies[0]) * KCAL_EV
            if energies[-1] is not None:
                row["reverse_barrier_kcal_mol"] = (top - energies[-1]) * KCAL_EV
    else:
        if isinstance(optimized, (list, tuple)):
            optimized = optimized[0] if optimized else None
        energy = energy_of(optimized)
        if energy is not None:
            row["energy_eV"] = energy
    freq = results.get("frequency_analysis")
    if isinstance(freq, dict):
        ts = freq.get("ts_analysis") or {}
        imaginary = ts.get("imaginary_frequencies") or []
        row["n_imaginary"] = ts.get("n_imaginary_frequencies", len(imaginary))
        row["imaginary_cm-1"] = " ".join("{:.1f}".format(abs(float(v))) for v in imaginary)
        correction = (freq.get("thermodynamic_properties") or {}).get("free_energy_correction")
        if correction is None:
            correction = results.get("free_energy_correction")
        if correction is not None:
            row["G_correction_eV"] = float(correction)
    if "energy_eV" in row:
        row["energy_Eh"] = row["energy_eV"] / HARTREE_EV
        if "G_correction_eV" in row:
            row["G_Eh"] = (row["energy_eV"] + row["G_correction_eV"]) / HARTREE_EV
    return row


def add_mult(path):
    """Write mult=N next to FAMEX's spin=N, so LUCI's SDF copy keeps the multiplicity."""
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return
    index, changed = 0, False
    while index + 1 < len(lines):
        try:
            atoms = int(lines[index].strip())
        except ValueError:
            break
        comment = lines[index + 1]
        spin = re.search(r"\bspin=(\d+)", comment)
        if spin and not re.search(r"\bmult=", comment):
            lines[index + 1] = comment + " mult=" + spin.group(1)
            changed = True
        index += atoms + 2
    if changed:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")


def fmt(value):
    if isinstance(value, float):
        return "{:.8f}".format(value) if abs(value) < 1e6 else str(value)
    return "" if value is None else str(value)


def save_table(outdir, rows):
    """famex_results.csv: this run's rows replace earlier rows with the same name and method."""
    path = os.path.join(outdir, RESULTS)
    keep = []
    if os.path.isfile(path):
        with open(path, newline="", encoding="utf-8") as handle:
            done = {(r["name"], r["method"]) for r in rows}
            keep = [r for r in csv.DictReader(handle) if (r.get("name"), r.get("method")) not in done]
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in keep + rows:
            writer.writerow({key: fmt(row.get(key)) for key in COLUMNS})
    return path


# ------------------------------------------------------------------ main
def main():
    kwargs, job = load_job()
    outdir = job["output_dir"]
    program = job.get("program", "")
    method = str(kwargs.get("method") or ("ts_local" if program == "famex_ts" else "minima_local"))
    method = method.strip().lower()
    if method not in METHODS:
        fail("unknown method '{}': use one of {}".format(method, ", ".join(METHODS)))
    command, strategy, pair = METHODS[method]
    scratch = os.path.join(outdir, ".luci", "famex")
    jobs = []  # (name, positional inputs, extra args)
    if pair:
        reactant, product = kwargs.get("reactant"), kwargs.get("product")
        if not reactant or not product:
            fail("{} needs a reactant and a product: choose 'Reactant and product' as the input "
                 "and give both files".format(method))
        ends = []
        for label, path in (("reactant", reactant), ("product", product)):
            found = structure_entries(str(path), os.path.join(scratch, label), kwargs, first_only=True)
            if not found:
                fail("cannot read the {} ({})".format(label, path))
            ends.append(found[0])
        name = safe_name(kwargs.get("name") or ends[0][0])
        if command == "path":
            jobs.append((name, [ends[0][1], ends[1][1]], []))
        else:
            jobs.append((name, [ends[0][1]], ["--product", ends[1][1]]))
    elif kwargs.get("reactant") and not (kwargs.get("structures") or kwargs.get("molecules")):
        fail("{} starts from one structure (a folder of TS guesses or transition states). With a "
             "reactant and a product, choose a double-ended method: ts_interpolate, ts_cineb, "
             "ts_growing_string, ts_dhs, path_neb, path_cineb or path_interpolate".format(method))
    elif kwargs.get("molecules"):
        kwargs.setdefault("embedder", "rdkit")  # LUCI's default 3D builder (FAMEX's is pysmiles)
        if command != "minima":
            fail("{} starts from 3D structures: choose 'Folder of 3D structures'".format(method))
        for name, smiles, charge, mult in molecules_from_csv(str(kwargs["molecules"])):
            extra = []
            if kwargs.get("charge") in (None, "") and charge:
                extra += ["--default-charge", charge]
            if kwargs.get("mult") in (None, "") and mult:
                extra += ["--default-spin", mult]
            jobs.append((safe_name(name), [smiles], extra))
    elif kwargs.get("structures"):
        first_only = str(kwargs.get("conformers", "all")).lower() == "first"
        for name, xyz in structure_entries(str(kwargs["structures"]), os.path.join(scratch, "inputs"),
                                           kwargs, first_only=first_only):
            jobs.append((name, [xyz], []))
    else:
        fail("no input: give a molecule CSV, one SMILES or a folder of 3D structures")
    if not jobs:
        fail("the input holds no molecules or structures")
    shared = shared_args(kwargs, command)
    famex = Famex()
    backend = kwargs.get("backend") or "uma"
    say("FAMEX {} ({}), backend {}: {} job(s)".format(command, strategy, backend, len(jobs)))
    rows, failed = [], []
    os.chdir(outdir)
    for name, inputs, extra in jobs:
        target = "{}_famex_{}.xyz".format(name, method)
        argv = [command, "--strategy", strategy] + inputs + extra + ["--output", target] + shared
        say("{} -> {}".format(name, target))
        say("   $ famex " + " ".join('"{}"'.format(a) if " " in a else a for a in argv))
        start = time.time()
        code, message = famex.run(argv)
        row = {"name": name, "method": method, "backend": backend, "output": target}
        if code == 0 and os.path.isfile(target) and os.path.getsize(target) > 0:
            add_mult(target)
            row.update(summarise(famex.results, method))
            row["status"] = "ok"
            if row.get("converged") is False:
                row["status"] = "not converged"
            elif command == "ts" and row.get("n_imaginary") not in (None, "") \
                    and int(row["n_imaginary"]) != 1:
                row["status"] = "not a TS ({} imaginary)".format(row["n_imaginary"])
            elif command == "minima" and row.get("n_imaginary") not in (None, "", 0):
                row["status"] = "not a minimum ({} imaginary)".format(row["n_imaginary"])
            energy = row.get("energy_eV")
            shown = "E = {:.6f} Eh".format(energy / HARTREE_EV) if energy is not None else "done"
            if row.get("n_imaginary") not in (None, ""):
                shown += ", {} imaginary".format(row["n_imaginary"])
            say("   {} ({:.0f} s){}".format(shown, time.time() - start,
                                            "" if row["status"] == "ok" else ": " + row["status"]))
        else:
            row["status"] = "failed"
            say("   failed{}".format(": " + message if message else ""))
            failed.append(name)
        rows.append(row)
    table = save_table(outdir, rows)
    say("Summary: {}".format(os.path.basename(table)))
    say("Finished: {} of {} gave a result.".format(len(jobs) - len(failed), len(jobs)))
    if failed:
        say("Without result: " + ", ".join(failed))
    sys.stdout.flush()
    raise SystemExit(0 if len(failed) < len(jobs) else 1)


if __name__ == "__main__":
    main()
