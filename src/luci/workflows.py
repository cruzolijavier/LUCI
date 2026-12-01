"""Workflows: several programs in a row, each one's output the next one's input.

The researcher says what they have (SMILES, 3D structures, QM outputs, reactions,
tables) and what they want (one of the layers: 3D structures, energies, transition
states, descriptors, a model, the next experiments). :func:`routes` lists every
chain of programs that gets there; :func:`run_workflow` runs one, in one project
folder::

    luci workflow --molecules mols.csv --output-dir project \\
        --step aqme_csearch --program rdkit --sample 10 \\
        --step aqme_qdescp \\
        --step robert --y yield

Everything after ``--step <program>`` (up to the next ``--step``) is that
program's own flags, as in ``luci <layer> --backend <program> -- <flags>``.
LUCI hands each step's results to the next one:

* 3D structures: the next program gets the previous program's folder as its
  ``--structures`` input (LUCI converts and checks it as usual);
* descriptor tables -> ROBERT: LUCI joins the descriptors (averaged over the
  conformers of each molecule) with the other columns of the molecule CSV (the
  measured property, e.g. ``yield``) by code_name, and gives ROBERT that table.

Which program may follow which is written in :data:`FLOW` (chemically sensible
chains only: conformers -> optimization -> descriptors -> model...).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime
import math
from pathlib import Path
import shutil
import textwrap
import time

from .layout import RULE, WORKFLOW_DATA as WORKFLOW_FILE, program_dir, results_root
from .registry import INPUT_LABELS, LAYER_BY_KEY, LAYERS, PROGRAM_BY_KEY, ProgramSpec, program_available

HANDOFF_DIR = ".luci/handoff"
MAX_STEPS = 4

# What the researcher can have. "none": nothing yet (MolSimplify builds from names,
# EDBO+ creates a new campaign).
HAVE_LABELS = {**INPUT_LABELS, "none": "Nothing yet"}
WANT_LABELS = {layer.key: layer.delivers for layer in LAYERS}

# ---------------------------------------------------------------------------
# Which program may follow which, and how the results are handed over.
#   "structures": the next program reads the previous one's 3D structures.
#   "table":      ROBERT reads the previous one's descriptor table (joined with
#                 the measured values of the molecule CSV).
# ---------------------------------------------------------------------------
_DESCRIPTORS = ("aqme_qdescp", "dbstep", "morfeus")
FLOW: dict[str, dict[str, str]] = {
    "aqme_csearch": {"aqme_cmin": "structures", "famex_minima": "structures",
                     **{key: "structures" for key in _DESCRIPTORS}},
    "racerts": {"aqme_cmin": "structures", "famex_minima": "structures", "famex_ts": "structures",
                **{key: "structures" for key in _DESCRIPTORS}},
    "molsimplify": {"aqme_cmin": "structures", "famex_minima": "structures",
                    **{key: "structures" for key in _DESCRIPTORS}},
    "aqme_cmin": {key: "structures" for key in _DESCRIPTORS},
    "famex_minima": {key: "structures" for key in _DESCRIPTORS},
    "ts_tools": {"racerts": "structures", "famex_ts": "structures", "dbstep": "structures",
                 "morfeus": "structures"},
    "famex_ts": {"dbstep": "structures", "morfeus": "structures"},
    "aqme_qdescp": {"robert": "table"},
    "dbstep": {"robert": "table"},
    "morfeus": {"robert": "table"},
    "autoqchem": {"robert": "table"},
}

# Where each program leaves the 3D structures the next one reads (relative to its
# folder). None: the folder itself.
STRUCTURES_OUT: dict[str, str | None] = {
    "molsimplify": "**/*.sdf",
    "famex_minima": "*_famex_minima_local.sdf",
    "famex_ts": "*_famex_ts_*.sdf",
    "ts_tools": "final_*/**/*ts*.xyz",
}
# The descriptor table each program writes (glob in its folder), first match wins.
TABLE_OUT: dict[str, tuple[str, ...]] = {
    "aqme_qdescp": ("AQME-ROBERT_interpret_*.csv", "AQME-ROBERT_*.csv"),
    "morfeus": ("morfeus_descriptors.csv",),
    "dbstep": ("dbstep_descriptors.csv", "*.csv"),
    "autoqchem": ("autoqchem_descriptors.csv",),
}
# Flags a step gets in a workflow unless the user gave them (DBSTEP only writes a
# table with --csv).
STEP_DEFAULTS: dict[str, tuple[tuple[str, str], ...]] = {
    "aqme_cmin": (("--program", "xtb"),),
    "dbstep": (("--csv", "dbstep_descriptors.csv"),),
    "robert": (("--names", "code_name"),),
}
# Inputs the first step can start from beyond its tags (MolSimplify needs nothing).
STARTS_FROM_NOTHING = ("molsimplify", "edboplus")
NAME_KEYS = ("code_name", "name", "names", "molecule", "file", "filename", "compound", "id")
# Bookkeeping columns of descriptor tables, never descriptors.
NOT_DESCRIPTORS = {"structure", "title", "energy", "conformer", "conformers", "smiles", "charge", "mult"}
RT_KCAL = 0.0019872 * 298.15  # Boltzmann weights from an "energy" column in kcal/mol


class WorkflowError(ValueError):
    """The workflow cannot run; the message says why and how to fix it."""


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
def accepts(spec: ProgramSpec, have: set[str]) -> bool:
    """True when the program can be the first step with what the researcher has."""
    if "none" in have and spec.key in STARTS_FROM_NOTHING:
        return True
    return bool(have.intersection(spec.tags.inputs))


def next_programs(key: str) -> dict[str, str]:
    """Programs that can follow ``key`` -> how the results are handed over."""
    return dict(FLOW.get(key, {}))


def routes(have: set[str] | str, want: str, *, max_steps: int = MAX_STEPS,
           include_unavailable: bool = False) -> list[list[str]]:
    """Every chain of programs from what the researcher has to the layer they want.

    Shortest first; programs whose code is not public yet are left out unless
    ``include_unavailable``.
    """
    have = {have} if isinstance(have, str) else set(have)
    if want not in LAYER_BY_KEY:
        raise WorkflowError(f"Unknown result '{want}': use one of {', '.join(WANT_LABELS)}.")

    def usable(key: str) -> bool:
        return include_unavailable or program_available(PROGRAM_BY_KEY[key])

    found: list[list[str]] = []

    def walk(path: list[str]):
        last = PROGRAM_BY_KEY[path[-1]]
        arrived = last.layer == want
        if arrived:
            found.append(list(path))
        if len(path) >= max_steps:
            return
        for nxt in next_programs(last.key):
            if nxt in path or not usable(nxt) or not sensible(path, nxt):
                continue
            # Once there, only programs of the same layer may follow (conformers -> optimization).
            if arrived and PROGRAM_BY_KEY[nxt].layer != want:
                continue
            walk(path + [nxt])

    def sensible(path: list[str], nxt: str) -> bool:
        # racerTS gives transition-state ensembles only from a TS structure (or TS-tools'
        # results): its ground-state conformers from SMILES are no TS guesses.
        if nxt == "famex_ts" and path[-1] == "racerts" and len(path) == 1 and "structures" not in have:
            return False
        return True

    for spec in PROGRAM_BY_KEY.values():
        if accepts(spec, have) and usable(spec.key):
            walk([spec.key])
    order = {spec.key: index for index, spec in enumerate(PROGRAM_BY_KEY.values())}
    found.sort(key=lambda route: (len(route), [order[key] for key in route]))
    return found


def route_text(route: list[str]) -> str:
    return " -> ".join(PROGRAM_BY_KEY[key].name for key in route)


# ---------------------------------------------------------------------------
# The command line
# ---------------------------------------------------------------------------
@dataclass
class Step:
    program: str
    variant: str = ""
    flags: list[str] = field(default_factory=list)

    @property
    def spec(self) -> ProgramSpec:
        return PROGRAM_BY_KEY[self.program]

    def token(self) -> str:
        return f"{self.program}:{self.variant}" if self.variant else self.program


def parse_steps(tokens: list[str]) -> list[Step]:
    """``--step aqme_csearch --sample 5 --step robert --y yield`` -> steps."""
    from .registry import program
    steps: list[Step] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token != "--step":
            if not steps:
                raise WorkflowError(f"'{token}' comes before the first --step: LUCI's own options "
                                    "(--molecules, --structures, --output-dir...) go first, then "
                                    "--step <program> and its flags.")
            steps[-1].flags.append(token)
            index += 1
            continue
        if index + 1 >= len(tokens):
            raise WorkflowError("--step needs a program, e.g. --step aqme_csearch")
        name, _, variant = tokens[index + 1].partition(":")
        try:
            spec = program(name)
        except KeyError as exc:
            raise WorkflowError(str(exc.args[0])) from None
        if variant:
            try:
                spec.variant(variant)
            except KeyError as exc:
                raise WorkflowError(str(exc.args[0])) from None
        steps.append(Step(spec.key, variant))
        index += 2
    return steps


def command_line(steps: list[Step], inputs: list[str] | None = None, output_dir: str = "",
                 *, multiline: bool = False) -> str:
    """The super command line that runs ``steps`` (as the user would type it)."""
    head = ["luci", "workflow", *(inputs or [])]
    if output_dir:
        head += ["--output-dir", output_dir]
    parts = [" ".join(_quote(t) for t in head)]
    for step in steps:
        parts.append(" ".join(_quote(t) for t in ["--step", step.token(), *step.flags]))
    joiner = " \\\n    " if multiline else " "
    return joiner.join(parts)


def _quote(token: str) -> str:
    if token and all(c not in token for c in " \t\"'<>|&;()*?[]{}$"):
        return token
    return '"' + token.replace('"', '\\"') + '"'


def validate(steps: list[Step], input_kind: str = "") -> list[str]:
    """Problems that would stop the workflow (empty when it can run)."""
    from .registry import ENV_BY_KEY
    problems = []
    if not steps:
        return ["Give at least one --step <program>."]
    if len(steps) > 6:
        problems.append("A workflow has at most 6 steps.")
    first = steps[0].spec
    kinds = {"molecules": "smiles", "smiles": "smiles", "structures": "structures"}
    if input_kind and kinds.get(input_kind) not in first.tags.inputs:
        problems.append(f"{first.name} does not start from {INPUT_LABELS.get(kinds[input_kind])}.")
    for before, after in zip(steps, steps[1:]):
        if after.program not in FLOW.get(before.program, {}):
            options = ", ".join(PROGRAM_BY_KEY[k].name for k in FLOW.get(before.program, {})) or "nothing"
            problems.append(f"{after.spec.name} cannot read what {before.spec.name} gives; after "
                            f"{before.spec.name} LUCI can run: {options}.")
    for step in steps:
        if not ENV_BY_KEY[step.spec.variant(step.variant or None).env].available:
            problems.append(f"{step.spec.name} is not available yet.")
        if step.program == "robert" and "--y" not in step.flags:
            problems.append("ROBERT needs the column to predict: --y <column> (a column of the "
                            "molecule CSV, e.g. --y yield).")
    return problems


# ---------------------------------------------------------------------------
# Handing results over
# ---------------------------------------------------------------------------
def structures_for_next(spec: ProgramSpec, outdir: Path) -> Path:
    """The folder of 3D structures the next step reads (a copy when they are scattered)."""
    pattern = STRUCTURES_OUT.get(spec.key)
    if pattern is None:
        return outdir
    files = sorted(p for p in outdir.glob(pattern)
                   if p.is_file() and ".luci" not in p.relative_to(outdir).parts
                   and "input_sdf" not in p.relative_to(outdir).parts)
    target = outdir / HANDOFF_DIR
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for path in files:
        name = path.name
        number = 2
        while (target / name).exists():
            name = f"{path.stem}_{number}{path.suffix}"
            number += 1
        shutil.copy2(path, target / name)
    if not files:
        raise WorkflowError(f"{spec.name} left no 3D structures ({pattern}) in {outdir} for the next step.")
    return target


def table_for_next(spec: ProgramSpec, outdir: Path, step_flags: list[str]) -> Path:
    patterns = list(TABLE_OUT.get(spec.key, ("*.csv",)))
    if spec.key == "dbstep" and "--csv" in step_flags:
        patterns.insert(0, step_flags[step_flags.index("--csv") + 1])
    for pattern in patterns:
        found = sorted(p for p in outdir.glob(pattern) if p.is_file())
        if found:
            return found[0]
    raise WorkflowError(f"{spec.name} wrote no descriptor table ({', '.join(patterns)}) in {outdir}.")


def _read_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with open(path, newline="", encoding="utf-8-sig") as handle:
        sample = handle.read(4096)
        handle.seek(0)
        try:
            delimiter = csv.Sniffer().sniff(sample.splitlines()[0] if sample else ",", ",;\t").delimiter
        except csv.Error:
            delimiter = ","
        reader = csv.DictReader(handle, delimiter=delimiter)
        return list(reader.fieldnames or []), [dict(row) for row in reader]


def _key_column(header: list[str]) -> str | None:
    lowered = {title.strip().lower(): title for title in header}
    return next((lowered[key] for key in NAME_KEYS if key in lowered), None)


def _float(text) -> float | None:
    try:
        value = float(str(text).strip())
    except (TypeError, ValueError):
        return None
    return value if value == value else None  # NaN is no value


def _boltzmann(members: list[dict], energy_column: str | None) -> list[float]:
    """Boltzmann weights of the conformers of one molecule (equal without energies)."""
    energies = [_float(m.get(energy_column)) for m in members] if energy_column else []
    if not energies or any(e is None for e in energies):
        return [1.0] * len(members)
    lowest = min(energies)
    return [math.exp(-(e - lowest) / RT_KCAL) for e in energies]


def merge_for_robert(table: Path, targets: Path, out: Path, y: str = "") -> tuple[Path, int, list[str]]:
    """Descriptors of every molecule (averaged over its conformers) next to its measured values.

    ``table``: a descriptor CSV with a name column (code_name, Name, file...).
    ``targets``: a CSV with code_name and the measured columns (the molecule CSV).
    Returns (CSV written, molecules in it, molecules left out and why).
    """
    header, rows = _read_rows(table)
    key = _key_column(header)
    if key is None:
        raise WorkflowError(f"{table.name} has no column naming the molecules (code_name, Name, file).")
    t_header, t_rows = _read_rows(targets)
    t_key = _key_column(t_header)
    if t_key is None:
        raise WorkflowError(f"{targets.name} has no code_name column to match the descriptors with.")
    extra = [c for c in t_header if c != t_key and not c.strip().lower().startswith("smiles")]
    if y and y not in extra:
        raise WorkflowError(f"{targets.name} has no column '{y}' (its columns: {', '.join(extra) or 'none'}). "
                            "Add the measured values to the molecule CSV, or give ROBERT a CSV with "
                            "code_name and that column: --csv_name targets.csv.")
    measured = {row[t_key].strip(): row for row in t_rows if row.get(t_key, "").strip()}
    names = sorted(measured, key=len, reverse=True)

    def molecule(label: str) -> str:
        stem = Path(str(label).strip()).stem if "." in str(label) else str(label).strip()
        lowered = stem.lower()
        for name in names:
            if lowered == name.lower() or lowered.startswith(name.lower() + "_") \
                    or lowered.startswith(name.lower() + " "):
                return name
        return stem

    columns = [c for c in header if c != key and c not in extra and c.strip().lower() not in NOT_DESCRIPTORS]
    energy_column = next((c for c in header if c.strip().lower() == "energy"), None)
    numeric = [c for c in columns
               if any(_float(r.get(c)) is not None for r in rows)
               and all(_float(r.get(c)) is not None for r in rows if str(r.get(c, "")).strip())]
    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(molecule(row.get(key, "")), []).append(row)
    written, left_out = [], []
    for name, members in groups.items():
        if name not in measured:
            left_out.append(f"{name} (not in {targets.name})")
            continue
        if y and _float(measured[name].get(y)) is None:
            left_out.append(f"{name} (no {y} value)")
            continue
        record = {"code_name": name}
        for column in extra:
            record[column] = measured[name].get(column, "")
        weights = _boltzmann(members, energy_column)
        for column in numeric:
            pairs = [(v, w) for v, w in ((_float(m.get(column)), w) for m, w in zip(members, weights))
                     if v is not None]
            total = sum(w for _, w in pairs)
            record[column] = f"{sum(v * w for v, w in pairs) / total:.8g}" if pairs and total else ""
        written.append(record)
    if not written:
        raise WorkflowError(f"No molecule of {table.name} matches a code_name of {targets.name}.")
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["code_name", *extra, *numeric])
        writer.writeheader()
        writer.writerows(written)
    return out, len(written), left_out


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------
@dataclass
class StepResult:
    step: Step
    outdir: Path
    code: int
    seconds: float
    note: str = ""


def project_folder(inputs, output_dir: str, cwd: Path) -> Path:
    """The folder holding every step's LUCI_<LAYER>/ folders."""
    if output_dir:
        chosen = Path(output_dir).expanduser()
        chosen = chosen if chosen.is_absolute() else cwd / chosen
    else:
        source = inputs.resolved(cwd).source_folder() if inputs is not None and inputs.kind() else None
        chosen = source or cwd
    return results_root(chosen.resolve())


