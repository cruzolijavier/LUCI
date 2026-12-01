"""LUCI's standard inputs, turned into what each program expects.

The user gives LUCI one of three things, the same way for every program:

* ``--molecules mols.csv``   a CSV with ``smiles`` and ``code_name`` columns
* ``--molecule SMILES``      one SMILES (``--code-name`` names it)
* ``--structures folder``    a folder of 3D structures

:func:`materialize` checks them (the CSV, the names, the structure files),
reports problems in plain words, and writes the program's own input: AQME's
``SMILES,code_name`` CSV, ThermoMLIP's ``id,smiles``, a folder of SDF files
(converted by Open Babel inside the program's environment)... The tokens it
returns are prepended to the program's native arguments.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import subprocess
import uuid

from .chem.issues import Issue
from .chem.molecules import (
    MoleculeSet, dropped_columns, format_report, read_molecules, single_molecule, write_native,
)
from .chem.structures import (
    STRUCTURE_SUFFIXES, SUFFIX_LIST, FolderResult, StructureFile, format_folder_report,
    plan_file, prepare_folder,
)
from .registry import ENV_BY_KEY, InputMode, ProgramSpec

KIND_LABELS = {
    "molecules": "a molecule CSV (smiles, code_name)",
    "smiles": "one SMILES",
    "structures": "a folder of 3D structures",
}
STRUCTURE_WORK_DIR = "input_sdf"
INPUT_COPY_DIR = Path(".luci") / "inputs"


class InputError(ValueError):
    """The input cannot be used; the message lists the problems and their fixes."""


@dataclass
class LuciInputs:
    molecules: str = ""
    molecule: str = ""
    code_name: str = ""
    structures: str = ""
    skip_invalid: bool = False

    def kind(self) -> str:
        if self.molecules:
            return "molecules"
        if self.molecule:
            return "smiles"
        if self.structures:
            return "structures"
        return ""

    def resolved(self, base: Path) -> "LuciInputs":
        """The same inputs with absolute paths (relative ones are read from ``base``)."""
        def absolute(value: str) -> str:
            if not value:
                return value
            path = Path(value).expanduser()
            return str((path if path.is_absolute() else base / path).resolve())
        return LuciInputs(absolute(self.molecules), self.molecule, self.code_name,
                          absolute(self.structures), self.skip_invalid)

    def source_folder(self) -> Path | None:
        """The folder the input lives in (decides AQME's CSEARCH/, CMIN/ subfolders)."""
        if self.molecules:
            return Path(self.molecules).expanduser().resolve().parent
        if self.structures:
            return Path(self.structures).expanduser().resolve()
        return None

    def as_args(self) -> list[str]:
        args: list[str] = []
        if self.molecules:
            args += ["--molecules", self.molecules]
        if self.molecule:
            args += ["--molecule", self.molecule]
            if self.code_name:
                args += ["--code-name", self.code_name]
        if self.structures:
            args += ["--structures", self.structures]
        if self.skip_invalid:
            args.append("--skip-invalid")
        return args


@dataclass
class Materialized:
    """What LUCI prepared: tokens for the program and what to tell the user."""

    tokens: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    # code_name of every molecule / stem of every structure file handed over.
    names: list[str] = field(default_factory=list)
    molecules: MoleculeSet | None = None
    structures: FolderResult | None = None


def accepted_kinds(program: ProgramSpec) -> list[str]:
    return [mode.kind for mode in program.input_modes if mode.kind]


def mode_for(program: ProgramSpec, kind: str) -> InputMode:
    for mode in program.input_modes:
        if mode.kind == kind:
            return mode
    accepted = [KIND_LABELS[k] for k in accepted_kinds(program)]
    takes = " or ".join(accepted) if accepted else "its own input flags only"
    raise InputError(f"{program.name} does not take {KIND_LABELS.get(kind, kind)}; it takes {takes}.")


def molecules_mode(program: ProgramSpec) -> InputMode | None:
    return next((m for m in program.input_modes if m.kind == "molecules"), None)


def native_input_flags(program: ProgramSpec) -> set[str]:
    """The program's own flags for its standard inputs (--input, --smi, --name...)."""
    flags = set()
    for mode in program.input_modes:
        if mode.kind:
            flags.update(f for f in (mode.flag, mode.name_flag) if f)
    return flags


def _input_tokens(mode: InputMode, glob_value: str) -> list[str]:
    return [mode.flag, glob_value] if mode.flag else [glob_value]


def _blocking(lines: list[str], what: str, skip_hint: bool) -> InputError:
    message = [f"The {what} has problems that would make the program fail:"]
    message += ["  " + line for line in lines]
    if skip_hint:
        message.append("Fix them, or add --skip-invalid to run without them.")
    return InputError("\n".join(message))


def materialize(program: ProgramSpec, inputs: LuciInputs, outdir: Path, *,
                structures_dir: Path | None = None, dry_run: bool = False,
                converter=None) -> Materialized:
    """Check the input and write the program's version of it."""
    kind = inputs.kind()
    result = Materialized()
    if kind in ("molecules", "smiles"):
        return _molecules(program, inputs, outdir, result, dry_run)
    if kind == "structures":
        return _structures(program, inputs, structures_dir or outdir, result, dry_run, converter)
    return result


def _file_name(stem: str) -> str:
    """A file name every program accepts (AQME splits paths on ',', '[' and ']')."""
    return re.sub(r"[^\w.-]+", "_", stem).strip("._") or "molecules"


def _molecules(program: ProgramSpec, inputs: LuciInputs, outdir: Path, result: Materialized,
               dry_run: bool) -> Materialized:
    kind = inputs.kind()
    mode = mode_for(program, kind)
    if kind == "smiles":
        molset = single_molecule(inputs.molecule, inputs.code_name)
    else:
        native_mode = mode if mode.kind == "molecules" else molecules_mode(program)
        molset = read_molecules(inputs.molecules, native_mode.columns if native_mode else (), program.name)
    result.molecules = molset
    report = format_report(molset)
    if not molset.file_ok:
        raise _blocking(report, "molecule CSV", False)
    if not molset.records:
        raise InputError("The molecule CSV has no molecules.")
    errors = [r for r in molset.records if not r.ok]
    if errors and (kind == "smiles" or not inputs.skip_invalid):
        raise _blocking(report, "molecule input" if kind == "smiles" else "molecule CSV",
                        kind == "molecules")
    valid = molset.valid()
    if not valid:
        raise InputError("None of the molecules can be used:\n" + "\n".join("  " + l for l in report))
    source = "typed SMILES" if kind == "smiles" else Path(inputs.molecules).name
    result.lines.append(f"Molecules ({source}): {molset.summary()}")
    result.lines += report
    if errors:
        result.lines.append(f"Left out {len(errors)} molecule(s) with errors: "
                            + ", ".join(r.code_name or r.where() for r in errors[:10])
                            + (" ..." if len(errors) > 10 else ""))
    result.names = [r.name for r in valid]
    if kind == "smiles" and mode.flag:
        record = valid[0]
        result.tokens = [mode.flag, record.smiles]
        if mode.name_flag:
            result.tokens += [mode.name_flag, record.name]
        elif inputs.code_name:
            result.lines.append(f"{program.name} does not use a code_name for one SMILES; "
                                f"'{inputs.code_name}' is ignored.")
        return result
    # A CSV in the program's layout (also for one typed SMILES when the program
    # only reads files).
    target_mode = mode if mode.kind == "molecules" else molecules_mode(program)
    if target_mode is None:  # pragma: no cover - registry validation forbids it
        raise InputError(f"{program.name} has no molecule CSV input.")
    dropped = dropped_columns(molset, target_mode.columns, target_mode.keep_extra)
    if dropped and kind == "molecules":
        result.lines.append(f"Columns not passed to {program.name}: {', '.join(dropped)}.")
    stem = Path(inputs.molecules).stem if kind == "molecules" else (valid[0].name or "molecule")
    target = outdir / INPUT_COPY_DIR / f"{_file_name(stem)}.csv"
    if not dry_run:
        write_native(molset, target, target_mode.columns, target_mode.keep_extra, skip_invalid=True)
    result.tokens = [target_mode.flag, str(target)] if target_mode.flag else [str(target)]
    return result


def _structures(program: ProgramSpec, inputs: LuciInputs, base: Path, result: Materialized,
                dry_run: bool, converter) -> Materialized:
    mode = mode_for(program, "structures")
    folder = Path(inputs.structures).expanduser()
    prepared = prepare_folder(folder, base / STRUCTURE_WORK_DIR, converter, dry_run=dry_run,
                              skip_invalid=inputs.skip_invalid)
    result.structures = prepared
    report = format_folder_report(prepared)
    if not prepared.files:
        raise _blocking(report or [prepared.summary()], "folder of structures", False)
    failed = [item for item in prepared.files if not item.ok]
    if failed and not inputs.skip_invalid:
        raise _blocking(report, "folder of structures", True)
    usable = [item for item in prepared.files if item.ok and item.target is not None]
    if not usable:
        raise InputError("None of the structure files can be used:\n" + "\n".join("  " + l for l in report))
    result.lines.append(f"Structures ({folder.name}): {prepared.summary()}")
    converted = [item for item in usable if item.action == "convert"]
    if converted:
        verb = "will be converted" if dry_run else "converted"
        result.lines.append(f"{len(converted)} file(s) {verb} to SDF with Open Babel in {prepared.folder}")
    result.lines += report
    if failed:
        result.lines.append(f"Left out {len(failed)} file(s) that cannot be used: "
                            + ", ".join(item.source.name for item in failed[:10]))
    result.names = [item.target.stem for item in usable]
    if set("[]*?") & set(str(prepared.folder)):
        raise InputError(f"The path {prepared.folder} contains [, ], * or ?, which the programs read "
                         "as wildcards, so they would not find the files. Rename the folder (or "
                         "choose an output folder) without those characters.")
    pattern = mode.pattern if mode.pattern and mode.pattern != "*" else "*.sdf"
    result.tokens = _input_tokens(mode, str(prepared.folder / pattern))
    return result


def structure_option_values(program: ProgramSpec, native: list[str], style: str = "gnu"):
    """(index, prefix, option, value) of every structure-file option set in ``native``."""
    from .commands import flag_for
    wanted = {flag_for(o.native_flag or o.key, style): o for o in program.options
              if o.kind == "path" and o.structure}
    found = []
    for index, token in enumerate(native):
        name, equals, value = token.partition("=")
        if equals and name in wanted:
            found.append((index, name + "=", wanted[name], value))
        elif token in wanted and index + 1 < len(native):
            found.append((index + 1, "", wanted[token], native[index + 1]))
    return found


REACTION_COLUMNS = ("reaction", "reaction_smiles", "rxn_smiles", "rxn", "reaction_smi", "smiles")


def prepare_reaction_tables(program: ProgramSpec, native: list[str], outdir: Path, *,
                            dry_run: bool = False) -> tuple[list[str], list[str]]:
    """A reaction CSV (code_name, reaction) given where a program wants its text list of
    reactions (TS-tools: "<id> <reaction SMILES>" per line) -> that text file.

    The program's own text file passes unchanged. Returns (tokens, report lines).
    """
    from .chem.molecules import NAME_ALIASES, NAME_COLUMN, name_issues
    from .chem.table import read_table
    flags = {m.flag: m for m in program.input_modes if m.table == "reactions" and m.flag}
    tokens, lines = list(native), []
    for index, token in enumerate(native[:-1]):
        mode = flags.get(token)
        path = Path(native[index + 1]).expanduser()
        if mode is None or path.suffix.lower() != ".csv":
            continue
        table = read_table(path, what="reaction CSV")
        problems = [issue.text() for issue in table.issues if issue.level == "error"]
        name_col = table.column(NAME_COLUMN, *NAME_ALIASES) if table.ok else None
        rxn_col = table.column(*REACTION_COLUMNS) if table.ok else None
        if table.ok and name_col is None:
            problems.append("There is no code_name column.")
        if table.ok and rxn_col is None:
            problems.append("There is no reaction column (reaction, reaction_smiles or rxn_smiles).")
        written, seen = [], set()
        if not problems:
            for line, row in zip(table.lines, table.rows):
                cells = row + [""] * (len(table.header) - len(row))
                name, rxn = cells[name_col].strip(), cells[rxn_col].strip()
                safe, issues = name_issues(name)
                errors = [i.text() for i in issues if i.level == "error"]
                if not rxn:
                    errors.append("the reaction cell is empty")
                elif ">>" not in rxn:
                    errors.append("the reaction has no '>>' (reactants>>products)")
                if safe.lower() in seen:
                    errors.append(f"the code_name {safe} is repeated")
                if errors:
                    problems.append(f"Line {line} ({name or 'no name'}): " + "; ".join(errors))
                    continue
                seen.add(safe.lower())
                written.append(f"{safe} {rxn}")
        if problems or not written:
            raise InputError(f"The reaction CSV {path.name} cannot be used:\n"
                             + "\n".join("  " + p for p in (problems or ["It has no reactions."])))
        target = outdir / INPUT_COPY_DIR / (_file_name(path.stem) + ".txt")
        if not dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("\n".join(written) + "\n", encoding="utf-8")
        tokens[index + 1] = str(target)
        lines.append(f"Reactions ({path.name}): {len(written)}, written for {program.name} as {target.name}")
    return tokens, lines


STRUCTURE_OPTION_MANIFEST = ".luci-structure-options.json"


def prepare_structure_options(program: ProgramSpec, native: list[str], work_dir: Path, *,
                              style: str = "gnu", converter=None,
                              dry_run: bool = False) -> tuple[list[str], list[str]]:
    """Single structure files given in options (FAMEX's reactant and product) -> SDF.

    Each file is read like the files of a structures folder: SDF is used as it is,
    Gaussian/ORCA files give their last geometry with its charge and multiplicity,
    the rest is converted by Open Babel in the program's environment. The SDF goes to
    ``work_dir/<option>/`` and replaces the path in the returned tokens. Files LUCI did
    not write there are never replaced. Returns (tokens, report lines).
    """
    found = structure_option_values(program, native, style)
    if not found:
        return native, []
    tokens = list(native)
    lines: list[str] = []
    summary: list[str] = []
    jobs: list[StructureFile] = []
    written: dict[Path, list[str]] = {}
    for index, prefix, option, value in found:
        path = Path(value).expanduser()
        if not path.is_file():
            raise InputError(f"{option.label}: {value} is not a file. Choose one 3D structure "
                             f"file ({SUFFIX_LIST}).")
        if path.suffix.lower() not in STRUCTURE_SUFFIXES:
            raise InputError(f"{option.label}: LUCI cannot read {path.name}. Use {SUFFIX_LIST}.")
        item = plan_file(path)
        errors = [issue.text() for issue in item.issues if issue.level == "error"]
        if errors or not item.ok:
            raise InputError(f"{option.label} ({path.name}): " + " ".join(errors or ["cannot be used."]))
        for issue in item.issues:
            lines.append(f"{option.label} ({path.name}) {issue.level.upper()}: {issue.text()}")
        if item.structures > 1:
            lines.append(f"{option.label} ({path.name}): {item.structures} structures in the file, "
                         "the first one is used.")
        summary.append(f"{option.label}: {path.name}")
        if item.action == "use":
            continue
        folder = work_dir / _file_name(option.key)
        item.target = folder / (_file_name(path.stem) + ".sdf")
        tokens[index] = prefix + str(item.target)
        verb = "will be converted" if dry_run else "converted"
        lines.append(f"{path.name} {verb} to SDF with Open Babel ({item.target})")
        jobs.append(item)
        written.setdefault(folder, []).append(item.target.name)
    lines.insert(0, "; ".join(summary))
    if dry_run or not jobs:
        return tokens, lines
    for folder, names in written.items():
        folder.mkdir(parents=True, exist_ok=True)
        manifest = _load_option_manifest(folder)
        for name in names:
            if (folder / name).exists() and name not in manifest:
                raise InputError(f"{folder / name} exists and was not made by LUCI; it is left "
                                 "alone. Move it, or choose another output folder.")
    if converter is None:
        raise InputError("No converter available for these structures.")
    converter(jobs, work_dir)
    failed = [f"{item.source.name}: " + " ".join(i.text() for i in item.issues if i.level == "error")
              for item in jobs if not item.ok]
    for folder, names in written.items():
        manifest = _load_option_manifest(folder)
        manifest.update({name: True for name in names})
        (folder / STRUCTURE_OPTION_MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    if failed:
        raise InputError("Could not convert to SDF:\n" + "\n".join("  " + line for line in failed))
    for item in jobs:
        for issue in item.issues:
            if issue.level == "warning":
                lines.append(f"{item.source.name} WARNING: {issue.text()}")
    return tokens, lines


def _load_option_manifest(folder: Path) -> dict:
    try:
        data = json.loads((folder / STRUCTURE_OPTION_MANIFEST).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def openbabel_converter(manager, env_key: str):
    """Convert structure files with Open Babel inside ``env_key`` (see runners/to_sdf.py)."""
    from .envs.manager import python_runner_path

    def convert(items: list[StructureFile], work_dir: Path) -> None:
        scratch = work_dir / ".luci-tmp"
        scratch.mkdir(parents=True, exist_ok=True)
        stamp = uuid.uuid4().hex[:12]  # two runs on the same folder never share these files
        job = scratch / f"to_sdf-{stamp}.json"
        results_file = scratch / f"to_sdf-{stamp}-results.json"
        job.write_text(json.dumps({
            "results": str(results_file),
            "files": [{"source": str(item.source), "text": item.text, "fmt": item.fmt,
                       "target": str(item.target), "name": item.source.stem,
                       "charge": item.charge, "mult": item.mult} for item in items],
        }), encoding="utf-8")
        argv = manager.run_argv(env_key, ["python", str(python_runner_path("to_sdf")), str(job)])
        title = ENV_BY_KEY[env_key].title if env_key in ENV_BY_KEY else env_key
        try:
            run = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, timeout=3600)
            results = json.loads(results_file.read_text(encoding="utf-8"))
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            output = getattr(locals().get("run"), "stdout", b"") or b""
            detail = output.decode("utf-8", "replace").strip().splitlines()[-1:] or [str(exc)]
            raise InputError(f"Could not convert the structures to SDF with Open Babel in the "
                             f"{title} environment: {detail[0]}") from None
        finally:
            for path in (job, results_file):
                try:
                    path.unlink()
                except OSError:
                    pass
            try:
                scratch.rmdir()
            except OSError:
                pass
        if "_fatal" in results:
            raise InputError(f"{results['_fatal']} ({title}). Update the environment: Tools > "
                             f"Environments, or luci env update {env_key}.")
        for item in items:
            outcome = results.get(str(item.target), {"ok": False, "error": "Not converted."})
            if outcome.get("ok"):
                item.structures = outcome.get("structures", 1)
                for warning in outcome.get("warnings", []):
                    item.issues.append(Issue("warning", "charge", warning))
            else:
                item.issues.append(Issue("error", "convert", outcome.get("error", "Not converted.")))
    return convert


def missing_outputs(names: list[str], folder: Path, pattern: str) -> list[str]:
    """Inputs that produced no file matching ``pattern``.

    AQME 2.1 writes <name>_rdkit.sdf (CSEARCH), <name>.sdf (CMIN) and, for an
    SDF holding several molecules, <name>_1_rdkit.sdf, <name>_2_rdkit.sdf...
    """
    if not pattern or not names or not folder.is_dir():
        return []
    suffix = Path(pattern).suffix
    stems = [path.stem.lower() for path in folder.glob("*" + suffix)
             if path.is_file() and path.stat().st_size > 0]
    missing = []
    for name in names:
        key = name.lower()
        if not any(stem == key or stem.startswith(key + "_") for stem in stems):
            missing.append(name)
    return missing


def issue_lines(issues: list[Issue]) -> list[str]:
    return [f"{issue.level.upper()}: {issue.text()}" for issue in issues]
