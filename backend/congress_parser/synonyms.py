"""
Words that people search for, and what laws call the same thing.

Bills never say "food stamps" or "Obamacare", so a search for those words finds nothing.
Embeddings help with that, but can't say for sure that something is a match. What is here
is certain: it filters a bill, and the page can say which words it also looked for.

When a search misses something, add the words here and the search to SEARCHES in
benchmarks/bill_search.py, which checks that it finds the right sections.
"""

import re
from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class Group:
    # These mean the same: searching for one finds all of them
    words: Tuple[str, ...]
    # Kinds or parts of it. They are found too, but don't find the others
    also: Tuple[str, ...] = ()
    # Only for searching, because in a bill they mostly mean something else
    typed: Tuple[str, ...] = ()
    # Titles of the US Code that are about nothing else, such as "26"
    titles: Tuple[str, ...] = ()


def group(words: str, also: str = "", typed: str = "", titles: str = "") -> Group:
    return Group(
        *(
            tuple(x.strip() for x in text.split(",") if x.strip())
            for text in (words, also, typed, titles)
        )
    )


# The search already ignores endings: "tax" finds "taxes", but not "taxation"
GROUPS = [
    # Taxes
    group("tax, taxation", also="taxable, taxpayer", titles="26"),
    group("IRS, Internal Revenue Service"),
    group("child tax credit", typed="CTC"),
    group("earned income tax credit, earned income credit, EITC"),
    group(
        "estate tax, estate and gift tax",
        also="basic exclusion amount",
        typed="death tax, inheritance tax",
    ),
    group("SALT deduction, state and local taxes", typed="SALT, SALT cap"),
    group("capital gains, capital gain"),
    group("tariff, customs duty", also="duties on imports, Harmonized Tariff Schedule"),
    group("tip, tips", also="tipped employee", typed="gratuity"),
    # Health
    group(
        "Affordable Care Act, Patient Protection and Affordable Care Act",
        also="qualified health plan, premium tax credit",
        typed="Obamacare, ACA",
    ),
    group("Medicaid", also="medical assistance, State plan under title XIX"),
    group("Medicare", also="title XVIII of the Social Security Act"),
    group("CHIP, Children's Health Insurance Program", also="State child health plan"),
    group(
        "abortion",
        also="reproductive health, family planning",
        typed="Planned Parenthood, pro-life, pro-choice",
    ),
    group(
        "prescription drug, prescription drugs",
        also="covered outpatient drug, pharmacy benefit manager",
        typed="medication, medicine, PBM",
    ),
    group(
        "mental health, behavioral health",
        also="psychiatric, suicide prevention",
    ),
    group(
        "opioid, opioids",
        also="fentanyl, substance use disorder, naloxone",
        typed="overdose",
    ),
    group("health savings account", typed="HSA"),
    group("telehealth, telemedicine"),
    group(
        "nursing home, nursing facility",
        also="skilled nursing facility, long-term care facility",
    ),
    # Help with the cost of living
    group(
        "food stamps, supplemental nutrition assistance, SNAP",
        also="Food and Nutrition Act, thrifty food plan",
        typed="EBT",
    ),
    group("WIC, special supplemental nutrition program for women"),
    group(
        "TANF, temporary assistance for needy families",
        typed="welfare",
    ),
    group(
        "child care, childcare",
        also="dependent care, Child Care and Development Block Grant",
        typed="daycare, day care",
    ),
    group("Social Security", also="old-age and survivors insurance", typed="OASDI"),
    group("SSI, supplemental security income"),
    group(
        "affordable housing, low-income housing",
        also="public housing, section 8 voucher, rental assistance",
    ),
    group("unemployment, unemployment compensation", also="unemployment insurance"),
    # Education
    group(
        "student loan, student loans",
        also="Federal Direct Loan, loan forgiveness, income-based repayment, "
        "Federal Direct PLUS",
        typed="student debt, college loan, college debt",
    ),
    group("Pell Grant", also="workforce Pell"),
    group(
        "college, institution of higher education",
        also="higher education",
        typed="university",
    ),
    group("charter school, school choice", also="scholarship granting organization"),
    # Immigration
    group(
        "immigration, Immigration and Nationality Act",
        also="alien, noncitizen, naturalization, asylum, lawful permanent resident",
        typed="immigrant, migrant, illegal immigrant, undocumented",
        titles="8",
    ),
    group("Immigration and Customs Enforcement", typed="ICE"),
    group(
        "deportation, removal proceedings",
        also="removal of aliens, detention capacity, expedited removal",
    ),
    group("asylum, refugee", also="credible fear"),
    group("border wall, border barrier", also="barrier system, border infrastructure"),
    # Energy and the environment
    group(
        "electric vehicle, electric vehicles, clean vehicle",
        also="plug-in electric drive motor vehicle, alternative fuel vehicle, "
        "clean heavy-duty vehicle",
        typed="electric car, EV, Tesla",
    ),
    group(
        "climate change, greenhouse gas, global warming",
        also="carbon dioxide, methane emissions",
    ),
    group(
        "renewable energy, clean energy, clean electricity",
        also="solar, wind energy, geothermal",
        typed="green energy",
    ),
    group(
        "oil and gas, petroleum, crude oil",
        also="natural gas, offshore leasing",
        typed="fossil fuel, drilling, fracking",
    ),
    group("nuclear energy, nuclear power", also="advanced nuclear"),
    group("EPA, Environmental Protection Agency"),
    # Crime, guns and the military
    group(
        "firearm, gun",
        also="machinegun, silencer, ammunition, short-barreled rifle, "
        "short-barreled shotgun, destructive device",
        typed="weapon, rifle, pistol, handgun",
    ),
    group(
        "marijuana, marihuana, cannabis",
        also="tetrahydrocannabinol, hemp",
        typed="weed",
    ),
    group("veteran, veterans", typed="VA", titles="38"),
    group("Department of Defense", also="Armed Forces", typed="Pentagon, military"),
    group("law enforcement, police", also="peace officer", typed="cops"),
    # Work and money
    group("labor union, labor organization", also="collective bargaining", typed="union"),
    group("minimum wage", also="Fair Labor Standards Act"),
    group("overtime", also="overtime compensation"),
    group("retirement plan, pension", also="individual retirement", typed="401k, IRA"),
    group(
        "cryptocurrency, digital asset",
        also="stablecoin, blockchain",
        typed="crypto, bitcoin",
    ),
    group("bankruptcy", titles="11"),
    group("debt limit, debt ceiling", also="public debt limit, limitation on the public debt"),
    # Everything else
    group("artificial intelligence, AI", also="machine learning, automated decision"),
    # Not "election", which in tax law is a choice that someone makes
    group(
        "voter registration, Federal election",
        also="voting rights, ballot, polling place",
        typed="election, voting, vote, voter",
    ),
    group("disability, disabilities, disabled", also="Americans with Disabilities Act"),
    group(
        "transgender, gender identity",
        also="gender transition, biological sex",
        typed="trans, LGBTQ",
    ),
    group("farmer, farm, agricultural producer", typed="farming"),
    group("FEMA, Federal Emergency Management Agency", also="disaster relief"),
    group("internet, broadband", also="electromagnetic spectrum", typed="wifi"),
]

