"""Building blocks shared by several program descriptions."""

from __future__ import annotations

from .model import InputMode, OptionSpec


def opt(key, label, kind="text", **kwargs) -> OptionSpec:
    """Short constructor so program files read like a table."""
    return OptionSpec(key, label, kind, **kwargs)


def switch(key, label, tooltip, *, group="Options", native_flag="", visible_if=None) -> OptionSpec:
    """An on/off flag emitted bare (``--sterimol``) when ticked."""
    return OptionSpec(key, label, "bool", tooltip=tooltip, group=group, default=False,
                      flag_only=True, native_flag=native_flag, visible_if=visible_if)


def regroup(options, group: str) -> tuple[OptionSpec, ...]:
    return tuple(OptionSpec(**{**o.__dict__, "group": group}) for o in options)


CHARGE_MULT = (
    opt("charge", "Charge", "number", placeholder="Auto", group="Core options",
        row_label="Charge / multiplicity",
        tooltip="Total charge of the molecule and its spin multiplicity (2S+1)."),
    opt("mult", "Multiplicity", "number", placeholder="Auto", group="Core options", same_row=True),
)


def constraints(*, group="Constraints", atoms=True, complex_type=True, visible_if=None):
    """The AQME constraint block, which several AQME modules accept verbatim."""
    built: list[OptionSpec] = []
    if atoms:
        built.append(opt("constraints_atoms", "Constraint atoms", placeholder="[1,2]", group=group,
                         visible_if=visible_if,
                         tooltip="Atoms restrained near their starting position during the search, as [1,2]."))
    built += [
        opt("constraints_dist", "Distance constraints", placeholder="[[1,2,1.8]]", group=group,
            visible_if=visible_if,
            tooltip="Interatomic distances restrained towards a target value, as [[atom1,atom2,distance]] in Angstrom."),
        opt("constraints_angle", "Angle constraints", placeholder="[[1,2,3,180]]", group=group,
            visible_if=visible_if,
            tooltip="Bond angles restrained towards a target value, as [[atom1,atom2,atom3,degrees]]."),
        opt("constraints_dihedral", "Dihedral constraints", placeholder="[[1,2,3,4,180]]", group=group,
            visible_if=visible_if,
            tooltip="Dihedrals restrained towards a target value, as [[atom1,atom2,atom3,atom4,degrees]]."),
    ]
    if complex_type:
        built.append(opt("complex_type", "Complex type", "choice", group=group, visible_if=visible_if,
                         choices=(("Not set", ""), "squareplanar", "squarepyramidal", "linear", "trigonalplanar"),
                         tooltip="Coordination geometry used to build a metal complex."))
    return tuple(built)


CSV_FILTER = "CSV files (*.csv);;All files (*)"
# Tables are CSV only: LUCI checks them and Excel workbooks break several programs.
TABLE_FILTER = CSV_FILTER
QM_FILTER = "QM outputs (*.log *.out *.extxyz);;All files (*)"
REACTION_FILTER = "Reaction lists (*.txt *.csv);;All files (*)"

# The column layout AQME reads (it also accepts lowercase smiles).
AQME_COLUMNS = (("smiles", "SMILES"), ("code_name", "code_name"))
MOLECULES_HELP = ("CSV with a header and the columns smiles and code_name, one molecule per row. "
                  "Other columns (charge, mult...) are kept. LUCI checks the columns and the names "
                  "before the run; the SMILES are passed on as written.")
SMILES_HELP = "One SMILES, passed on as written. The code_name names the output files."
STRUCTURES_HELP = ("A folder of 3D structures: SDF, XYZ, MOL, MOL2, PDB, Gaussian .gjf/.com and "
                   "Gaussian or ORCA outputs (last geometry). LUCI hands them over as SDF files.")


def molecules_input(flag: str, *, columns=None, keep_extra=True, variant="", help=MOLECULES_HELP,
                    key="molecules") -> InputMode:
    """LUCI's molecule CSV (smiles, code_name), rewritten in the program's layout."""
    from .model import STANDARD_COLUMNS
    return InputMode(key, "Molecules (CSV)", flag, CSV_FILTER, dialog="file", help=help,
                     variant=variant, kind="molecules", columns=columns or STANDARD_COLUMNS,
                     keep_extra=keep_extra)


def smiles_input(flag: str = "", *, name_flag="", variant="", key="smiles") -> InputMode:
    """One typed SMILES. Without ``flag`` LUCI passes it as a one-row molecule CSV."""
    return InputMode(key, "One SMILES", flag, "", dialog="text", help=SMILES_HELP,
                     variant=variant, kind="smiles", name_flag=name_flag)


def structures_input(flag: str, *, key="structures", help=STRUCTURES_HELP) -> InputMode:
    """A folder of 3D structures, handed over as SDF files."""
    return InputMode(key, "Folder of 3D structures", flag, "", dialog="directory", pattern="*.sdf",
                     help=help, kind="structures")


# ---------------------------------------------------------------------------
# FAMEX (STRUCT: minima, REACT: transition states and paths). One environment and one
# runner; these options are shared by both cards.
# ---------------------------------------------------------------------------
FAMEX_BACKENDS = (
    ("UMA (fairchem, needs HF token)", "uma"), ("AIMNet2", "aimnet2"),
    ("Orb v3 (conservative OMol)", "orb"), ("PET-MAD", "pet"), ("GFN2-xTB (tblite, CPU)", "tblite"),
)


