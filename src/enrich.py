"""Per-record enrichment: proof stats and math-domain classification."""

from __future__ import annotations

import json
import re
from pathlib import Path

# mathlib4 top-level directory -> canonical domain tag (fallback: lowercased dir).
MATHLIB4_FIELD = {
    "Algebra": "algebra",
    "RingTheory": "algebra",
    "FieldTheory": "algebra",
    "GroupTheory": "algebra",
    "RepresentationTheory": "algebra",
    "LieTheory": "algebra",
    "LinearAlgebra": "linear_algebra",
    "AlgebraicGeometry": "algebraic_geometry",
    "AlgebraicTopology": "algebraic_topology",
    "Analysis": "analysis",
    "MeasureTheory": "measure_theory",
    "Topology": "topology",
    "CategoryTheory": "category_theory",
    "Combinatorics": "combinatorics",
    "Geometry": "geometry",
    "NumberTheory": "number_theory",
    "Logic": "logic",
    "ModelTheory": "logic",
    "Computability": "logic",
    "SetTheory": "set_theory",
    "Order": "order_theory",
    "Probability": "probability",
    "Dynamics": "dynamics",
    "Control": "control_theory",
    "Condensed": "condensed",
    "InformationTheory": "information_theory",
    "Data": "data",
    "Basic": "basic",
    "Lean": "meta",
    "Init": "meta",
    "Util": "meta",
    "Tactic": "meta",
    "Testing": "meta",
    "Deprecated": "meta",
}

# mathcomp top-level directory -> canonical domain tag.
MATHCOMP_FIELD = {
    "algebra": "algebra",
    "field": "algebra",
    "finite_group": "algebra",
    "solvable": "algebra",
    "group_representation": "algebra",
    "character": "algebra",
    "all": "algebra",
    "order": "order_theory",
    "ssreflect": "logic",
    "boot": "logic",
}

# Ordered rules (most specific first); markers are exact Metamath tokens.
TOKEN_RULES = [
    ("geometry", {"TarskiG", "Point", "Line", "Ray", "Angle", "Between", "Cong", "Col", "Perp", "Para", "between", "congruent", "colinear", "parallel"}),
    ("number_theory", {"prime", "||", "gcd", "lcm", "NN", "NN0", "ZZ", "phi", "zn", "divides"}),
    ("analysis", {"RR", "CC", "sin", "cos", "tan", "exp", "_pi", "sqrt", "abs", "sup", "sum_", "limsup", "Re", "Im", "log", "cvg"}),
    ("set_theory", {"e.", "C_", "P~", "U.", "ran", "dom", "On", "ord", "card", "aleph", "cf", "R1"}),
    ("predicate_logic", {"A.", "E.", "F/_"}),
    ("propositional_logic", {"->", "-.", "/\\", "\\/", "<->"}),
]

PROOFNET_PREFIX = [
    ("Rudin", "analysis"),
    ("Abbott", "analysis"),
    ("Ross", "analysis"),
    ("Axler", "linear_algebra"),
    ("Friedberg", "linear_algebra"),
    ("Dummit", "algebra"),
    ("Artin", "algebra"),
    ("Fraleigh", "algebra"),
    ("Munkres", "topology"),
    ("Engelking", "topology"),
]


def _classify_tokens(*texts: str) -> str:
    toks: set[str] = set()
    for text in texts:
        if text:
            toks |= set(str(text).split())
    for field, markers in TOKEN_RULES:
        if toks & markers:
            return field
    return "other"


def _mathlib_field(file_path: str) -> str:
    parts = Path(file_path).parts
    try:
        idx = parts.index("Mathlib")
        top = parts[idx + 1] if len(parts) > idx + 1 else None
    except ValueError:
        top = None
    if not top or top.endswith(".lean"):
        return "mathlib"
    return MATHLIB4_FIELD.get(top, top.lower())


# mathlib (Lean 3) top-level directory under src/ -> canonical domain tag.
MATHLIB3_FIELD = {
    "algebra": "algebra",
    "field_theory": "algebra",
    "group_theory": "algebra",
    "ring_theory": "algebra",
    "representation_theory": "algebra",
    "lie_theory": "algebra",
    "linear_algebra": "linear_algebra",
    "algebraic_geometry": "algebraic_geometry",
    "algebraic_topology": "algebraic_topology",
    "analysis": "analysis",
    "measure_theory": "measure_theory",
    "topology": "topology",
    "category": "category_theory",
    "category_theory": "category_theory",
    "combinatorics": "combinatorics",
    "geometry": "geometry",
    "number_theory": "number_theory",
    "logic": "logic",
    "model_theory": "logic",
    "computability": "logic",
    "set_theory": "set_theory",
    "order": "order_theory",
    "probability": "probability",
    "dynamics": "dynamics",
    "control": "control_theory",
    "information_theory": "information_theory",
    "data": "data",
    "deprecated": "meta",
    "meta": "meta",
    "tactic": "meta",
    "testing": "meta",
}


def _mathlib3_field(file_path: str) -> str:
    parts = Path(file_path).parts
    try:
        idx = parts.index("src")
        top = parts[idx + 1] if len(parts) > idx + 1 else None
    except ValueError:
        top = None
    if not top or top.endswith(".lean"):
        return "other"
    return MATHLIB3_FIELD.get(top, top.lower())