WORD = re.compile(r"[a-z0-9]+(?:['’][a-z]+)?")
QUOTED = re.compile(r'"([^"]*)"')


@dataclass(frozen=True)
class Piece:
    """Part of a search. Any of the phrases will do, and all pieces have to be found"""

    phrases: Tuple[str, ...]
    titles: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Search:
    pieces: Tuple[Piece, ...]
    # What is looked for besides the words of the search itself, to show
    added: Tuple[str, ...]


def singular(word: str) -> str:
    word = word.removesuffix("'s")
    if len(word) <= 3 or not word.endswith("s") or word.endswith("ss"):
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if re.search("(x|ch|sh|ss)es$", word):
        return word[:-2]
    return word[:-1]


def normalize(text: str) -> Tuple[str, ...]:
    """Words in lower case and without the ending of a plural, to compare"""
    return tuple(singular(x) for x in WORD.findall(text.lower().replace("’", "'")))


def index_groups(groups: List[Group]) -> Dict[Tuple[str, ...], List[Group]]:
    index: Dict[Tuple[str, ...], List[Group]] = {}
    for item in groups:
        for phrase in {normalize(x) for x in item.words + item.typed}:
            index.setdefault(phrase, []).append(item)
    return index


INDEX = index_groups(GROUPS)
LONGEST = max(len(x) for x in INDEX)


def parse_search(text: str) -> Search:
    """
    Splits a search into what has to be found, with the synonyms of the longest phrases
    that have any. Words in quotes are searched for as they are.
    """
    pieces: List[Piece] = []
    added: List[str] = []
    for position, part in enumerate(QUOTED.split(text)):
        if position % 2:
            if normalize(part):
                pieces.append(Piece((part.strip(),)))
            continue
        words = WORD.findall(part.lower().replace("’", "'"))
        start = 0
        while start < len(words):
            groups: List[Group] = []
            size = 1
            for size in range(min(LONGEST, len(words) - start), 0, -1):
                phrase = " ".join(words[start : start + size])
                groups = INDEX.get(normalize(phrase), [])
                if groups:
                    break
            own = " ".join(words[start : start + size])
            synonyms = [x for item in groups for x in item.words + item.also]
            seen = {normalize(own)}
            extra = []
            for synonym in synonyms:
                if normalize(synonym) not in seen:
                    seen.add(normalize(synonym))
                    extra.append(synonym)
            pieces.append(
                Piece((own, *extra), tuple(x for item in groups for x in item.titles))
            )
            added += [x for x in extra if x not in added]
            start += size
    return Search(tuple(pieces), tuple(added))