def famex_method_options(*, freq: bool = True, freq_visible_if=None):
    """Backend, device, charge/multiplicity, convergence and frequency options of FAMEX."""
    built = [
        opt("backend", "Potential", "choice", choices=FAMEX_BACKENDS, default="uma", group="Method",
            tooltip="Energy model. UMA (FAIR Chemistry, task omol) is FAMEX's default; its weights "
                    "are gated on Hugging Face, so a token with access is needed (Settings). "
                    "AIMNet2 needs nothing else (organic elements, charged molecules). Orb v3 and "
                    "PET-MAD are other universal potentials. GFN2-xTB runs through tblite, on CPU "
                    "only. MACE and SO3LR are not installed."),
        opt("model_name", "Model / checkpoint", placeholder="backend default", group="Method",
            tooltip="Another checkpoint of the chosen potential, for example uma-m-1p1 for UMA or "
                    "orb-v3-direct-omol for Orb; for tblite, GFN1-xTB. Empty: FAMEX's default "
                    "(uma-s-1p2, aimnet2_wb97m_0, orb-v3-conservative-omol, pet-mad-s, GFN2-xTB)."),
        opt("task_name", "UMA task", "choice", group="Method", visible_if=("backend", "uma"),
            choices=(("omol (molecules, default)", ""), "omat", "oc20", "odac", "omc"),
            tooltip="UMA task head. omol is the one for molecules in solution or gas phase."),
        opt("device", "Device", "choice", group="Method",
            choices=(("Automatic", ""), ("CPU", "cpu"), ("GPU (CUDA)", "cuda")),
            tooltip="Where the potential runs. Automatic uses a CUDA GPU when there is one. "
                    "tblite is CPU only."),
        opt("charge", "Charge", "number", placeholder="auto", group="Molecule",
            row_label="Charge / multiplicity",
            tooltip="Total charge. Empty: the charge stored in the structure (LUCI keeps it from "
                    "Gaussian/ORCA files, XYZ comment lines and its own SDF files), the charge "
                    "column of the CSV, or the SMILES; otherwise 0."),
        opt("mult", "Multiplicity", "number", placeholder="auto", group="Molecule", same_row=True,
            tooltip="Spin multiplicity 2S+1 (1 = closed shell). Empty: from the structure or the "
                    "mult column, otherwise 1."),
        opt("fmax", "Force threshold (eV/Angstrom)", "number", placeholder="0.05",
            group="Convergence", tooltip="The optimization stops when the largest force is below this."),
        opt("steps", "Maximum steps", "number", placeholder="auto", group="Convergence",
            tooltip="Maximum optimizer steps. Empty: FAMEX's default for the method."),
        opt("local_optimizer", "Optimizer", "choice", group="Convergence",
            choices=(("Automatic", ""), ("L-BFGS", "lbfgs"), ("BFGS", "bfgs"), ("FIRE", "fire"),
                     ("Sella", "sella"), ("Sella (analytical Hessian)", "sella-analytical"),
                     ("RFO", "rfo"), ("Trust region (Krylov)", "trust-krylov")),
            tooltip="Local optimizer. Automatic picks one for the target (L-BFGS for minima, "
                    "Sella for transition states)."),
        opt("constraints", "Constraints", placeholder="fix 0,1; harmonic_bond 2,3 k=5.0",
            group="Convergence",
            tooltip="FAMEX constraint string, atoms 0-based: 'fix 0,1' freezes atoms, "
                    "'harmonic_bond 2,3 k=5.0' restrains a bond, 'fixinternals_bond 4,5 "
                    "value=1.25' fixes a distance. Separate several with ';'."),
    ]
    if freq:
        built += [
            switch("freq", "Frequencies", "Vibrational frequencies and thermochemistry (ZPE, "
                   "free-energy correction) after the optimization; famex_results.csv gets the "
                   "imaginary frequencies and G.", group="Frequencies", visible_if=freq_visible_if),
            opt("temperature", "Temperature (K)", "number", placeholder="298.15", group="Frequencies",
                visible_if=("freq", "True"),
                tooltip="Temperature of the thermochemistry."),
            switch("cleanup_frequencies", "Remove spurious imaginary modes",
                   "After the optimization, follow the Hessian until there are 0 (minimum) or 1 "
                   "(transition state) relevant imaginary frequencies.", group="Frequencies",
                   visible_if=freq_visible_if),
            switch("write_modes", "Write mode animations",
                   "Write every vibrational mode as a multi-frame XYZ animation (implies "
                   "frequencies).", group="Frequencies", visible_if=freq_visible_if),
        ]
    built += [
        switch("history", "Save the optimization history",
               "Also write the optimizer steps (and the search path or IRC branches) as "
               "multi-frame XYZ files.", group="Output"),
        switch("no_symmetry", "No symmetry",
               "Turn off point-group detection and the symmetrization of forces and Hessians.",
               group="Advanced settings"),
        opt("optimizer_kw", "Optimizer settings", placeholder="maxstep=0.1", group="Advanced settings",
            tooltip="Extra optimizer keywords as key=value, separated by commas."),
        switch("force_finite_diff_hessian", "Finite-difference Hessian",
               "Use finite differences instead of the analytical Hessian of the potential.",
               group="Advanced settings"),
        switch("verbose", "Detailed log", "Print FAMEX's progress in the console.",
               group="Advanced settings"),
    ]
    return tuple(built)