def _mathcomp_field(file_path: str) -> str:
    parts = Path(file_path).parts
    try:
        idx = parts.index("mathcomp")
        top = parts[idx + 1] if len(parts) > idx + 1 else None
    except ValueError:
        top = None
    if not top or top.endswith(".v"):
        return "mathcomp"
    return MATHCOMP_FIELD.get(top, top.lower())


# coq-facts-props-proofs: symbolic_name -> domain (exact for top repos).
COQ_FACTS_FIELD = {
    "math-comp-math-comp": "algebra",
    "math-comp-odd-order": "algebra",
    "math-comp-multinomials": "algebra",
    "math-comp-finmap": "algebra",
    "math-comp-real-closed": "algebra",
    "math-comp-mczify": "algebra",
    "math-comp-algebra-tactics": "algebra",
    "math-comp-dioid": "algebra",
    "math-comp-abel": "algebra",
    "math-comp-bigenough": "algebra",
    "thery-mathcomp-extra": "algebra",
    "coq-community-math-classes": "algebra",
    "coq-contribs-algebra": "algebra",
    "damien-pous-relation-algebra": "algebra",
    "coq-community-buchberger": "algebra",
    "coq-community-atbr": "algebra",
    "coq-community-coqeal": "algebra",
    "coq-community-aac-tactics": "algebra",
    "coq-community-qarith-stern-brocot": "number_theory",
    "thery-coqprime": "number_theory",
    "coq-community-apery": "number_theory",
    "coq-community-pocklington": "number_theory",
    "coq-community-bertrand": "number_theory",
    "coq-community-bignums": "number_theory",
    "coq-community-coq-100-theorems": "number_theory",
    "coq-contribs-amm11262": "number_theory",
    "math-comp-analysis": "analysis",
    "coquelicot-coquelicot": "analysis",
    "coq-community-corn": "analysis",
    "coq-community-coqtail-math": "analysis",
    "roglo-puiseuxth": "analysis",
    "coq-contribs-coinductive-reals": "analysis",
    "math-comp-trajectories": "analysis",
    "geocoq-geocoq": "geometry",
    "coq-community-HighSchoolGeometry": "geometry",
    "coq-community-gaia": "geometry",
    "coq-community-topology": "topology",
    "math-comp-coq-combi": "combinatorics",
    "coq-community-fourcolor": "combinatorics",
    "coq-community-graph-theory": "combinatorics",
    "coq-community-hydra-battles": "combinatorics",
    "coq-theories": "logic",
    "coq-library-undecidability": "logic",
    "fblanqui-color": "logic",
    "coq-community-comp-dec-modal": "logic",
    "coq-community-almost-full": "logic",
    "coq-contribs-classical-realizability": "logic",
    "deducteam-coq-hol-light": "logic",
    "hott-coq-hott": "logic",
    "unimath-unimath": "logic",
    "coq-community-coq-art": "logic",
    "fbesson-itauto": "logic",
    "coq-community-stalmarck": "logic",
    "coq-contribs-cats-in-zfc": "category_theory",
    "jwiegley-category-theory": "category_theory",
    "coq-contribs-cantor": "set_theory",
    "coq-community-zorns-lemma": "set_theory",
    "coq-community-alea": "probability",
    "adampetcher-fcf": "probability",
    "affeldt-aist-infotheo": "information_theory",
    "coqinterval-interval": "floating_point",
    "flocq": "floating_point",
    "gappa-coq": "floating_point",
    "coq-community-coq-mmaps": "algorithms",
    "thery-hanoi": "algorithms",
    "thery-minirubik": "algorithms",
    "coq-contribs-concat": "algorithms",
    "coq-contribs-bdds": "algorithms",
    "coq-contribs-circuits": "algorithms",
    "coq-community-regexp-Brzozowski": "algorithms",
    "coq-community-reglang": "algorithms",
    "coq-community-automata": "algorithms",
    "coq-contribs-automata": "algorithms",
    "coq-community-bits": "algorithms",
    "coq-community-tarjan": "algorithms",
    "coq-community-huffman": "algorithms",
    "certigraph": "algorithms",
    "mit-plv-fiat": "verification",
    "iris-stdpp": "verification",
    "imdea-software-fcsl-pcm": "verification",
    "charguer-tlc": "verification",
    "mit-plv-bbv": "verification",
    "smtcoq-smtcoq": "verification",
    "verdi": "verification",
    "coq-community-verdi": "verification",
    "vafeiadis-hahn": "verification",
    "coq-contribs-distributed-reference-counting": "verification",
    "coq-contribs-ctltctl": "verification",
    "coq-contribs-abp": "verification",
    "coq-community-jmlcoq": "verification",
    "coq-community-chapar": "verification",
    "coq-contribs-hoare-tut": "verification",
    "deepspec-interactiontrees": "programming_languages",
    "plclub-metalib": "programming_languages",
    "mattam82-coq-equations": "programming_languages",
    "mtac2-mtac2": "programming_languages",
    "quickchick-quickchick": "programming_languages",
    "snu-sf-paco": "programming_languages",
    "ssprove": "programming_languages",
    "affeldt-aist-monae": "programming_languages",
    "coq-community-semantics": "programming_languages",
    "xavierleroy-cdf-mech-sem": "programming_languages",
    "imdea-software-htt": "programming_languages",
    "coq-contribs-coq-in-coq": "programming_languages",
    "coq-contribs-coalgebras": "programming_languages",
    "coq-contribs-coinductive-examples": "programming_languages",
}