def run_workflow(steps: list[Step], inputs, *, output_dir: str = "", dry_run: bool = False,
                 cwd: Path | None = None, luci_argv: list[str] | None = None, runner=None) -> int:
    """Run the steps in order in one project folder; returns the first non-zero exit code.

    ``runner(spec, variant, native, output_dir=..., inputs=..., dry_run=..., luci_argv=...,
    workflow=...)`` defaults to :func:`luci.execution.run_program` (tests replace it).
    """
    from .inputs import LuciInputs
    if runner is None:
        from .execution import run_program as runner
    cwd = Path(cwd or Path.cwd())
    problems = validate(steps, inputs.kind() if inputs is not None else "")
    if problems:
        raise WorkflowError("The workflow cannot run:\n" + "\n".join("  - " + p for p in problems))
    root = project_folder(inputs, output_dir, cwd)
    resolved = inputs.resolved(cwd) if inputs is not None and inputs.kind() else inputs
    targets = Path(resolved.molecules) if resolved is not None and resolved.molecules else None
    route = " -> ".join(step.spec.name for step in steps)
    command = "luci " + " ".join(_quote(t) for t in (luci_argv or []))
    print(f"[LUCI] Workflow: {route}", flush=True)
    print(f"[LUCI] Project folder: {root}", flush=True)
    results: list[StepResult] = []
    started = datetime.now()
    code = 0
    for number, step in enumerate(steps, 1):
        spec = step.spec
        variant = spec.variant(step.variant or None)
        native = list(step.flags)
        for flag, value in STEP_DEFAULTS.get(spec.key, ()):
            if flag not in native:
                native += [flag, value]
        step_inputs = resolved if number == 1 else None
        note = ""
        if number > 1:
            previous = results[-1]
            how = FLOW[previous.step.program][spec.key]
            if how == "structures":
                folder = previous.outdir if dry_run else structures_for_next(previous.step.spec, previous.outdir)
                step_inputs = LuciInputs(structures=str(folder),
                                         skip_invalid=bool(resolved and resolved.skip_invalid))
                note = f"3D structures from {previous.step.spec.name}"
            else:  # a descriptor table for ROBERT
                own = native[native.index("--csv_name") + 1] if "--csv_name" in native else ""
                source = Path(own) if own else targets
                if source is not None and not source.is_absolute():
                    source = cwd / source
                if source is None:
                    raise WorkflowError("ROBERT needs the measured values: start the workflow from a "
                                        "molecule CSV that has them, or give ROBERT --csv_name "
                                        "targets.csv (code_name and the measured column).")
                y = native[native.index("--y") + 1] if "--y" in native else ""
                merged = program_dir(root, spec) / f"{previous.step.spec.key}_descriptors_{y or 'y'}.csv"
                if not dry_run:
                    table = table_for_next(previous.step.spec, previous.outdir, previous.step.flags)
                    merged, count, left_out = merge_for_robert(table, source, merged, y)
                    print(f"[LUCI] Step {number}: {count} molecules with descriptors from {table.name} "
                          f"and {y or 'the measured values'} from {source.name} -> {merged.name}", flush=True)
                    if left_out:
                        print("[LUCI] Left out: " + ", ".join(left_out[:15]), flush=True)
                if "--csv_name" in native:
                    native[native.index("--csv_name") + 1] = str(merged)
                else:
                    native = ["--csv_name", str(merged), *native]
                note = f"descriptors of {previous.step.spec.name} joined with the measured values"
        print(f"\n[LUCI] ===== Step {number} of {len(steps)}: {spec.name} =====", flush=True)
        begin = time.time()
        # Each step's own LUCI command (it reruns that step alone), and the workflow it is part of.
        own = [spec.layer, "--backend", spec.key]
        if step.variant:
            own += ["--variant", step.variant]
        own += _input_flags(step_inputs) + ["--output-dir", str(root), "--", *native]
        if dry_run and number > 1:
            # The previous step's results do not exist yet: show what this step would run.
            print("[LUCI] (dry run) " + " ".join(_quote(t) for t in ["luci", *own]), flush=True)
            results.append(StepResult(step, program_dir(root, spec), 0, 0.0, note))
            continue
        code = runner(spec, variant, native, output_dir=str(root), inputs=step_inputs, dry_run=dry_run,
                      luci_argv=own, workflow=f"step {number} of {len(steps)} ({route}); {command}")
        results.append(StepResult(step, program_dir(root, spec), code, time.time() - begin, note))
        if code != 0:
            print(f"[LUCI] Step {number} ({spec.name}) failed with exit code {code}: the workflow stops "
                  "here. Fix it and run the workflow again (finished steps reuse their folders).",
                  flush=True)
            break
    if not dry_run:
        data = write_workflow_record(root, steps, results, command, started, code)
        print(f"[LUCI] The workflow is written in {data}", flush=True)
    return code


