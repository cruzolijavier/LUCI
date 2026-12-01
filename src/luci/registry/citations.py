"""References LUCI writes in LUCI_data.dat, so every result says what to cite.

Each program has its own reference (``ProgramSpec.citation``). ``uses`` adds the
programs and methods it ran on the way, depending on the options of the run
(CREST or RDKit in CSEARCH, the potential chosen in FAMEX...). The texts follow
each project's own "how to cite" section.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Uses:
    """A reference added when ``option`` has one of ``values`` ("" = the option not given).

    ``option`` is an option key, "@variant" for the variant, or "" for always.
    """

    citation: str
    option: str = ""
    values: tuple[str, ...] = ()


# --- programs ------------------------------------------------------------------------
AQME = ("Alegre-Requena, J. V.; Sowndarya S. V., S.; Pérez-Soto, R.; Alturaifi, T. M.; Paton, R. S. "
        "AQME: Automated Quantum Mechanical Environments for Researchers and Educators. "
        "WIREs Comput. Mol. Sci. 2023, 13, e1663. DOI 10.1002/wcms.1663")
ROBERT = ("Dalmau, D.; Alegre-Requena, J. V. ROBERT: Bridging the Gap between Machine Learning and "
          "Chemistry. WIREs Comput. Mol. Sci. 2024, 14, e1733. DOI 10.1002/wcms.1733")
ROBERT_LOW_DATA = ("Dalmau, D.; Sigman, M. S.; Alegre-Requena, J. V. Machine learning workflows beyond "
                   "linear models in low-data regimes. Chem. Sci. 2025, 16, 8555-8560")
GOODVIBES = ("Luchini, G.; Alegre-Requena, J. V.; Funes-Ardoiz, I.; Paton, R. S. GoodVibes: Automated "
             "Thermochemistry for Heterogeneous Computational Chemistry Data. F1000Research 2020, 9, "
             "291. DOI 10.12688/f1000research.22758.1")
DBSTEP = ("Luchini, G.; Patterson, T.; Paton, R. S. DBSTEP: DFT Based Steric Parameters. 2022. "
          "DOI 10.5281/zenodo.4702097")
MORFEUS = ("Jorner, K. et al. morfeus: molecular features for machine learning. "
           "https://github.com/digital-chemistry-laboratory/morfeus")
RACERTS = ("Schmid, S. P.; Seng, H.; Kläy, T.; Jorner, K. Rapid Generation of Transition-State "
           "Conformer Ensembles via Constrained Distance Geometry. J. Chem. Inf. Model. 2026, 66, "
           "2777-2790. DOI 10.1021/acs.jcim.5c02794")
MOLSIMPLIFY = ("Ioannidis, E. I.; Gani, T. Z. H.; Kulik, H. J. molSimplify: A Toolkit for Automating "
               "Discovery in Inorganic Chemistry. J. Comput. Chem. 2016, 37, 2106-2117. "
               "DOI 10.1002/jcc.24437")
FAMEX = ("FAMEX: Fast Mechanistic Explorer, Laplaza lab (rlaplaza-lab/famex), "
         "https://github.com/rlaplaza-lab/famex")
TS_TOOLS = ("Stuyver, T. TS-tools: Rapid and Automated Localization of Transition States based on a "
            "Textual Reaction SMILES Input. J. Comput. Chem. 2024, 45, 2308-2317. DOI 10.1002/jcc.27374")
THERMOMLIP = ("Deng, B.; Stuyver, T. Machine learning interatomic potential enhanced thermochemistry "
              "predictions across organic small compound space. ChemRxiv 2024")
THERMOGNN = ("Deng, B. et al. universal_thermoGNN (paper in preparation), "
             "https://github.com/chimie-paristech-CTM/universal_thermoGNN")
AUTOQCHEM = ("Zuranski, A. M. et al. Auto-QChem: an automated workflow for the generation and storage of "
             "DFT calculations for organic molecules. React. Chem. Eng. 2022. DOI 10.1039/D2RE00030J")
EDBOPLUS = ("Garrido Torres, J. A. et al. A Multi-Objective Active Learning Platform and Web App for "
            "Reaction Optimization. J. Am. Chem. Soc. 2022, 144, 19999-20007. DOI 10.1021/jacs.2c08592")
SCOPEBO = ("Roediger, S.; Sigman, M. S.; Doyle, A. G. J. Am. Chem. Soc. 2026, 148, 39911. "
           "DOI 10.1021/jacs.6c10981")

# --- what they use ---------------------------------------------------------------------
RDKIT = "RDKit: Open-source cheminformatics. https://www.rdkit.org"
CREST = ("Pracht, P.; Bohle, F.; Grimme, S. Automated exploration of the low-energy chemical space "
         "with fast quantum chemical methods. Phys. Chem. Chem. Phys. 2020, 22, 7169-7192. "
         "DOI 10.1039/C9CP06869D")
GFN2 = ("Bannwarth, C.; Ehlert, S.; Grimme, S. GFN2-xTB - An Accurate and Broadly Parametrized "
        "Self-Consistent Tight-Binding Quantum Chemical Method with Multipole Electrostatics and "
        "Density-Dependent Dispersion Contributions. J. Chem. Theory Comput. 2019, 15, 1652-1671. "
        "DOI 10.1021/acs.jctc.8b01176")
XTB = ("Bannwarth, C. et al. Extended tight-binding quantum chemistry methods. WIREs Comput. Mol. "
       "Sci. 2021, 11, e1493. DOI 10.1002/wcms.1493")
GXTB = ("Froitzheim, T.; Müller, M.; Hansen, A.; Grimme, S. g-xTB: A General-Purpose Extended "
        "Tight-Binding Electronic Structure Method For the Elements H to Lr (Z=1-103). ChemRxiv 2025")
UMA = ("Wood, B. M. et al. UMA: A Family of Universal Models for Atoms. NeurIPS 2025. "
       "arXiv:2506.23971")
AIMNET2 = ("Anstine, D. M.; Zubatyuk, R.; Isayev, O. AIMNet2: a neural network potential to meet your "
           "neutral, charged, organic, and elemental-organic needs. Chem. Sci. 2025. "
           "DOI 10.1039/D4SC08572H")
ORB = "Rhodes, B. et al. Orb-v3: atomistic simulation at scale. arXiv:2504.06231 (2025)"
PET_MAD = ("Mazitov, A. et al. PET-MAD, a lightweight universal interatomic potential for advanced "
           "materials modeling. Nat. Commun. 2025. arXiv:2503.14118")
MACE = ("Batatia, I.; Kovács, D. P.; Simm, G. N. C.; Ortner, C.; Csányi, G. MACE: Higher Order "
        "Equivariant Message Passing Neural Networks for Fast and Accurate Force Fields. NeurIPS 2022")
AUTODE = ("Young, T. A.; Silcock, J. J.; Sterling, A. J.; Duarte, F. autodE: Automated Calculation of "
          "Reaction Energy Profiles - Application to Organic and Organometallic Reactions. "
          "Angew. Chem. Int. Ed. 2021, 60, 4266-4274. DOI 10.1002/anie.202011941")
CHEMPROP = ("Heid, E. et al. Chemprop: A Machine Learning Package for Chemical Property Prediction. "
            "J. Chem. Inf. Model. 2024, 64, 9-17. DOI 10.1021/acs.jcim.3c01250")
SKLEARN = ("Pedregosa, F. et al. Scikit-learn: Machine Learning in Python. J. Mach. Learn. Res. 2011, "
           "12, 2825-2830")
SHAP = ("Lundberg, S. M. et al. From local explanations to global understanding with explainable AI "
        "for trees. Nat. Mach. Intell. 2020, 2, 56-67")
OPEN_BABEL = ("O'Boyle, N. M.; Banck, M.; James, C. A.; Morley, C.; Vandermeersch, T.; Hutchison, G. R. "
              "Open Babel: An open chemical toolbox. J. Cheminform. 2011, 3, 33. "
              "DOI 10.1186/1758-2946-3-33")

# FAMEX's potentials, by backend ("" = not given: FAMEX's default, UMA).
FAMEX_POTENTIALS = (
    Uses(UMA, "backend", ("", "uma")),
    Uses(AIMNET2, "backend", ("aimnet2",)),
    Uses(ORB, "backend", ("orb",)),
    Uses(PET_MAD, "backend", ("pet",)),
    Uses(GFN2, "backend", ("tblite",)),
)

__all__ = [name for name in dir() if name.isupper()] + ["Uses"]