def _coqfacts_field(symbolic_name: str) -> str:
    if symbolic_name in COQ_FACTS_FIELD:
        return COQ_FACTS_FIELD[symbolic_name]
    name = symbolic_name or ""
    if "math-comp" in name:
        return "algebra"
    if "coqprime" in name or "apery" in name or "bertrand" in name or "pocklington" in name:
        return "number_theory"
    if "analysis" in name or "coquelicot" in name or "interval" in name or "flocq" in name or "gappa" in name:
        return "analysis"
    if "geo" in name:
        return "geometry"
    if "topology" in name:
        return "topology"
    if "graph" in name or "combi" in name or "fourcolor" in name:
        return "combinatorics"
    if "category" in name or "cats" in name:
        return "category_theory"
    if "cantor" in name or "zfc" in name or "zorn" in name:
        return "set_theory"
    if "prob" in name or "alea" in name or "fcf" in name or "infotheo" in name:
        return "probability"
    if "verif" in name or "verdi" in name or "fiat" in name or "iris" in name or "smt" in name or "hahn" in name:
        return "verification"
    if "pl" in name or "metalib" in name or "semantics" in name or "mtac" in name or "quickchick" in name:
        return "programming_languages"
    return "other"


def _by_prefix(name: str, rules: list[tuple[str, str]]) -> str:
    for prefix, field in rules:
        if name.startswith(prefix):
            return field
    return "other"


def _classify_minif2f(name: str) -> str:
    if name.startswith(("imo_", "aime_", "amc")):
        return "olympiad"
    if "algebra" in name:
        return "algebra"
    if "numbertheory" in name or "number" in name:
        return "number_theory"
    if "geometry" in name:
        return "geometry"
    if "precalculus" in name:
        return "precalculus"
    if "induction" in name:
        return "algebra"
    return "other"


