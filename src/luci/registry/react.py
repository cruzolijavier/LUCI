"""LUCI-REACT: transition states, reaction paths and energy profiles."""

from __future__ import annotations

from . import citations as C
from .common import REACTION_FILTER, famex_method_options, opt, structures_input, switch
from .model import INPUT_GROUP, InputMode, Launch, ProgramSpec, Tags, Variant
from .struct import FAMEX_DOCS

_TS_ARGS = (("--xtb-external-path", "{source}/xtb_external_script/xtb_external.py"),)
_TS_COMMAND = ("python", "{source}/run_scripts/run_ts_searcher.py")
_XTB_VARIANTS = "xtb,gxtb"

TS_TOOLS = ProgramSpec(
    key="ts_tools", name="TS-tools", layer="react",
    description="Automated transition-state search from atom-mapped reaction SMILES: TS guess, "
                "optimization and IRC to the connected minima.",
    tags=Tags(inputs=("reaction",), cost=("hpc", "license")),
    variants=(
        Variant("xtb", "GFN2-xTB", env="tstools",
                description="Reference version: GFN2-xTB through Gaussian 16.",
                launch=Launch("cli", _TS_COMMAND, default_args=_TS_ARGS),
                env_vars=(("XTB_PATH", "{env_bin}/xtb"), ("PATH", "{gaussian_dir}")),
                requires=("Gaussian 16 (g16 on PATH or set in Settings)",)),
        Variant("gxtb", "g-xTB", env="tstools_gxtb",
                description="More accurate g-xTB method; needs a g-xTB build.",
                launch=Launch("cli", _TS_COMMAND, default_args=_TS_ARGS),
                env_vars=(("XTB_PATH", "{gxtb_path}"), ("PATH", "{gaussian_dir}")),
                requires=("Gaussian 16", "g-xTB executable (set in Settings)")),
        Variant("mlip", "MLIP (UMA, GPU)", env="tstools_mlip",
                description="Beta: UMA machine-learned potential through ORCA, on GPU.",
                launch=Launch("cli", ("python", "{source}/run_scripts/run_ts_searcher.py")),
                env_vars=(("PATH", "{orca_dir}"), ("HF_TOKEN", "{hf_token}")),
                requires=("ORCA with the UMA wrapper", "Hugging Face access to the UMA weights",
                          "A CUDA GPU")),
    ),
    docs_url="https://github.com/chimie-paristech-CTM/TS-tools",
    citation=C.TS_TOOLS,
    uses=(
        C.Uses(C.AUTODE),
        C.Uses(C.GFN2, "@variant", ("xtb",)),
        C.Uses(C.GXTB, "@variant", ("gxtb",)),
        C.Uses(C.UMA, "@variant", ("mlip",)),
    ),
    input_modes=(InputMode("input_file", "Reactions (.txt or CSV)", "--input-file", REACTION_FILTER,
                           table="reactions",
                           help="TS-tools' own text file, one reaction per line: an id, a space and "
                                "the atom-mapped reaction SMILES, e.g. "
                                "R1 [H:2][C:1]([H:3])([H:4])[Cl:5].[Br-:6]>>[H:2][C:1]([H:3])([H:4])[Br:6].[Cl-:5]. "
                                "Or a CSV with the columns code_name and reaction (LUCI writes the "
                                "text file)."),),
    options=(
        opt("solvent", "Solvent", placeholder="water", group="Solvation",
            visible_if=("@variant", _XTB_VARIANTS),
            tooltip="Implicit solvent, by its xTB name. g-xTB only supports GBE solvation."),
        opt("reactive_complex_factors_intra", "Complex factors (intra)", placeholder="0 1.2 1.3 1.8",
            group="Search", multi_value=True, native_flag="reactive-complex-factors-intra",
            visible_if=("@variant", _XTB_VARIANTS),
            tooltip="Scaling factors used to build reactive complexes for intramolecular reactions."),
        opt("reactive_complex_factors_inter", "Complex factors (inter)", placeholder="2.5 1.8 1.5 1.3",
            group="Search", multi_value=True, native_flag="reactive-complex-factors-inter",
            visible_if=("@variant", _XTB_VARIANTS),
            tooltip="Scaling factors used to build reactive complexes for intermolecular reactions."),
        opt("freq_cut_off", "Imaginary frequency cut-off", "number", placeholder="50", group="Search",
            native_flag="freq-cut-off", visible_if=("@variant", _XTB_VARIANTS),
            tooltip="Imaginary-frequency threshold (cm-1) used to filter plausible TS starting points."),
        switch("intermediate_check", "Intermediate check", "Check for intermediates along the path.",
               group="Search", native_flag="intermediate-check", visible_if=("@variant", _XTB_VARIANTS)),
        opt("proc", "Processes", "number", placeholder="2", group="Resources",
            visible_if=("@variant", _XTB_VARIANTS),
            tooltip="Number of processes used for the Gaussian calculations."),
        opt("target_dir", "Work folder name", placeholder="work_dir", group="Resources",
            native_flag="target-dir", visible_if=("@variant", _XTB_VARIANTS),
            tooltip="Folder created inside the output directory. Warning: TS-tools deletes it "
                    "first if it already exists."),
    ),
    legacy_keys=("tstools", "ts-tools"),
)

