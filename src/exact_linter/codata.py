"""CODATA recommended values, current and superseded.

Measured constants get new recommended values every few years, and code that
carries an older one is not wrong: it is pinned to the revision it was written
against, sometimes on purpose. Listing every revision lets the linter say
"this is CODATA 2006" instead of accusing a correct value of being truncated.

Sources: the 1986 values are Table 1 of Cohen & Taylor (NIST, codata86.pdf);
1998 and 2002 are NIST's allascii archive; 2006 through 2022 are the tables
SciPy ships, which are NIST's. Constants that the 2019 SI redefinition made
exact are computed from their defining values, to 20 digits.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CodataConstant:
    name: str
    suggestion: str
    unit: str
    # (revision or range of revisions, value), oldest first; the last is current
    revisions: tuple[tuple[str, str], ...]


CODATA: tuple[CodataConstant, ...] = (
    CodataConstant(
        "vacuum permittivity",
        "scipy.constants.epsilon_0",
        "F/m",
        (
            ("1986-2014", "8.8541878176203898505e-12"),
            ("2018", "8.8541878128e-12"),
            ("2022", "8.8541878188e-12"),
        ),
    ),
    CodataConstant(
        "vacuum permeability",
        "scipy.constants.mu_0",
        "H/m",
        (
            ("1986-2014", "1.2566370614359172954e-6"),
            ("2018", "1.25663706212e-6"),
            ("2022", "1.25663706127e-6"),
        ),
    ),
    CodataConstant(
        "gravitational constant G",
        "scipy.constants.G",
        "m^3/(kg s^2)",
        (
            ("1986", "6.67259e-11"),
            ("1998", "6.673e-11"),
            ("2002", "6.6742e-11"),
            ("2006", "6.67428e-11"),
            ("2010", "6.67384e-11"),
            ("2014", "6.67408e-11"),
            ("2018-2022", "6.6743e-11"),
        ),
    ),
    CodataConstant(
        "Planck h",
        "scipy.constants.h",
        "J s",
        (
            ("1986", "6.6260755e-34"),
            ("1998", "6.62606876e-34"),
            ("2002", "6.6260693e-34"),
            ("2006", "6.62606896e-34"),
            ("2010", "6.62606957e-34"),
            ("2014", "6.62607004e-34"),
            ("2018-2022", "6.62607015e-34"),
        ),
    ),
    CodataConstant(
        "reduced Planck hbar",
        "scipy.constants.hbar",
        "J s",
        (
            ("1986", "1.05457266e-34"),
            ("1998", "1.054571596e-34"),
            ("2002", "1.05457168e-34"),
            ("2006", "1.054571628e-34"),
            ("2010", "1.054571726e-34"),
            ("2014", "1.0545718e-34"),
            ("2018-2022", "1.0545718176461563913e-34"),
        ),
    ),
    CodataConstant(
        "elementary charge e",
        "scipy.constants.e",
        "C; also the electronvolt in joules",
        (
            ("1986", "1.60217733e-19"),
            ("1998", "1.602176462e-19"),
            ("2002", "1.60217653e-19"),
            ("2006", "1.602176487e-19"),
            ("2010", "1.602176565e-19"),
            ("2014", "1.6021766208e-19"),
            ("2018-2022", "1.602176634e-19"),
        ),
    ),
    CodataConstant(
        "Boltzmann k",
        "scipy.constants.k",
        "J/K",
        (
            ("1986", "1.380658e-23"),
            ("1998", "1.3806503e-23"),
            ("2002-2006", "1.3806504e-23"),
            ("2010", "1.3806488e-23"),
            ("2014", "1.38064852e-23"),
            ("2018-2022", "1.380649e-23"),
        ),
    ),
    CodataConstant(
        "Boltzmann k in eV/K",
        'scipy.constants.physical_constants["Boltzmann constant in eV/K"][0]',
        "eV/K",
        (
            ("1998", "8.617342e-5"),
            ("2002-2006", "8.617343e-5"),
            ("2010", "8.6173324e-5"),
            ("2014", "8.6173303e-5"),
            ("2018-2022", "8.6173332621451774337e-5"),
        ),
    ),
    CodataConstant(
        "Avogadro N_A",
        "scipy.constants.N_A",
        "1/mol",
        (
            ("1986", "6.0221367e23"),
            ("1998", "6.02214199e23"),
            ("2002", "6.0221415e23"),
            ("2006", "6.02214179e23"),
            ("2010", "6.02214129e23"),
            ("2014", "6.022140857e23"),
            ("2018-2022", "6.02214076e23"),
        ),
    ),
    CodataConstant(
        "gas constant R",
        "scipy.constants.R",
        "J/(mol K)",
        (
            ("1986", "8.314510"),
            ("1998-2006", "8.314472"),
            ("2010", "8.3144621"),
            ("2014", "8.3144598"),
            ("2018-2022", "8.31446261815324"),
        ),
    ),
    CodataConstant(
        "Faraday constant",
        'scipy.constants.physical_constants["Faraday constant"][0]',
        "C/mol",
        (
            ("1986", "96485.309"),
            ("1998", "96485.3415"),
            ("2002", "96485.3383"),
            ("2006", "96485.3399"),
            ("2010", "96485.3365"),
            ("2014", "96485.33289"),
            ("2018-2022", "96485.3321233100184"),
        ),
    ),
    CodataConstant(
        "Stefan-Boltzmann sigma",
        "scipy.constants.sigma",
        "W/(m^2 K^4)",
        (
            ("1986", "5.67051e-8"),
            ("1998-2006", "5.670400e-8"),
            ("2010", "5.670373e-8"),
            ("2014", "5.670367e-8"),
            ("2018-2022", "5.670374419184429454e-8"),
        ),
    ),
    CodataConstant(
        "Wien displacement constant",
        "scipy.constants.Wien",
        "m K",
        (
            ("1998-2002", "2.8977686e-3"),
            ("2006", "0.0028977685"),
            ("2010", "2.8977721e-3"),
            ("2014", "2.8977729e-3"),
            ("2018-2022", "2.8977719551851726615e-3"),
        ),
    ),
    CodataConstant(
        "fine-structure constant",
        "scipy.constants.fine_structure",
        "dimensionless",
        (
            ("1986", "7.29735308e-3"),
            ("1998", "7.297352533e-3"),
            ("2002", "7.297352568e-3"),
            ("2006", "7.2973525376e-3"),
            ("2010", "7.2973525698e-3"),
            ("2014", "7.2973525664e-3"),
            ("2018", "7.2973525693e-3"),
            ("2022", "7.2973525643e-3"),
        ),
    ),
    CodataConstant(
        "inverse fine-structure constant",
        "1 / scipy.constants.fine_structure",
        "the famous 137",
        (
            ("1986", "137.0359895"),
            ("1998", "137.03599976"),
            ("2002", "137.03599911"),
            ("2006", "137.035999679"),
            ("2010", "137.035999074"),
            ("2014", "137.035999139"),
            ("2018", "137.035999084"),
            ("2022", "137.035999177"),
        ),
    ),
    CodataConstant(
        "Rydberg constant",
        "scipy.constants.Rydberg",
        "1/m",
        (
            ("1986", "10973731.534"),
            ("1998", "10973731.568549"),
            ("2002", "10973731.568525"),
            ("2006", "10973731.568527"),
            ("2010", "10973731.568539"),
            ("2014", "10973731.568508"),
            ("2018", "10973731.56816"),
            ("2022", "10973731.568157"),
        ),
    ),
    CodataConstant(
        "Bohr radius",
        'scipy.constants.physical_constants["Bohr radius"][0]',
        "m",
        (
            ("1998", "5.291772083e-11"),
            ("2002", "5.291772108e-11"),
            ("2006", "5.2917720859e-11"),
            ("2010", "5.2917721092e-11"),
            ("2014", "5.2917721067e-11"),
            ("2018", "5.29177210903e-11"),
            ("2022", "5.29177210544e-11"),
        ),
    ),
    CodataConstant(
        "electron mass",
        "scipy.constants.m_e",
        "kg",
        (
            ("1986", "9.1093897e-31"),
            ("1998", "9.10938188e-31"),
            ("2002", "9.1093826e-31"),
            ("2006", "9.10938215e-31"),
            ("2010", "9.10938291e-31"),
            ("2014", "9.10938356e-31"),
            ("2018", "9.1093837015e-31"),
            ("2022", "9.1093837139e-31"),
        ),
    ),
    CodataConstant(
        "proton mass",
        "scipy.constants.m_p",
        "kg",
        (
            ("1986", "1.6726231e-27"),
            ("1998", "1.67262158e-27"),
            ("2002", "1.67262171e-27"),
            ("2006", "1.672621637e-27"),
            ("2010", "1.672621777e-27"),
            ("2014", "1.672621898e-27"),
            ("2018", "1.67262192369e-27"),
            ("2022", "1.67262192595e-27"),
        ),
    ),
    CodataConstant(
        "neutron mass",
        "scipy.constants.m_n",
        "kg",
        (
            ("1998", "1.67492716e-27"),
            ("2002", "1.67492728e-27"),
            ("2006", "1.674927211e-27"),
            ("2010", "1.674927351e-27"),
            ("2014", "1.674927471e-27"),
            ("2018", "1.67492749804e-27"),
            ("2022", "1.67492750056e-27"),
        ),
    ),
    CodataConstant(
        "atomic mass constant",
        "scipy.constants.m_u",
        "kg",
        (
            ("1986", "1.6605402e-27"),
            ("1998", "1.66053873e-27"),
            ("2002", "1.66053886e-27"),
            ("2006", "1.660538782e-27"),
            ("2010", "1.660538921e-27"),
            ("2014", "1.66053904e-27"),
            ("2018", "1.6605390666e-27"),
            ("2022", "1.66053906892e-27"),
        ),
    ),
    CodataConstant(
        "Hartree energy in eV",
        'scipy.constants.physical_constants["Hartree energy in eV"][0]',
        "eV",
        (
            ("1998", "27.2113834"),
            ("2002", "27.2113845"),
            ("2006", "27.21138386"),
            ("2010", "27.21138505"),
            ("2014", "27.21138602"),
            ("2018", "27.211386245988"),
            ("2022", "27.211386245981"),
        ),
    ),
    CodataConstant(
        "Rydberg energy in eV",
        'scipy.constants.physical_constants["Rydberg constant times hc in eV"][0]',
        "eV",
        (
            ("1998", "13.60569172"),
            ("2002", "13.6056923"),
            ("2006", "13.60569193"),
            ("2010", "13.60569253"),
            ("2014", "13.605693009"),
            ("2018", "13.605693122994"),
            ("2022", "13.60569312299"),
        ),
    ),
    CodataConstant(
        "Coulomb constant",
        "1 / (4 * math.pi * scipy.constants.epsilon_0)",
        "N m^2/C^2",
        (
            ("1986-2014", "8.9875517873681764e9"),
            ("2018", "8.9875517923e9"),
            ("2022", "8.987551786171e9"),
        ),
    ),
)