# Mizar article-name prefix -> domain tag (ordered, most specific first).
MIZAR_FIELD_RULES = [
    # category theory
    ("cat_", "category_theory"), ("altcat", "category_theory"), ("isocat", "category_theory"),
    ("oppcat", "category_theory"), ("grcat", "category_theory"), ("commacat", "category_theory"),
    ("functor", "category_theory"), ("semcat", "category_theory"), ("ens_", "category_theory"),
    ("opcat", "category_theory"), ("catalg", "category_theory"), ("nattra", "category_theory"),
    ("modcat", "category_theory"), ("yoneda", "category_theory"), ("arrow", "category_theory"),
    # order theory / lattices
    ("yellow", "order_theory"), ("waybel", "order_theory"), ("orders", "order_theory"),
    ("oposet", "order_theory"), ("knaster", "order_theory"), ("latsum", "order_theory"),
    ("lattice", "order_theory"), ("rewrite", "order_theory"), ("poset", "order_theory"),
    ("dickson", "order_theory"), ("quantal", "order_theory"), ("conlat", "order_theory"),
    ("latquasi", "order_theory"), ("latstone", "order_theory"), ("latsubgr", "order_theory"),
    ("lattad", "order_theory"), ("lattba", "order_theory"), ("latwal", "order_theory"),
    ("lfuzzy", "order_theory"), ("ordeq", "order_theory"), ("tdlat", "order_theory"),
    ("openlatt", "order_theory"), ("substlat", "order_theory"), ("filter", "order_theory"),
    # algebra: groups
    ("group", "algebra"), ("grsolv", "algebra"), ("grnilp", "algebra"), ("autgroup", "algebra"),
    ("cayley", "algebra"), ("dirort", "algebra"), ("gr_cy", "algebra"), ("gr_free", "algebra"),
    ("grfunc", "algebra"), ("tdgroup", "algebra"), ("weddwitt", "algebra"),
    # algebra: rings/fields/modules/vectors/universal
    ("ring", "algebra"), ("rlvect", "algebra"), ("vectsp", "algebra"), ("algstr", "algebra"),
    ("alg_", "algebra"), ("algnum", "algebra"), ("algseq", "algebra"), ("alggeo", "algebra"),
    ("autalg", "algebra"), ("clvect", "algebra"), ("mod_", "algebra"), ("field", "algebra"),
    ("polynom", "algebra"), ("polyeq", "algebra"), ("binop", "algebra"), ("bilinear", "algebra"),
    ("clopban", "algebra"), ("bcialg", "algebra"), ("bciideal", "algebra"), ("aimloop", "algebra"),
    ("monoid", "algebra"), ("morph", "algebra"), ("nbvectsp", "algebra"), ("o_ring", "algebra"),
    ("prvect", "algebra"), ("qmax", "algebra"), ("quatern", "algebra"), ("quaterni", "algebra"),
    ("quofield", "algebra"), ("rmod", "algebra"), ("lmod", "algebra"), ("lmodfree", "algebra"),
    ("unialg", "algebra"), ("pralg", "algebra"), ("osalg", "algebra"), ("osafree", "algebra"),
    ("msualg", "algebra"), ("msafree", "algebra"), ("msaterm", "algebra"), ("msuhom", "algebra"),
    ("msalimit", "algebra"), ("msscyc", "algebra"), ("mssub", "algebra"), ("msinst", "algebra"),
    ("freealg", "algebra"), ("instalg", "algebra"), ("genealg", "algebra"), ("equation", "algebra"),
    ("algspec", "algebra"), ("ali2", "algebra"), ("endalg", "algebra"), ("cayldick", "algebra"),
    ("descip", "algebra"), ("ideal", "algebra"), ("hilbasis", "algebra"), ("hurwitz", "algebra"),
    ("galois", "algebra"), ("groeb", "algebra"), ("termord", "algebra"), ("polyalg", "algebra"),
    ("polyalgx", "algebra"), ("polydiff", "algebra"), ("polyform", "algebra"), ("polyred", "algebra"),
    ("polyvie", "algebra"), ("ratfunc", "algebra"), ("realalg", "algebra"), ("realset", "algebra"),
    ("valuat", "algebra"), ("valued", "algebra"), ("uniroots", "algebra"), ("uproots", "algebra"),
    ("struct", "algebra"), ("zmodul", "algebra"), ("zmodlat", "algebra"), ("normform", "algebra"),
    ("pua2mss", "algebra"), ("abcmiz", "algebra"), ("abian", "algebra"), ("absred", "algebra"),
    ("absvalue", "algebra"), ("fvsum", "algebra"), ("rusub", "algebra"), ("rvsum", "algebra"),
    # linear algebra
    ("matrix", "linear_algebra"), ("matr", "linear_algebra"), ("vectmetr", "linear_algebra"),
    ("matgrp", "linear_algebra"), ("ranknull", "linear_algebra"), ("zmatrlin", "linear_algebra"),
    ("rlaffin", "linear_algebra"), ("rlsub", "linear_algebra"),
    # number theory / arithmetic / number systems
    ("nat_", "number_theory"), ("nat_d", "number_theory"), ("int_", "number_theory"),
    ("rat_", "number_theory"), ("arytm", "number_theory"), ("arithm", "number_theory"),
    ("newton", "number_theory"), ("divis", "number_theory"), ("fib_num", "number_theory"),
    ("pepin", "number_theory"), ("prepower", "number_theory"), ("pythagtri", "number_theory"),
    ("radix", "number_theory"), ("bagord", "number_theory"), ("bagorder", "number_theory"),
    ("basel", "number_theory"), ("euclid", "number_theory"), ("euler", "number_theory"),
    ("eulrpart", "number_theory"), ("fib_fusc", "number_theory"), ("gaussint", "number_theory"),
    ("gcd_", "number_theory"), ("diophan", "number_theory"), ("irrat", "number_theory"),
    ("lagra4sq", "number_theory"), ("liouvil", "number_theory"), ("moebius", "number_theory"),
    ("niven", "number_theory"), ("ntalgo", "number_theory"), ("pells_eq", "number_theory"),
    ("peterson", "number_theory"), ("primreci", "number_theory"), ("pythtrip", "number_theory"),
    ("xprimes", "number_theory"), ("xprimet", "number_theory"), ("numpoly", "number_theory"),
    ("number", "number_theory"), ("numbers", "number_theory"), ("numeral", "number_theory"),
    ("numerals", "number_theory"), ("hilb10", "number_theory"), ("idea", "number_theory"),
    ("ackerman", "number_theory"),
    # analysis
    ("seq_", "analysis"), ("series", "analysis"), ("limfunc", "analysis"), ("cfcont", "analysis"),
    ("fcont", "analysis"), ("fdiff", "analysis"), ("cfdiff", "analysis"), ("integra", "analysis"),
    ("integr", "analysis"), ("rfunct", "analysis"), ("cfunct", "analysis"), ("cfuncdom", "analysis"),
    ("partfun", "analysis"), ("sin_cos", "analysis"), ("asympt", "analysis"), ("convex", "analysis"),
    ("convfun", "analysis"), ("ascoli", "analysis"), ("real_", "analysis"), ("complex", "analysis"),
    ("comseq", "analysis"), ("diffl", "analysis"), ("diff_", "analysis"), ("dyadic", "analysis"),
    ("bhsp", "analysis"), ("hermitan", "analysis"), ("c0sp", "analysis"), ("cc0sp", "analysis"),
    ("clopban", "analysis"), ("nagata", "analysis"), ("lpspace", "analysis"), ("lp_space", "analysis"),
    ("lpspacc", "analysis"), ("lopban", "analysis"), ("lopclset", "analysis"), ("mazurulm", "analysis"),
    ("hahnban", "analysis"), ("holder", "analysis"), ("leibniz", "analysis"), ("rolle", "analysis"),
    ("taylor", "analysis"), ("wallis", "analysis"), ("laplace", "analysis"), ("l_hospit", "analysis"),
    ("cousin", "analysis"), ("dblseq", "analysis"), ("seqfunc", "analysis"), ("seqm", "analysis"),
    ("rcomp", "analysis"), ("interva", "analysis"), ("intpro", "analysis"), ("nfcont", "analysis"),
    ("ncfcont", "analysis"), ("ndiff", "analysis"), ("pdiff", "analysis"), ("pdiffeq", "analysis"),
    ("hfdiff", "analysis"), ("vfunct", "analysis"), ("vsdiff", "analysis"), ("jct_misc", "analysis"),
    ("treal", "analysis"), ("rinfsup", "analysis"), ("wsierp", "analysis"), ("rsspace", "analysis"),
    ("ckspace", "analysis"), ("csspace", "analysis"), ("quin", "analysis"), ("mathmorp", "analysis"),
    ("xcmplx", "analysis"), ("xreal", "analysis"), ("xxreal", "analysis"), ("extreal", "analysis"),
    ("sincos10", "analysis"), ("square", "analysis"), ("comptrig", "analysis"), ("compl_sp", "analysis"),
    ("complfld", "analysis"), ("complsp", "analysis"), ("compts", "analysis"), ("curve", "analysis"),
    ("bspace", "analysis"), ("dualsp", "analysis"), ("nomin", "analysis"), ("normsp", "analysis"),
    ("real", "analysis"),
    # measure / probability / information
    ("mesfunc", "measure_theory"), ("measure", "measure_theory"), ("measur", "measure_theory"),
    ("mesfun", "measure_theory"), ("supinf", "measure_theory"), ("srings", "measure_theory"),
    ("dynkin", "measure_theory"), ("prob_", "probability"), ("dist_", "probability"),
    ("rndreal", "probability"), ("bor_cant", "probability"), ("random", "probability"),
    ("finance", "probability"), ("kolmog", "probability"), ("rpr", "probability"),
    ("entropy", "information_theory"),
    # topology
    ("tops_", "topology"), ("topgen", "topology"), ("topreal", "topology"), ("borsuk", "topology"),
    ("cantor", "topology"), ("compmetr", "topology"), ("compact", "topology"), ("tsep", "topology"),
    ("tsp_", "topology"), ("urysohn", "topology"), ("tietze", "topology"), ("frechet", "topology"),
    ("kurato", "topology"), ("brouwer", "topology"), ("pcomps", "topology"), ("tmap", "topology"),
    ("weierstr", "topology"), ("birkhoff", "topology"), ("chain", "topology"), ("alex", "topology"),
    ("connsp", "topology"), ("hausdorf", "topology"), ("heine", "topology"), ("isomichi", "topology"),
    ("metrizts", "topology"), ("metric", "topology"), ("net_", "topology"), ("pre_topc", "topology"),
    ("pscomp", "topology"), ("setlim", "topology"), ("simplex", "topology"), ("sppol", "topology"),
    ("sprect", "topology"), ("suszko", "topology"), ("t_0topsp", "topology"), ("t_1topsp", "topology"),
    ("taxonom", "topology"), ("tbsp", "topology"), ("tex_", "topology"), ("topalg", "topology"),
    ("topdim", "topology"), ("topgrp", "topology"), ("topmetr", "topology"), ("toprns", "topology"),
    ("topzari", "topology"), ("triang", "topology"), ("uniform", "topology"), ("wallace", "topology"),
    ("xregular", "topology"), ("fintopo", "topology"), ("fin_topo", "topology"), ("jordan", "topology"),
    ("mfold", "topology"), ("coh_sp", "topology"), ("cohsp", "topology"), ("closure", "topology"),
    ("decomp", "topology"), ("circled", "topology"), ("rltopsp", "topology"),
    # set theory
    ("zfmisc", "set_theory"), ("ordinal", "set_theory"), ("card_", "set_theory"),
    ("cardfil", "set_theory"), ("cardfin", "set_theory"), ("card_f", "set_theory"),
    ("wellord", "set_theory"), ("zf_", "set_theory"), ("classes", "set_theory"), ("zeta", "set_theory"),
    ("cfl", "set_theory"), ("card_l", "set_theory"), ("extens", "set_theory"), ("fraenkel", "set_theory"),
    ("index", "set_theory"), ("power", "set_theory"), ("pzfmisc", "set_theory"), ("surreal", "set_theory"),
    ("wellfnd", "set_theory"), ("wellset", "set_theory"), ("zfrefle", "set_theory"),
    # logic / foundations
    ("relat", "logic"), ("funct", "logic"), ("domain", "logic"), ("subset", "logic"),
    ("xboole", "logic"), ("boole", "logic"), ("boolealg", "logic"), ("tarski", "logic"),
    ("boolean", "logic"), ("models", "logic"), ("zfmodel", "logic"), ("margrel", "logic"),
    ("bvfunc", "logic"), ("predic", "logic"), ("schems", "logic"), ("calcul", "logic"),
    ("sets", "logic"), ("setfam", "logic"), ("lang", "logic"), ("compos", "logic"),
    ("comput", "logic"), ("cqc_", "logic"), ("qc_lang", "logic"), ("qc_trans", "logic"),
    ("fomodel", "logic"), ("henmodel", "logic"), ("hilbert", "logic"), ("modal", "logic"),
    ("modelc", "logic"), ("nelson", "logic"), ("prelamb", "logic"), ("proofs", "logic"),
    ("sheffer", "logic"), ("robbins", "logic"), ("heyting", "logic"), ("ltlaxio", "logic"),
    ("lukasi", "logic"), ("goedel", "logic"), ("goedcpuc", "logic"), ("grzlog", "logic"),
    ("turing", "logic"), ("recdef", "logic"), ("substut", "logic"), ("sublemma", "logic"),
    ("toler", "logic"), ("sysrel", "logic"), ("flexary", "logic"), ("fuzzy", "logic"),
    ("fuzimpl", "logic"), ("fuznorm", "logic"), ("fuznum", "logic"), ("fvaluat", "logic"),
    ("binari", "logic"), ("binarith", "logic"), ("binpack", "logic"), ("boolmark", "logic"),
    ("mboolean", "logic"), ("mcart", "logic"), ("member", "logic"), ("membered", "logic"),
    ("multop", "logic"), ("enumset", "logic"), ("eqrel", "logic"), ("partit", "logic"),
    ("partpr", "logic"), ("pboole", "logic"), ("pcs", "logic"), ("pdlax", "logic"),
    ("polnot", "logic"), ("prefer", "logic"), ("procal", "logic"), ("prsubset", "logic"),
    ("relset", "logic"), ("scheme", "logic"), ("setwise", "logic"), ("setwop", "logic"),
    ("xtuple", "logic"), ("finset", "logic"), ("finsop", "logic"), ("finsub", "logic"),
    ("funcop", "logic"), ("funcsdom", "logic"), ("dtconstr", "logic"), ("counters", "logic"),
    ("music_s", "logic"), ("axioms", "logic"), ("e_siec", "logic"), ("e_trans", "logic"),
    ("pl_axiom", "logic"), ("pre_circ", "logic"), ("pre_ff", "logic"), ("pre_poly", "logic"),
    ("mmlquer", "logic"), ("mmlquery", "logic"), ("roughif", "logic"), ("roughs", "logic"),
    # combinatorics / graph theory / algorithms
    ("graph", "combinatorics"), ("glib", "combinatorics"), ("sgraph", "combinatorics"),
    ("combin", "combinatorics"), ("stirl", "combinatorics"), ("ballot", "combinatorics"),
    ("binom", "combinatorics"), ("binomi", "combinatorics"), ("catalan", "combinatorics"),
    ("dilworth", "combinatorics"), ("bintree", "combinatorics"), ("tree", "combinatorics"),
    ("chord", "combinatorics"), ("finseq", "combinatorics"), ("rfinseq", "combinatorics"),
    ("afinsq", "combinatorics"), ("exchsort", "combinatorics"), ("hallmar", "combinatorics"),
    ("ramsey", "combinatorics"), ("friends", "combinatorics"), ("mycielsk", "combinatorics"),
    ("neckla", "combinatorics"), ("necklace", "combinatorics"), ("cgames", "combinatorics"),
    ("combgras", "combinatorics"), ("glcolo", "combinatorics"), ("glenum", "combinatorics"),
    ("glpacy", "combinatorics"), ("glunir", "combinatorics"), ("jgraph", "combinatorics"),
    ("lexbfs", "combinatorics"), ("rearran", "combinatorics"), ("huffman", "algorithms"),
    ("scpinvar", "algorithms"), ("scpisort", "algorithms"), ("scpqsort", "algorithms"),
    # geometry
    ("aff_", "geometry"), ("anproj", "geometry"), ("projred", "geometry"), ("afproj", "geometry"),
    ("afvect", "geometry"), ("analmetr", "geometry"), ("analoaf", "geometry"), ("analort", "geometry"),
    ("menelaus", "geometry"), ("geomtrap", "geometry"), ("euclidean", "geometry"), ("bkmodel", "geometry"),
    ("gtarski", "geometry"), ("knab", "geometry"), ("collsp", "geometry"), ("conaffm", "geometry"),
    ("conmetr", "geometry"), ("diraf", "geometry"), ("extpro", "geometry"), ("incproj", "geometry"),
    ("incsp", "geometry"), ("midsp", "geometry"), ("ortsp", "geometry"), ("papdesaf", "geometry"),
    ("pappus", "geometry"), ("pardepap", "geometry"), ("parsp", "geometry"), ("pascal", "geometry"),
    ("pasch", "geometry"), ("pencil", "geometry"), ("projdes", "geometry"), ("projpl", "geometry"),
    ("semi_af", "geometry"), ("symsp", "geometry"), ("transgeo", "geometry"), ("translac", "geometry"),
    ("homothet", "geometry"), ("hessenbe", "geometry"), ("helly", "geometry"), ("revrot", "geometry"),
    ("euclmetr", "geometry"), ("ftacell", "geometry"),
    # verification / algorithms / CS
    ("ami_", "verification"), ("amistd", "verification"), ("scm", "verification"),
    ("circuit", "verification"), ("circcmb", "verification"), ("circcomb", "verification"),
    ("circtrm", "verification"), ("aofa", "verification"), ("armstrng", "verification"),
    ("aescip", "verification"), ("fscirc", "verification"), ("goboard", "verification"),
    ("pblty", "verification"), ("sfmastr", "verification"), ("sparc", "verification"),
    ("memstr", "verification"), ("fsm", "verification"), ("facirc", "verification"),
    ("gates", "verification"), ("twoscomp", "verification"), ("bcsl", "verification"),
    ("computer", "verification"), ("ec_pf", "verification"), ("ff_siec", "verification"),
    ("filerec", "verification"), ("flang", "verification"), ("gfacirc", "verification"),
    ("petri", "verification"), ("pnproc", "verification"), ("prgcor", "verification"),
    ("reloc", "verification"), ("sf_mastr", "verification"), ("stacks", "verification"),
    ("neurons", "verification"), ("gate", "verification"), ("gobrd", "verification"),
    # floating point / intervals
    ("flange", "floating_point"),
]