def _input_flags(inputs) -> list[str]:
    if inputs is None or not inputs.kind():
        return []
    if inputs.molecules:
        flags = ["--molecules", inputs.molecules]
    elif inputs.molecule:
        flags = ["--molecule", inputs.molecule] + (["--code-name", inputs.code_name] if inputs.code_name else [])
    else:
        flags = ["--structures", inputs.structures]
    return flags + (["--skip-invalid"] if inputs.skip_invalid else [])


def write_workflow_record(root: Path, steps: list[Step], results: list[StepResult], command: str,
                          started: datetime, code: int) -> Path:
    """Append the workflow to ``<project>/LUCI_workflows.dat``."""
    from .layout import _field, run_citations
    path = root / WORKFLOW_FILE
    lines: list[str] = []
    if not path.exists():
        lines += [RULE, "LUCI_workflows.dat - workflows run in this project folder",
                  "One block per workflow, oldest first. Each step is also explained in the",
                  "LUCI_data.dat of its layer (LUCI_<LAYER>/LUCI_data.dat).", RULE, ""]
    total = sum(r.seconds for r in results)
    outcome = "finished correctly" if code == 0 and len(results) == len(steps) else \
        f"stopped at step {len(results)} of {len(steps)} (exit code {code})"
    lines += ["-" * 78, f"{started:%Y-%m-%d %H:%M:%S}  Workflow: "
              + " -> ".join(s.spec.name for s in steps), "-" * 78,
              f"Result       : {outcome}", f"Duration     : {_duration(total)}"]
    lines += _field("Command line", command)
    for number, step in enumerate(steps, 1):
        result = results[number - 1] if number <= len(results) else None
        try:
            folder = result.outdir.relative_to(root).as_posix() if result else "(not run)"
        except ValueError:
            folder = str(result.outdir)
        state = ("not run" if result is None else "exit code 0" if result.code == 0
                 else f"failed, exit code {result.code}")
        lines.append(f"Step {number}       : {step.spec.name} -> {folder} ({state})")
        if result is not None and result.note:
            lines.append(f"               input: {result.note}")
        if step.flags:
            lines.append("               options: " + " ".join(step.flags))
    cites: list[str] = []
    for step, result in zip(steps, results):
        variant = step.spec.variant(step.variant or None)
        kind = "structures" if result.note.startswith("3D") else ""
        for cite in run_citations(step.spec, variant, step.flags, kind):
            if cite not in cites:
                cites.append(cite)
    for number, cite in enumerate(cites):
        wrapped = textwrap.wrap(cite, 78 - 17, break_on_hyphens=False, break_long_words=False)
        lines.append(("Cite         : " if number == 0 else " " * 15) + "- " + wrapped[0])
        lines += [" " * 17 + line for line in wrapped[1:]]
    lines.append("")
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    return path


