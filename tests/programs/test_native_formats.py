"""Each program still takes its own input format, not only LUCI's unified one.

LUCI's standard inputs (a molecule CSV with smiles and code_name, one SMILES, a folder
of 3D structures) work for every program that starts from molecules or structures.
These tests give the programs what their own documentation describes instead:
XYZ files, AQME's CSV, ThermoMLIP's id/smiles CSV, a molSimplify input file, flags
passed straight to the program after "--". Inputs are in inputs/native.
"""

import pytest

from program_helpers import (  # noqa: F401 (luci and work are fixtures)
    luci, read_csv, require_env, sdf_atom_count, sdf_property, sdf_records, work, xyz_frames,
)

pytestmark = pytest.mark.programs


def test_aqme_csearch_with_its_own_csv(work, luci):
    """AQME's own --input (uppercase SMILES column, charge and mult), passed after '--'."""
    require_env("aqme")
    luci(work, "struct", "--backend", "aqme_csearch", "--output-dir", ".", "--",
         "--input", "native/aqme_molecules.csv", "--program", "rdkit", "--sample", "3").ok()
    folder = work / "LUCI_STRUCT" / "AQME_CSEARCH"
    acetate = sdf_records(folder / "acetate_rdkit.sdf")
    assert {sdf_atom_count(r) for r in acetate} == {7}
    assert int(float(sdf_property(acetate[0], "Real charge"))) == -1
    assert (folder / "ethanol_rdkit.sdf").is_file()


def test_aqme_csearch_csv_also_as_luci_molecules(work, luci):
    """The same AQME CSV given as LUCI's --molecules (SMILES in capitals is read as smiles)."""
    require_env("aqme")
    run = luci(work, "struct", "--backend", "aqme_csearch", "--molecules", "native/aqme_molecules.csv",
               "--", "--program", "rdkit", "--sample", "2").ok()
    assert "2 molecules" in run.output
    assert (run.output_folder() / "ethanol_rdkit.sdf").is_file()


def test_dbstep_reads_an_xyz_file_itself(work, luci):
    require_env("dbstep")
    run = luci(work, "feat", "--backend", "dbstep", "--output-dir", ".", "--", "native/methyl.xyz",
               "--sterimol", "--atom1", "1", "--atom2", "2", "--csv", "methyl.csv").ok()
    row = read_csv(run.output_folder() / "methyl.csv")[0]
    assert float(row["bmin"]) == pytest.approx(1.70, abs=0.15)


def test_morfeus_reads_xyz_files(work, luci):
    """Morfeus' own format is XYZ: a file or a folder of them, given after '--'."""
    require_env("morfeus")
    run = luci(work, "feat", "--backend", "morfeus", "--output-dir", ".", "--",
               "--structures", "native", "--descriptors", "[sterimol]", "--atom_1", "1", "--atom_2", "2").ok()
    rows = {row["code_name"]: row for row in read_csv(run.output_folder() / "morfeus_descriptors.csv")}
    assert set(rows) == {"methyl", "tert_butyl"}
    assert float(rows["methyl"]["sterimol_B1"]) == pytest.approx(1.70, abs=0.15)
    assert float(rows["methyl"]["sterimol_B1"]) < float(rows["tert_butyl"]["sterimol_B1"])


def test_racerts_reads_an_xyz_file(work, luci):
    require_env("racerts")
    run = luci(work, "struct", "--backend", "racerts", "--output-dir", ".", "--",
               "--structures", "native/tert_butyl.xyz", "--task", "constrained", "--hard", "0 1 2",
               "--seed", "12").ok()
    frames = xyz_frames(run.output_folder() / "tert_butyl_racerts.xyz")
    assert frames and {len(atoms) for _, atoms in frames} == {14}  # C4H9 + the H at the attachment point


def test_famex_reads_an_xyz_file(work, luci):
    require_env("famex")
    run = luci(work, "struct", "--backend", "famex_minima", "--output-dir", ".", "--",
               "--structures", "native/methyl.xyz", "--backend", "tblite").ok()
    folder = run.output_folder()
    rows = read_csv(folder / "famex_results.csv")
    assert rows[0]["name"] == "methyl" and rows[0]["status"] == "ok", rows
    assert len(xyz_frames(folder / "methyl_famex_minima_local.xyz")[0][1]) == 5


def test_molsimplify_runs_its_own_input_file(work, luci):
    require_env("molsimplify")
    run = luci(work, "struct", "--backend", "molsimplify", "--output-dir", ".", "--",
               "--input_file", "native/fe_aqua.inp").ok()
    xyz = sorted(run.output_folder().rglob("fe_aqua*.xyz"))
    assert xyz, "MolSimplify wrote no structure"
    _, atoms = xyz_frames(xyz[0])[0]
    assert len(atoms) == 19 and sum(line.split()[0] == "Fe" for line in atoms) == 1


def test_thermomlip_with_its_own_csv(work, luci):
    """ThermoMLIP's id/smiles CSV given as LUCI's --molecules (id is read as code_name)."""
    require_env("thermomlip")
    run = luci(work, "thermo", "--backend", "thermomlip", "--molecules", "native/thermomlip_molecules.csv").ok()
    assert "read as code_name" in run.output