def _mizar_field(file_path: str) -> str:
    name = Path(file_path).stem
    for prefix, field in MIZAR_FIELD_RULES:
        if name.startswith(prefix):
            return field
    return "other"


# NaturalProofs: keyword rules for the ProofWiki domain (Stacks -> algebraic
# geometry, trench -> analysis are handled separately by source filename).
NP_FIELD_KEYWORDS = [
    ("number_theory", ["prime", "divisor", "divisib", "greatest common", "modulo", "congruen",
        "diophantine", "arithmetic", "integer", "fermat", "mobius", "totient", "goldbach",
        "perfect number", "triangular number", "polygonal", "pythagorean triple", "euclid",
        "square root of", "irrational", "fundamental theorem of arithmetic", "p-adic",
        "continued fraction", "fibonacci", "lucas number", "binet", "nicomachus"]),
    ("algebra", ["group", "subgroup", "ring ", "field", "polynomial", "galois", "homomorphism",
        "isomorphism", "coset", "semigroup", "monoid", "quaternion", "normal subgroup",
        "cyclic group", "symmetric group", "lagrange", "sylow", "schur", "zassenhaus", "cayley",
        "jordan-holder", "abelian", "commutator", "operation", "identity", "idempotent",
        "cancellable", "invertible", "direct product", "algebraic structure", "magma",
        "subsemigroup", "quadratic", "kernel", "module", "submodule", "transposition"]),
    ("linear_algebra", ["linear", "matrix", "eigenvalue", "eigenvector", "determinant",
        "vector space", "basis", "dimension", "rank", "nullity", "inner product", "orthogonal",
        "quadratic form", "bilinear", "adjoint", "transpose"]),
    ("analysis", ["limit", "continu", "differenti", "derivative", "integral", "series",
        "sequence", "convergen", "cauchy", "taylor", "fourier", "laplace", "banach",
        "hilbert space", "norm", "metric", "bounded", "uniform", "lebesgue", "riemann",
        "carath", "dirichlet", "basel", "exponential function", "sine", "cosine",
        "trigonometric", "0.999", "euler's formula", "de moivre", "complex number", "analytic",
        "harmonic", "weierstrass", "logarithm", "floor", "ceiling", "real number", "gamma"]),
    ("topology", ["topolog", "open set", "closed set", "compact", "connected", "homeomorph",
        "hausdorff", "homotopy", "fundamental group", "continuou", "metric space",
        "separation axiom", "path-connected", "neighbourhood"]),
    ("combinatorics", ["combinat", "graph", "binomial", "permutation", "partition", "ramsey",
        "stirling", "pascal", "skolem", "counting", "tree", "matching", "latin square",
        "block design", "derangement"]),
    ("geometry", ["geometry", "triangle", "circle", "angle", "polygon", "pythagoras",
        "law of cosines", "law of sines", "congruent", "similar", "area", "perimeter",
        "euclidean", "plane", "parallel", "pappus", "desargues", "menelaus", "ceva",
        "inscribed", "circumscribed", "polyhedron", "brahmagupta"]),
    ("set_theory", ["set", "cardinal", "ordinal", "zorn", "axiom of choice", "well-order",
        "transfinite", "continuum", "russell", "union is", "intersection is", "cartesian product",
        "symmetric difference", "subset", "complement", "power set", "empty set", "relation",
        "mapping", "injection", "surjection", "bijection", "equivalence class", "reflexiv",
        "transitiv", "domain", "codomain", "image", "preimage", "restriction", "ordered pair",
        "quotient", "function"]),
    ("order_theory", ["lattice", "poset", "supremum", "infimum", "greatest", "least",
        "upper bound", "lower bound", "max and min", "maximal", "minimal", "chain", "antichain"]),
    ("logic", ["logic", "boolean", "tautolog", "syllogis", "propositional", "modus",
        "de morgan", "truth table", "sequent", "implication", "deduction", "first-order",
        "quantifier", "predicate", "natural deduction", "resolution", "inference rule",
        "axiom schema", "generalisation", "instantiation", "disjunction", "conjunction",
        "exclusive or", "indirect proof"]),
    ("probability", ["probabilit", "random", "expectation", "variance", "distribution", "bayes",
        "markov", "conditional probability", "binomial distribution", "poisson", "bernoulli",
        "sigma-algebra"]),
]


