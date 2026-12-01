"""MolSimplify inside its environment: run `molsimplify -i <input file>`.

Two ways in: LUCI's options (metal, ligands, counts...), from which this runner
writes the input file, or MolSimplify's own input file (``input_file``), run as
it is. Any other option is passed on as a MolSimplify flag (``--ligalign True``
-> ``-ligalign True``). Results always go to LUCI's output folder.
"""

import os
import re
import subprocess

from _luci_job import as_list, bases, fail, load_job, resolve, say

KNOWN = {"metal", "ligands", "counts", "oxstate", "coord", "geometry", "spin", "ann", "jobname", "name",
         "input_file"}
OUTPUT_FLAGS = ("-rundir", "-name", "-jobdir")


def unique_name(rundir, name):
    """MolSimplify asks (keep/replace/skip) when a job folder exists: never reuse one."""
    base, number = name, 2
    while os.path.exists(os.path.join(rundir, name)) or os.path.exists(os.path.join(rundir, name + ".inp")):
        name, number = "{}_{}".format(base, number), number + 1
    return name


def extra_flags(kwargs):
    """Options LUCI does not know, as MolSimplify flags."""
    lines = []
    for key, value in kwargs.items():
        if key in KNOWN or value in (None, ""):
            continue
        if isinstance(value, (list, tuple)):
            value = ",".join(str(v) for v in value)
        lines.append("-{} {}".format(key.lstrip("-"), value))
    return lines


def from_options(kwargs):
    metal = str(kwargs.get("metal", "")).strip()
    ligands = [str(x) for x in as_list(kwargs.get("ligands"), smiles=True)]
    counts = [str(x) for x in as_list(kwargs.get("counts"))]
    if not metal:
        fail("a metal is required, e.g. fe (or give a MolSimplify input file)")
    if not ligands:
        fail("at least one ligand is required")
    if counts and len(counts) != len(ligands):
        fail("ligands and counts must have the same length")
    lines = ["-core " + metal.lower(), "-lig " + ",".join(ligands)]
    if counts:
        lines.append("-ligocc " + ",".join(counts))
    for key in ("oxstate", "coord", "geometry", "spin"):
        if kwargs.get(key) not in (None, ""):
            lines.append("-{} {}".format(key, kwargs[key]))
    return lines


def from_file(path):
    """The user's own input file, without the lines that choose where results go."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError as exc:
        fail("cannot read the input file {} ({})".format(path, exc))
    lines, name = [], ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        flag = stripped.split()[0].lower()
        if flag == "-name" and len(stripped.split()) > 1:
            name = stripped.split()[1]
        if flag in OUTPUT_FLAGS:
            continue
        lines.append(stripped)
    if not any(line.lower().startswith("-core") for line in lines):
        fail("{} has no -core line: is it a MolSimplify input file?".format(os.path.basename(path)))
    return lines, name


def main():
    kwargs, job = load_job()
    # LUCI already gives MolSimplify its own folder (LUCI_STRUCT/MolSimplify).
    rundir = job["output_dir"]
    os.makedirs(rundir, exist_ok=True)
    if kwargs.get("input_file"):
        source = resolve(kwargs["input_file"], *bases(job))
        lines, own_name = from_file(source)
        say("Running the MolSimplify input file " + source)
        default_name = own_name or os.path.splitext(os.path.basename(source))[0]
    else:
        lines = from_options(kwargs)
        default_name = "complex"
    name = re.sub(r"[^\w.-]+", "_", str(kwargs.get("jobname") or kwargs.get("name") or default_name))
    name = unique_name(rundir, name)
    lines += extra_flags(kwargs)
    # MolSimplify 1.8's ANN models (spin-state and bond-length predictions) were saved
    # with Keras 2 and fail under the Keras 3 in its environment ("Argument(s) not
    # recognized: {'lr': ...}"), which stops the run. The structure does not need them.
    if str(kwargs.get("ann", "")).lower() not in ("true", "1", "yes") \
            and not any(line.lower().startswith("-skipann") for line in lines):
        lines.append("-skipANN True")
    lines += ["-rundir " + rundir, "-name " + name]
    inp = os.path.join(rundir, name + ".inp")
    with open(inp, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    say("MolSimplify input written to " + inp)
    say("\n".join(lines))
    result = subprocess.run(["molsimplify", "-i", inp], cwd=rundir, stdin=subprocess.DEVNULL)
    if result.returncode == 0:
        say("Structures written under " + os.path.join(rundir, name))
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
