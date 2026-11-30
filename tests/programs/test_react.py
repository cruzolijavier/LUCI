"""LUCI-REACT with real inputs: FAMEX TS and TS-tools (needs Gaussian 16, so it runs only
where g16 is)."""

import shutil

import pytest

from program_helpers import (  # noqa: F401 (luci and work are fixtures)
    luci, luci_data, read_csv, require_env, sdf_records, work, xyz_frames,
)

pytestmark = pytest.mark.programs


@pytest.mark.skipif(shutil.which("g16") is None,
                    reason="TS-tools drives xTB through Gaussian 16: g16 is not on PATH")
def test_tstools_sn2_transition_state(work, luci):
    require_env("tstools")
    luci(work, "react", "--backend", "ts_tools", "--variant", "xtb", "--",
         "--input-file", "reactions.txt", "--proc", "2").ok()
    folder = work / "LUCI_REACT" / "TS-tools"
    assert list(folder.rglob("*.xyz")), "TS-tools wrote no transition state"


# --------------------------------------------------------------------------- FAMEX TS
# FAMEX's example reaction (inputs/famex): 12 atoms, AIMNet2 (downloads its weights once).
FAMEX_OPTIONS = ("--backend", "aimnet2", "--device", "cpu")


def test_famex_ts_from_guess_then_irc(work, luci):
    require_env("famex")
    guesses = work / "ts_guesses"
    guesses.mkdir()
    shutil.copy2(work / "famex" / "example_ts.xyz", guesses / "example.xyz")
    run = luci(work, "react", "--backend", "famex_ts", "--structures", "ts_guesses",
               "--output-dir", ".", "--", "--method", "ts_local", "--freq", *FAMEX_OPTIONS).ok()
    folder = work / "LUCI_REACT" / "FAMEX_TS"
    assert run.output_folder() == folder
    row = read_csv(folder / "famex_results.csv")[0]
    assert row["status"] == "ok" and row["n_imaginary"] == "1", row
    assert 200 < float(row["imaginary_cm-1"]) < 500, row  # about 350 cm-1 with AIMNet2
    assert len(sdf_records(folder / "example_famex_ts_local.sdf")) == 1
    # IRC from the optimized TS (the SDF copy LUCI wrote), in the same project folder.
    luci(work, "react", "--backend", "famex_ts", "--structures", "LUCI_REACT/FAMEX_TS",
         "--", "--method", "path_irc", *FAMEX_OPTIONS).ok()
    path = folder / "example_famex_ts_local_famex_path_irc.xyz"
    frames = xyz_frames(path)
    assert len(frames) > 10 and {len(atoms) for _, atoms in frames} == {12}
    irc = [r for r in read_csv(folder / "famex_results.csv") if r["method"] == "path_irc"][0]
    # The transition state is the highest point, inside the path, not at one of its ends.
    assert irc["status"] == "ok", irc
    assert 0 < int(irc["highest_image"]) < len(frames) - 1, irc
    assert max(float(irc["barrier_kcal_mol"]), float(irc["reverse_barrier_kcal_mol"])) > 1, irc
    assert not path.with_suffix(".sdf").exists()  # paths get no SDF copy
    assert "Input from   : LUCI_REACT/FAMEX_TS" in luci_data(work / "LUCI_REACT")


def test_famex_neb_from_reactant_and_product(work, luci):
    """Two single files given as options: LUCI converts them to SDF first."""
    require_env("famex")
    run = luci(work, "react", "--backend", "famex_ts", "--", "--method", "path_neb",
               "--reactant", "famex/example_reactant.xyz", "--product", "famex/example_product.xyz",
               "--name", "example", "--npoints", "5", "--steps", "300", *FAMEX_OPTIONS).ok()
    # Without an output folder, results go next to the reactant.
    folder = work / "famex" / "LUCI_REACT" / "FAMEX_TS"
    assert run.output_folder() == folder
    assert (folder / "input_sdf" / "reactant" / "example_reactant.sdf").is_file()
    frames = xyz_frames(folder / "example_famex_path_neb.xyz")
    assert len(frames) == 5
    row = read_csv(folder / "famex_results.csv")[0]
    # The example's end points are not AIMNet2 minima (and 300 steps do not converge the
    # band): check that the path and its energies are there, not the chemistry.
    assert row["method"] == "path_neb" and row["energy_eV"] and row["highest_image"], row
    assert {len(atoms) for _, atoms in frames} == {12}
    data = luci_data(work / "famex" / "LUCI_REACT")
    assert "Reactant: example_reactant.xyz; Product: example_product.xyz" in data