def _naturalproofs_field(record: dict) -> str:
    src = (record.get("source") or {}).get("file", "")
    if "stacks" in src:
        return "algebraic_geometry"
    if "trench" in src:
        return "analysis"
    text = ((record.get("theorem_name") or "") + " " + (record.get("statement") or "")).lower()
    for field, kws in NP_FIELD_KEYWORDS:
        for kw in kws:
            if kw in text:
                return field
    return "other"


# Lean Workbook: tag -> domain (first matching tag wins).
LEANWB_TAG_FIELD = {
    "number_theory": "number_theory",
    "modular_arithmetic": "number_theory",
    "algebra": "algebra",
    "inequality": "algebra",
    "equation": "algebra",
    "function": "algebra",
    "trigonometry": "analysis",
    "calculus": "analysis",
    "sequence": "analysis",
    "series": "analysis",
    "complex_numbers": "analysis",
    "combinatorics": "combinatorics",
    "combination": "combinatorics",
    "probability": "probability",
    "geometry": "geometry",
}


def _hol_field(record) -> str:
    """Classify HOL Light / HOL4 by the theory `library` path."""
    lib = ((record.get("source") or {}).get("library") or "").lower()
    rules = [
        ("probability", "probability"),
        ("lebesgue", "measure_theory"),
        ("measure", "measure_theory"),
        ("metric", "topology"),
        ("topology", "topology"),
        ("jordan", "topology"),
        ("multivariate", "analysis"),
        ("analysis", "analysis"),
        ("complex", "analysis"),
        ("real", "analysis"),
        ("algebra", "algebra"),
        ("group", "algebra"),
        ("ring", "algebra"),
        ("field", "algebra"),
        ("polynomial", "algebra"),
        ("linear", "linear_algebra"),
        ("vector", "linear_algebra"),
        ("combin", "combinatorics"),
        ("graph", "combinatorics"),
        ("cardinal", "set_theory"),
        ("pred_set", "set_theory"),
        ("relation", "set_theory"),
        ("quotient", "set_theory"),
        ("num", "number_theory"),
        ("arithmetic", "number_theory"),
        ("divis", "number_theory"),
        ("gcd", "number_theory"),
        ("bool", "logic"),
        ("logic", "logic"),
        ("library", "logic"),
        ("root", "logic"),
    ]
    for prefix, field in rules:
        if prefix in lib:
            return field
    return "other"


