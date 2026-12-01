"""Workflows: the routes from what you have to what you want, the super command line,
the hand-over between steps and LUCI_workflows.dat (programs replaced by a fake runner)."""

import csv
from pathlib import Path

import pytest

from luci import cli
from luci.inputs import LuciInputs
from luci.workflows import (
    FLOW, Step, WorkflowError, command_line, merge_for_robert, parse_steps, route_text, routes,
    run_workflow, validate,
)


def test_routes_from_smiles_to_a_model():
    found = [route_text(r) for r in routes({"smiles"}, "pred")]
    assert "AQME QDESCP -> ROBERT" == found[0]  # shortest first
    assert "AQME CSEARCH -> AQME CMIN -> Morfeus -> ROBERT" in found
    assert all(r.endswith("ROBERT") for r in found)
    # racerTS from SMILES gives ground states, never TS guesses for FAMEX TS.
    assert not any("racerTS -> FAMEX TS" in r for r in found)
    for route in routes({"smiles"}, "pred"):
        for a, b in zip(route, route[1:]):
            assert b in FLOW[a]


def test_routes_for_other_goals():
    assert [route_text(r) for r in routes({"structures"}, "react")] == ["FAMEX TS", "racerTS -> FAMEX TS"]
    struct = [route_text(r) for r in routes({"smiles"}, "struct")]
    assert "AQME CSEARCH -> AQME CMIN" in struct and "AQME CSEARCH" in struct
    assert routes({"none"}, "struct") == [["molsimplify"], ["molsimplify", "aqme_cmin"], ["molsimplify", "famex_minima"]]
    design = routes({"table"}, "design")
    assert ["boreact"] not in design and ["edboplus"] in design  # BoReact's code is not public
    assert routes({"qm_output"}, "react") == []


def test_command_line_round_trip():
    steps = parse_steps(["--step", "aqme_csearch", "--program", "rdkit", "--step", "ts_tools:xtb",
                         "--step", "robert", "--y", "yield"])
    assert [(s.program, s.variant, s.flags) for s in steps] == [
        ("aqme_csearch", "", ["--program", "rdkit"]), ("ts_tools", "xtb", []), ("robert", "", ["--y", "yield"])]
    text = command_line(steps, ["--molecules", "my mols.csv"], "project")
    assert text == ('luci workflow --molecules "my mols.csv" --output-dir project --step aqme_csearch '
                    '--program rdkit --step ts_tools:xtb --step robert --y yield')
    with pytest.raises(WorkflowError, match="before the first --step"):
        parse_steps(["--sample", "3"])
    with pytest.raises(WorkflowError, match="Unknown LUCI program"):
        parse_steps(["--step", "nothing"])


def test_validate_explains_what_cannot_follow():
    problems = validate([Step("aqme_csearch"), Step("robert")], "molecules")
    assert any("ROBERT cannot read what AQME CSEARCH gives" in p and "Morfeus" in p for p in problems)
    assert any("--y" in p for p in problems)
    assert validate([Step("morfeus")], "molecules")[0].startswith("Morfeus does not start from SMILES")
    assert validate([Step("aqme_csearch"), Step("morfeus"), Step("robert", flags=["--y", "bp"])],
                    "molecules") == []


def _write(path: Path, rows: list[list]):
    with open(path, "w", newline="") as handle:
        csv.writer(handle).writerows(rows)


def test_descriptors_join_the_measured_values(tmp_path):
    table, targets = tmp_path / "desc.csv", tmp_path / "mols.csv"
    # Two conformers of ethanol (Boltzmann: the second is 10 kcal/mol higher, weight ~0).
    _write(table, [["code_name", "structure", "energy", "sasa_area", "label"],
                   ["ethanol_rdkit", 1, 0.0, 100.0, "a"], ["ethanol_rdkit", 2, 10.0, 200.0, "b"],
                   ["propanol_rdkit", 1, "", 150.0, "c"], ["unknown_rdkit", 1, "", 1.0, "d"]])
    _write(targets, [["smiles", "code_name", "bp_C"], ["CCO", "ethanol", 78.4], ["CCCO", "propanol", ""]])
    out, count, left_out = merge_for_robert(table, targets, tmp_path / "merged.csv", "bp_C")
    rows = list(csv.DictReader(out.open()))
    assert count == 1 and rows[0]["code_name"] == "ethanol" and rows[0]["bp_C"] == "78.4"
    assert float(rows[0]["sasa_area"]) == pytest.approx(100.0, abs=1e-3)
    assert set(rows[0]) == {"code_name", "bp_C", "sasa_area"}  # bookkeeping and text columns left out
    assert any("propanol (no bp_C value)" in x for x in left_out)
    assert any(x.startswith("unknown_rdkit") for x in left_out)
    with pytest.raises(WorkflowError, match="no column 'yield'"):
        merge_for_robert(table, targets, tmp_path / "m2.csv", "yield")