def _duration(seconds: float) -> str:
    from .layout import _duration as duration
    return duration(seconds)


def explain_routes(have: set[str], want: str, inputs: list[str] | None = None) -> str:
    """Text listing every route and the command that runs it (luci workflow --have/--want)."""
    found = routes(have, want)
    have_text = ", ".join(HAVE_LABELS.get(h, h) for h in sorted(have))
    lines = [f"From {have_text} to {WANT_LABELS[want]}: {len(found)} route(s)."]
    if not found:
        lines.append("No program chain gets there. Check what you have (--have) or choose another result.")
    for number, route in enumerate(found, 1):
        steps = [Step(key) for key in route]
        for step in steps:
            if step.program == "robert":
                step.flags = ["--y", "<column>"]
        example = inputs if inputs is not None else _example_input(have)
        lines += ["", f"{number}. {route_text(route)}", "   " + command_line(steps, example)]
    return "\n".join(lines)


def _example_input(have: set[str]) -> list[str]:
    if "smiles" in have:
        return ["--molecules", "mols.csv"]
    if "structures" in have:
        return ["--structures", "structures/"]
    return []


__all__ = ["FLOW", "HAVE_LABELS", "STEP_DEFAULTS", "Step", "WANT_LABELS", "WorkflowError", "command_line",
           "explain_routes", "merge_for_robert", "next_programs", "parse_steps", "project_folder",
           "route_text", "routes", "run_workflow", "validate"]