def _leanwb_field(record) -> str:
    src = record.get("source") or {}
    for tag in src.get("tags") or []:
        field = LEANWB_TAG_FIELD.get(tag)
        if field:
            return field
    # fall back to keyword matching on the NL statement (lean_workbook_plus has no tags)
    text = (record.get("statement_nl") or "").lower()
    for field, kws in NP_FIELD_KEYWORDS:
        for kw in kws:
            if kw in text:
                return field
    return "other"


AFP_FIELDS = {
    "number_theory": ("number theory", "prime numbers", "primality", "riemann zeta"),
    "linear_algebra": ("linear algebra", "matrices", "matrix", "vector spaces"),
    "graph_theory": ("graph theory", "graphs", "digraph", "graph"),
    "probability": ("probability", "martingale", "markov chains"),
    "analysis": ("analysis", "integration", "calculus", "differential equations"),
    "geometry": ("geometry", "euclidean geometry"),
    "topology": ("topology", "topological spaces"),
    "algebra": ("group theory", "algebra", "polynomials", "rings"),
    "logic": ("logic", "lambda calculus", "modal logic"),
    "automata_theory": ("automata", "turing machines"),
}


def _afp_field(record: dict) -> str:
    source = record.get("source") or {}
    path = Path(source.get("file") or "") if isinstance(source, dict) else Path()
    # Prefer the AFP entry over generic helper theory names.
    parts = path.parts
    entry = path.parent.name
    if "thys" in parts and parts.index("thys") + 2 < len(parts):
        entry = parts[parts.index("thys") + 1]
    for label in (entry, path.stem):
        words = " " + re.sub("[^a-z0-9]+", " ", label.lower()) + " "
        for field, markers in AFP_FIELDS.items():
            if any(f" {marker} " in words for marker in markers):
                return field
    return "other"


