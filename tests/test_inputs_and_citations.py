"""Unified inputs that also take each program's own format, and the references written
in LUCI_data.dat."""

from pathlib import Path

import pytest

from luci.chem.molecules import read_molecules
from luci.inputs import InputError, prepare_reaction_tables
from luci.layout import run_citations
from luci.registry import PROGRAMS, program, program_available
from luci.registry import citations as C


def test_molecule_csv_in_the_programs_own_layout(tmp_path):
    path = tmp_path / "thermomlip.csv"
    path.write_text("id,smiles\nethanol,CCO\n")
    plain = read_molecules(path)
    assert not plain.file_ok  # LUCI's own layout needs code_name
    native = read_molecules(path, (("code_name", "id"), ("smiles", "smiles")), "ThermoMLIP")
    assert native.file_ok and native.records[0].name == "ethanol" and native.records[0].smiles == "CCO"
    assert any("ThermoMLIP's own name" in issue.message for issue in native.issues)
    # AQME's capital SMILES is LUCI's smiles already (case does not matter).
    path.write_text("SMILES,code_name\nCCO,ethanol\n")
    assert read_molecules(path).file_ok


def test_reaction_csv_becomes_the_text_file_ts_tools_reads(tmp_path):
    spec = program("ts_tools")
    good = tmp_path / "rxn.csv"
    good.write_text("code_name,reaction\nR1,[C:1][Cl:2].[Br-:3]>>[C:1][Br:3].[Cl-:2]\nR 2,CC>>C=C\n")
    tokens, lines = prepare_reaction_tables(spec, ["--input-file", str(good)], tmp_path / "out")
    written = Path(tokens[1])
    assert written.suffix == ".txt" and written.read_text().splitlines() == [
        "R1 [C:1][Cl:2].[Br-:3]>>[C:1][Br:3].[Cl-:2]", "R_2 CC>>C=C"]
    assert "2, written for TS-tools" in lines[0]
    # TS-tools' own text file passes as it is.
    own = tmp_path / "reactions.txt"
    own.write_text("R1 CC>>C=C\n")
    assert prepare_reaction_tables(spec, ["--input-file", str(own)], tmp_path / "out")[0][1] == str(own)
    bad = tmp_path / "bad.csv"
    bad.write_text("code_name,reaction\nR1,CCO\nR1,CC>>C=C\n")
    with pytest.raises(InputError, match="no '>>'"):
        prepare_reaction_tables(spec, ["--input-file", str(bad)], tmp_path / "out")


def test_every_available_program_has_a_reference():
    missing = [p.key for p in PROGRAMS if program_available(p) and not p.citation]
    assert not missing, f"programs without a citation: {missing}"


def test_references_follow_the_options_of_the_run():
    csearch = program("aqme_csearch")
    rdkit = run_citations(csearch, csearch.variant(), ["--program", "rdkit"])
    crest = run_citations(csearch, csearch.variant(), ["--program", "crest"])
    assert rdkit[0] == C.AQME and C.RDKIT in rdkit and C.CREST not in rdkit
    assert C.CREST in crest and C.XTB in crest
    famex = program("famex_minima")
    default = run_citations(famex, famex.variant(), [], "molecules")
    assert C.UMA in default and C.RDKIT in default  # UMA is FAMEX's default potential
    aimnet = run_citations(famex, famex.variant(), ["--backend", "aimnet2"], "structures", converted=True)
    assert C.AIMNET2 in aimnet and C.UMA not in aimnet and C.RDKIT not in aimnet
    assert aimnet[-1] == C.OPEN_BABEL  # LUCI converted the structures with Open Babel
    tstools = program("ts_tools")
    assert C.GFN2 in run_citations(tstools, tstools.variant("xtb"), [])
    assert C.UMA in run_citations(tstools, tstools.variant("mlip"), [])
    # A program's own input flag given by hand counts as that input.
    assert C.RDKIT in run_citations(famex, famex.variant(), ["--molecules", "m.csv"])


def test_luci_data_writes_every_reference(luci_home, tmp_path):
    from luci.layout import RunRecord
    spec = program("famex_minima")
    outdir = tmp_path / "LUCI_STRUCT" / "FAMEX_MINIMA"
    outdir.mkdir(parents=True)
    record = RunRecord(spec, spec.variant(), "FAMEX", outdir, tmp_path, native=["--backend", "tblite"],
                       input_kind="structures", converted=True)
    record.begin()
    text = record.finish(0).read_text(encoding="utf-8")
    joined = " ".join(text.split())
    for cite in (C.FAMEX, C.GFN2, C.OPEN_BABEL):
        assert " ".join(cite.split()) in joined
    assert text.count("Cite         : - ") == 1  # one label, every reference a bullet under it
    assert text.count("               - ") >= 2