_TS = "ts_local,ts_interpolate,ts_cineb,ts_growing_string,ts_dhs"
_BAND = "ts_interpolate,ts_cineb,path_neb,path_cineb,path_interpolate"
STRUCTURE_FILES = ("3D structures (*.sdf *.xyz *.mol *.mol2 *.pdb *.gjf *.com *.log *.out);;"
                   "All files (*)")
FAMEX_TS = ProgramSpec(
    key="famex_ts", name="FAMEX TS", layer="react",
    description="Transition states and reaction paths with machine-learned potentials: TS "
                "optimization from a guess, double-ended searches from reactant and product "
                "(interpolation, CI-NEB, growing string, DHS), NEB paths and IRC.",
    tags=Tags(inputs=("structures",), cost=("cpu", "gpu")),
    variants=(Variant("default", "FAMEX", env="famex",
                      launch=Launch("runner", runner="famex_runner",
                                    # SDF copies of the transition states only (paths are trajectories).
                                    structure_outputs=tuple(f"*_famex_ts_{s}.xyz" for s in (
                                        "local", "interpolate", "cineb", "growing_string", "dhs")),
                                    per_input_output="{name}_famex_*.xyz"),
                      env_vars=(("HF_TOKEN", "{hf_token}"),)),),
    docs_url=FAMEX_DOCS,
    citation=C.FAMEX,
    uses=C.FAMEX_POTENTIALS,
    input_help="TS optimization and IRC: a folder of 3D structures (TS guesses), one run per "
               "structure. Searches between two minima (interpolation, CI-NEB, growing string, "
               "DHS, NEB): a reactant and a product file with the same atoms in the same order.",
    input_modes=(
        structures_input("--structures", help="A folder of TS guesses (or of transition states, "
                                              "for IRC). Each structure is one run."),
        InputMode("pair", "Reactant and product", "", "", dialog="none",
                  help="Two 3D structure files with the same atoms in the same order (any format "
                       "LUCI reads; Gaussian/ORCA outputs give their last geometry)."),
    ),
    options=(
        opt("reactant", "Reactant", "path", group=INPUT_GROUP, visible_if=("@input", "pair"),
            file_filter=STRUCTURE_FILES, structure=True, required=True,
            tooltip="Reactant (or reactant complex) structure."),
        opt("product", "Product", "path", group=INPUT_GROUP, visible_if=("@input", "pair"),
            file_filter=STRUCTURE_FILES, structure=True, required=True,
            tooltip="Product structure: same atoms, same order as the reactant."),
        opt("name", "Name", placeholder="reactant file name", group=INPUT_GROUP,
            visible_if=("@input", "pair"),
            tooltip="Names the output files, e.g. sn2 -> sn2_famex_ts_cineb.xyz. Empty: the "
                    "reactant's file name."),
        opt("method", "Method", "choice", group="Task", default="ts_local",
            choices=(("TS optimization from a guess", "ts_local"),
                     ("TS by interpolation + optimization", "ts_interpolate"),
                     ("TS by CI-NEB", "ts_cineb"),
                     ("TS by growing string", "ts_growing_string"),
                     ("TS by Dewar-Healy-Stewart (DHS)", "ts_dhs"),
                     ("Path: NEB", "path_neb"),
                     ("Path: CI-NEB", "path_cineb"),
                     ("Path: interpolation only", "path_interpolate"),
                     ("Path: IRC from a TS", "path_irc")),
            tooltip="TS optimization and IRC start from a folder of structures; every other "
                    "method needs 'Reactant and product' as the input. The TS methods give one "
                    "transition state; the path methods give the whole path as a multi-frame XYZ."),
        opt("npoints", "Images", "number", placeholder="auto", group="Task", visible_if=("method", _BAND),
            tooltip="Number of images along the path (11 by default; 15 for the growing string)."),
        opt("interp", "Interpolation", "choice", group="Task", visible_if=("method", _BAND),
            choices=(("Method default", ""), ("IDPP", "idpp"), ("Geodesic", "geodesic"),
                     ("Linear", "linear")),
            tooltip="How the starting path is built between reactant and product."),
        opt("spring_constant", "Spring constant", "number", placeholder="5.0", group="Task",
            visible_if=("method", "ts_cineb,path_neb,path_cineb"),
            tooltip="Spring constant between NEB images (eV/Angstrom^2)."),
        opt("max_images", "Images (growing string)", "number", placeholder="15", group="Task",
            visible_if=("method", "ts_growing_string"),
            tooltip="Number of images of the growing string."),
        opt("step_size", "Step size", "number", placeholder="0.1", group="Task",
            visible_if=("method", "ts_growing_string,ts_dhs,path_irc"),
            tooltip="Growing string: growth step (default 0.1). DHS: large step (0.2). IRC: step "
                    "in amu^1/2 Angstrom (0.1)."),
        opt("distance_threshold", "Distance threshold", "number", placeholder="auto", group="Task",
            visible_if=("method", "ts_growing_string,ts_dhs"),
            tooltip="Growing string: when the two ends join (0.1). DHS: distance tolerance (0.5)."),
        opt("direction", "IRC direction", "choice", group="Task", visible_if=("method", "path_irc"),
            choices=(("Both", ""), ("Forward", "forward"), ("Backward", "backward")),
            tooltip="Which way to follow the reaction coordinate from the transition state."),
        switch("require_ts", "Require a true TS", "Count the run as failed when the result is not a "
               "first-order saddle point.", group="Task", visible_if=("method", _TS)),
        *famex_method_options(freq_visible_if=("method", _TS)),  # FAMEX paths have no frequencies
        opt("ts_kw", "TS optimizer settings", placeholder="order=1", group="Advanced settings",
            visible_if=("method", _TS),
            tooltip="Extra TS optimizer keywords as key=value, separated by commas."),
    ),
    notes="Each structure or reaction gives one file named after it and the method: "
          "ts1_famex_ts_local.xyz (with an SDF copy) for a transition state, "
          "sn2_famex_path_neb.xyz (every image as a frame) for a path. famex_results.csv lists the "
          "energies, the imaginary frequencies (with Frequencies on) and, for paths, the highest "
          "image and the barrier from the first one.",
    legacy_keys=("famex-ts", "famex_react"),
)

PROGRAMS = (TS_TOOLS, FAMEX_TS)

__all__ = ["PROGRAMS", "TS_TOOLS", "FAMEX_TS", "INPUT_GROUP"]