def classify_field(record: dict) -> str:
    if record.get("dataset") == "afp":
        return _afp_field(record)
    dataset = record.get("dataset")
    prover = record.get("prover")

    if dataset == "mathlib4":
        src = record.get("source") or {}
        return _mathlib_field(src.get("file", ""))

    if dataset == "mathlib":
        src = record.get("source") or {}
        return _mathlib3_field(src.get("file", ""))

    if dataset == "leandojo":
        src = record.get("source") or {}
        return _mathlib3_field(src.get("file", ""))

    if dataset in ("hol-light", "hol4"):
        return _hol_field(record)

    if dataset == "mathcomp":
        src = record.get("source") or {}
        return _mathcomp_field(src.get("file", ""))

    if dataset == "coq-facts-props-proofs":
        src = record.get("source") or {}
        if isinstance(src, str):
            try:
                src = json.loads(src)
            except Exception:
                src = {}
        return _coqfacts_field(src.get("symbolic_name", ""))

    if dataset == "minif2f":
        return _classify_minif2f(record.get("theorem_name", ""))

    if dataset == "proofnet":
        ident = record.get("id", "") or record.get("theorem_name", "")
        return _by_prefix(ident.split("|", 1)[0], PROOFNET_PREFIX)

    if dataset == "mizar-mml":
        src = record.get("source") or {}
        return _mizar_field(src.get("file", ""))

    if dataset == "naturalproofs":
        return _naturalproofs_field(record)

    if dataset == "lean-workbook":
        return _leanwb_field(record)

    if prover == "metamath":
        return _classify_tokens(record.get("statement", ""), record.get("theorem_name", ""))

    return "other"


def count_steps(record: dict) -> int:
    proof = record.get("proof") or ""
    if record.get("prover") == "metamath":
        return len(proof.split())
    return len([line for line in proof.splitlines() if line.strip()])


def enrich_record(record: dict) -> dict:
    proof = record.get("proof") or ""
    record["proof_len"] = len(proof)
    record["num_steps"] = count_steps(record)
    record["field"] = classify_field(record)
    if not record.get("license"):
        record["license"] = LICENSES.get(record.get("dataset"), "unknown")
    return record


# Per-source license for the cleaned records we distribute. mathlib4 and the
# Lean portion of miniF2F are Apache-2.0, set.mm is CC0, ProofNet is MIT.
LICENSES = {
    "mathlib4": "Apache-2.0",
    "mathlib": "Apache-2.0",
    "setmm": "CC0-1.0",
    "isetmm": "CC0-1.0",
    "minif2f": "Apache-2.0",
    "proofnet": "MIT",
    "mathcomp": "CeCILL-B",
    "afp": "BSD-3-Clause or LGPL (per entry)",
    "pisa": "BSD-3-Clause",
    "naturalproofs": "CC-BY-4.0",
    "mizar-mml": "GPL and/or CC-BY-SA (copyleft; review before use)",
    "hol-light": "BSD-2-Clause",
    "hol4": "BSD-3-Clause",
}