def test_run_workflow_hands_results_over(tmp_path, luci_home):
    mols = tmp_path / "mols.csv"
    _write(mols, [["code_name", "smiles", "bp_C"], ["ethanol", "CCO", 78.4], ["propanol", "CCCO", 97.2]])
    calls = []

    def runner(spec, variant, native, *, output_dir, inputs, dry_run, luci_argv, workflow):
        calls.append({"program": spec.key, "native": list(native), "inputs": inputs,
                      "argv": luci_argv, "workflow": workflow, "root": output_dir})
        out = Path(output_dir) / f"LUCI_{spec.layer.upper()}"
        folder = {"aqme_csearch": "AQME_CSEARCH", "morfeus": "Morfeus", "robert": "ROBERT"}[spec.key]
        (out / folder).mkdir(parents=True, exist_ok=True)
        if spec.key == "aqme_csearch":
            (out / folder / "ethanol_rdkit.sdf").write_text("x")
        if spec.key == "morfeus":
            _write(out / folder / "morfeus_descriptors.csv",
                   [["code_name", "structure", "sasa_area"], ["ethanol_rdkit", 1, 100], ["propanol_rdkit", 1, 120]])
        return 0

    steps = parse_steps(["--step", "aqme_csearch", "--sample", "2", "--step", "morfeus",
                         "--step", "robert", "--y", "bp_C"])
    code = run_workflow(steps, LuciInputs(molecules=str(mols)), output_dir="project", cwd=tmp_path,
                        luci_argv=["workflow", "--molecules", "mols.csv"], runner=runner)
    assert code == 0
    root = tmp_path / "project"
    assert [c["program"] for c in calls] == ["aqme_csearch", "morfeus", "robert"]
    assert calls[0]["inputs"].molecules == str(mols)
    assert calls[1]["inputs"].structures == str(root / "LUCI_STRUCT" / "AQME_CSEARCH")
    robert = calls[2]["native"]
    merged = Path(robert[robert.index("--csv_name") + 1])
    assert merged.parent == root / "LUCI_PRED" / "ROBERT" and "--names" in robert
    assert [r["code_name"] for r in csv.DictReader(merged.open())] == ["ethanol", "propanol"]
    # Each step's own command reruns it alone; the workflow is named in its LUCI_data block.
    assert calls[1]["argv"][:3] == ["feat", "--backend", "morfeus"] and "--structures" in calls[1]["argv"]
    assert calls[2]["workflow"].startswith("step 3 of 3 (AQME CSEARCH -> Morfeus -> ROBERT)")
    data = (root / "LUCI_workflows.dat").read_text()
    assert "Workflow: AQME CSEARCH -> Morfeus -> ROBERT" in data and "finished correctly" in data
    assert "luci workflow --molecules mols.csv" in data
    assert "input: 3D structures from AQME CSEARCH" in data
    for cite in ("AQME: Automated", "morfeus", "ROBERT: Bridging"):
        assert cite in data


def test_a_failed_step_stops_the_workflow(tmp_path, luci_home):
    mols = tmp_path / "mols.csv"
    _write(mols, [["code_name", "smiles"], ["ethanol", "CCO"]])
    seen = []

    def runner(spec, *args, **kwargs):
        seen.append(spec.key)
        return 3

    code = run_workflow(parse_steps(["--step", "aqme_csearch", "--step", "morfeus"]),
                        LuciInputs(molecules=str(mols)), cwd=tmp_path, runner=runner)
    assert code == 3 and seen == ["aqme_csearch"]
    data = (tmp_path / "LUCI_workflows.dat").read_text()
    assert "stopped at step 1 of 2 (exit code 3)" in data and "Step 2       : Morfeus -> (not run)" in data


def test_cli_lists_routes_and_refuses_bad_chains(capsys, tmp_path, luci_home):
    assert cli.run(["workflow", "--have", "smiles", "--want", "pred"]) == 0
    out = capsys.readouterr().out
    assert "From SMILES to Models and predictions: 23 route(s)" in out
    assert "luci workflow --molecules mols.csv --step aqme_qdescp --step robert" in out
    mols = tmp_path / "m.csv"
    mols.write_text("code_name,smiles\nethanol,CCO\n")
    assert cli.run(["workflow", "--molecules", str(mols), "--step", "aqme_csearch", "--step", "robert"]) == 1
    assert "cannot read what AQME CSEARCH gives" in capsys.readouterr().err
    assert cli.run(["workflow", "--have", "smiles"]) == 2
