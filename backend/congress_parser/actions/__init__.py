"""
Legislative action type definitions and regex-based text classification.

Bills amend existing law through standardized amendment language. This module
classifies bill clause text into action types (strike, insert, replace, repeal,
etc.) using regex pattern matching. Each action type has one or more regex
patterns with named capture groups that extract the operands of the amendment.

Example bill clause text and how it maps to actions:
    "by striking '5 years' and inserting '10 years'"
        → ActionType.STRIKE_TEXT with to_remove_text="5 years", to_replace="10 years"

    "Section 101(a) of title 42, United States Code, is amended to read as follows:"
        → ActionType.REPLACE_SECTION with target="Section 101(a)", within="title 42..."

    "is amended by adding at the end the following:"
        → ActionType.INSERT_END

Pattern ordering within each action type matters: more specific patterns are
listed first, with general fallback patterns last. The first matching pattern
wins, so specific patterns can capture additional named groups that general
patterns would miss.
"""

import re
from typing import Dict, Optional, TypedDict
from congress_parser.logger import log
from unidecode import unidecode
from enum import Enum


class ActionType(str, Enum):
    SHORT_TITLE = "SHORT-TITLE"
    PURPOSE = "PURPOSE"
    CONGRESS_FINDS = "CONGRESS-FINDS"
    REPLACE_SECTION = "REPLACE-SECTION"
    IN_CONTEXT = "IN-CONTEXT"
    AMEND_MULTIPLE = "AMEND-MULTIPLE"
    STRIKE_TEXT = "STRIKE-TEXT"
    STRIKE_END = "STRIKE-END"
    STRIKE_TEXT_MULTIPLE = "STRIKE-TEXT-MULTIPLE"
    STRIKE_TEXT_INSERT = "STRIKE-TEXT-INSERT"
    INSERT_SECTION_AFTER = "INSERT-SECTION-AFTER"
    INSERT_END = "INSERT-END"
    INSERT_TEXT_AFTER = "INSERT-TEXT-AFTER"
    INSERT_TEXT_BEFORE = "INSERT-TEXT-BEFORE"
    INSERT_TEXT = "INSERT-TEXT"
    INSERT_TEXT_END = "INSERT-TEXT-END"
    STRIKE_INSERT_SECTION = "STRIKE-INSERT-SECTION"
    STRIKE_SECTION_INSERT = "STRIKE-SECTION-INSERT"
    STRIKE_SUBSECTION = "STRIKE-SUBSECTION"
    STRIKE_PARAGRAPHS_MULTIPLE = "STRIKE-PARAGRAPHS-MULTIPLE"
    REDESIGNATE = "REDESIGNATE"
    REPEAL = "REPEAL"
    EFFECTIVE_DATE = "EFFECTIVE-DATE"
    SUNSET = "SUNSET"
    TABLE_OF_CONTENTS = "TABLE-OF-CONTENTS"
    TABLE_OF_CHAPTERS = "TABLE-OF-CHAPTERS"
    INSERT_CHAPTER_AT_END = "INSERT-CHAPTER-AT-END"
    TERM_DEFINITION = "TERM-DEFINITION"
    TERM_DEFINITION_SECTION = "TERM-DEFINITION-SECTION"
    TERM_DEFINITION_REF = "TERM-DEFINITION-REF"
    DATE = "DATE"
    FINANCIAL = "FINANCIAL"
    TRANSFER_FUNDS = "TRANSFER-FUNDS"
    RECISSION = "RECISSION"


# TODO: This whole file is some honkin bullshit. It's entirely unsustainable, but at the same time, unless I can get them to follow standards, I'm not sure
# I can actually do anything else but maintain a long ass list of regexes.


# Master dictionary mapping each ActionType to an ordered list of regex patterns.
# All regexes use named capture groups for structured data extraction.
# Common capture group names across patterns:
#   target       - The section/subsection being modified (e.g. "subsection (a)(1)")
#   within       - The broader context (e.g. "title 42, United States Code")
#   to_remove_text - Quoted text to strike from existing law
#   to_replace   - Quoted text to insert in place of struck text
#   to_insert_text - Quoted text to insert (without striking)
regex_holder = {
    ActionType.SHORT_TITLE: [
        r"This (?P<context_type>(?:Act|(?:sub)?title|part)) may be cited as the \"?(?P<title>.+?)\"? or the \"?(?P<short_title>.+?)\"?\.",
        r"This (?P<context_type>(?:Act|(?:sub)?title|part)) may be cited as the \"?(?P<title>.+?)\"?\.",
    ],
    ActionType.PURPOSE: [r"The purpose of this Act is (?P<purpose>.+)\."],
    ActionType.CONGRESS_FINDS: [r"Congress finds the following:"],
    ActionType.REPLACE_SECTION: [
        r"(?P<target>.+?)(?: of (?P<within>.+?),?)? is (?:further )?amended.?to read as follows:?",
        r"The (?P<target>.+?) is amended to read as follows:",
        r"by amending (?P<target>.+?) to read as follows:",
    ],
    ActionType.IN_CONTEXT: [r"^in (?P<target>.*)-$"],
    ActionType.AMEND_MULTIPLE: [
        r"(?P<target>.+?)(?: of (?P<within>.+?),?)? is (?:further )?amended.?",
        r"(?P<target>.+?) of Public Law (?P<public_law_cite>.+?) \((?P<within>.+?)\) is amended-?",
    ],
    ActionType.STRIKE_TEXT: [
        r"(?:(?P<target>.+?) of (?P<within>.+?) is amended )?by striking \"(?P<to_remove_text>.+?)\" and inserting \"(?P<to_replace>.+?)\"\.",
        r"(?:in (?P<target>.*),)?\s?by striking \"(?P<to_remove_text>.+?)\" and inserting \"(?P<to_replace>.+?)\"(?:\.|;)",
        r"(?:(?P<target>.+?) of (?P<within>.+?) is amended )?by striking \"(?P<to_remove_text>.+?)\"\.",
        r"in (?P<target>.+?), by striking \"(?P<to_remove_text>.+?)\" at the end;",
        r"in (?P<target>.+?), by striking \"(?P<to_remove_text>.+?)\";(?: and)?",
        r"by striking \"(?P<to_remove_text>.+?)\"(?:;|\.)",
        r"by striking \"(?P<to_remove_text>.+?)\" at the end of (?P<target>.+?)(?:;|\.)",
        r"in (?P<target>.*) by striking \"(?P<to_remove_text>.+?)\" and inserting \"(?P<to_replace>.+?)\"(?:, and)?",
        r"in (?P<target>.*), by striking \"(?P<to_remove_text>.+?)\" and all that follows and inserting a (?P<to_replace>.+?); and",
    ],
    ActionType.STRIKE_END: [
        r"by striking the (?P<remove_period>period) at the end and inserting \"(?P<to_replace>.+?)\"",
        r"by striking the (?P<remove_comma>comma) at the end and inserting \"(?P<to_replace>.+?)\"",
    ],
    ActionType.STRIKE_TEXT_MULTIPLE: [
        r"in (?P<target>.+?), by striking \"(?P<to_remove_text>.+?)\" and inserting \"(?P<to_replace>.+?)\" each place the term appears;",
        r"by striking \"(?P<to_remove_text>[^\"]+)\" and inserting \"(?P<to_replace>[^\"]+)\" each place",
        r"by striking \"(?P<to_remove_text>.+?)\" each place (?:it|(?:such|the|that) (?:term|phrase)) appears and inserting \"(?P<to_replace>.+?)\"",
    ],
    ActionType.STRIKE_INSERT_SECTION: [
        r"by striking \"(?P<to_remove_section>.+?)\" and inserting the following:"
    ],
    ActionType.INSERT_SECTION_AFTER: [
        r"(?P<target>.+?)(?: of (?P<within>.+?),?)? is (?:further )?amended by inserting after (?P<target_section>(?:sub)?(?:section|paragraph) .+?) the following(?: new (paragraph|section)s?)?:",
        r"(?:by )?inserting after (?P<target>(?:sub)?(?:section|paragraph) .+?) the following(?: (?:new )?(?:sub)?(?:section|paragraph)s?)?:",
    ],
    ActionType.INSERT_END: [
        r"At the end of (?P<target>.+?) of (?P<within>.+?),? insert the following:",
        r"(?P<target>.+?)(?: of (?P<within>.+?),?)? is (?:further )?amended by adding at the end the following:$",
        r"in (?P<target>.*), by adding at the end the following new (?:sub)?paragraph:",
        r"by adding at the end the following new (?:sub)?(?:section|paragraph|clause):",
        r"by adding at the end the following:",
        r"by adding at the end following:$",
    ],
    ActionType.INSERT_TEXT_AFTER: [
        r"(?P<target>.+?)(?: of (?P<within>.+?),?)? is (?:further )?amended.? by inserting \"(?P<to_insert_text>.+?)\" after \"(?P<to_remove_text>.+?)\"(?:; and|\.)",
        r"(?P<target>.+?)(?: of (?P<within>.+?),?)? is (?:further )?amended.? by inserting after \"(?P<to_remove_text>.+?)\" the following: \"(?P<to_insert_text>.+?)\"(?:; and|\.)",
        r"^in (?P<target>.+?), by inserting \"(?P<to_insert_text>.+?)\" after \"(?P<to_remove_text>.+?)\";?",
        r"^by inserting \"(?P<to_insert_text>.+?)\" after \"(?P<to_remove_text>.+?)\";?",
    ],
    ActionType.INSERT_TEXT_BEFORE: [
        r"(?:in (?P<target>.+?), )?by inserting before the (?P<period_at_end>period at the end) the following:?\s*\"(?P<to_insert_text>.+?)\";?\s*(?:and)?"
    ],
    ActionType.INSERT_TEXT: [
        r"(?:(?P<target>.+?) of (?P<within>.+?) is amended )?by inserting \"(?P<to_insert_text>.+?)\" before \"(?P<target_text>.+?)\".?"
    ],
    ActionType.INSERT_TEXT_END: [
        r"in (?P<target>.+?), by adding \"(?P<to_replace>.+?)\" at the end;",
        r"(?P<target>.+?)(?: of (?P<within>.+?),?)? is (?:further )?amended.? by adding at the end the following: \"(?P<to_insert_text>.+?)\"(?:; and|\.)",
        r"by adding at the end the following: \"(?P<to_replace>.+?)\"",
    ],
    ActionType.STRIKE_SECTION_INSERT: [
        r"by striking (?P<target>(?:sub)?(?:section|paragraph|clause) .+?) and inserting the following:"
    ],
    ActionType.STRIKE_SUBSECTION: [  # Done?
        r"(?P<target>.+?)(?: of (?P<within>.+?),?)? is (?:further )?amended.? by striking (?P<to_remove_section>(?:sub)?(?:section|paragraph|clause) .+?)(?:;|\.)",
        r"by striking (?P<to_remove_section>(?:sub)?(?:section|paragraph|clause) .+?)(?:;|\.)",
    ],
    ActionType.STRIKE_PARAGRAPHS_MULTIPLE: [
        r"by striking (?:sub)?(?:section|paragraph|clause)s (?P<to_remove_sections>.+?)(?:;|\.)"
    ],
    ActionType.REDESIGNATE: [  # Done
        r"by redesignating (?P<target>.+?) as (?P<redesignation>.+?)(;|\.)",
        r"redesignating\s+(?P<target>.+?)\s+as\s+(?P<redesignation>.+?);\s*(?:and)?",
    ],
    ActionType.REPEAL: [
        r"(?P<target>.+?)(?: of (?P<within>.+?),?)? is repealed.?",
        r"(?P<target>Section\s+\d+)(?:\s+of\s+(?P<within>.+?))?\s+is(?: hereby)? repealed\.",
    ],
    ActionType.EFFECTIVE_DATE: [
        r"The amendments made by this section shall apply to taxable years beginning after (?P<effective_date>.+?)\.",
        r"The amendments made by (?P<target>.+?) shall take effect on (?P<effective_date>.+?), and",
        r"not later than (?P<amount>\d+) (?P<unit>(hour|day|week|month|year)s?) after the (?:date of )?(?:the )?enactment of (?:(this|the .*?)) Act",
        r"not later than (?P<amount>\d+) (?P<unit>(hour|day|week|month|year)s?) after the (?:date of )?(?:the )?enactment of (?:(this|the .*?)) Act",
        r"Beginning on the date that is (?P<amount>\d+) (?P<unit>(hour|day|week|month|year)s?) after the (?:date of )(?:the )?enactment of this Act",
        r"Effective on the date of the enactment of this Act",
        r"Effective on the date of enactment of this Act",
        r"Effective beginning on the date of the enactment of this Act",
        r"On and after the (?:date of )?(?:the )?enactment of this Act",
        r"within (?P<amount>\d+) (?P<unit>(hour|day|week|month|year)s?) after the (?:date of )?(?:the )?enactment of this Act",
        r"take effect (?P<amount>\d+) (?P<unit>(hour|day|week|month|year)s?) after the (?:date of )?(?:the )?enactment of this Act",
        r"(?P<amount>\d+) (?P<unit>(hour|day|week|month|year)s?) after the effective date of this Act.",
        r"This Act shall take effect (?P<amount>one) (?P<unit>(hour|day|week|month|year)s?) after the date of enactment.",
    ],
    ActionType.SUNSET: [
        r"(?P<target>.+?) shall (?:cease to have effect|cease to be effective|expire|terminate) on (?P<sunset_date>.+?)\.",
        r"(?P<target>.+?) shall (?:cease to have effect|cease to be effective|expire|terminate) (?P<amount>\d+) (?P<unit>(hour|day|week|month|year)s?) after (?P<trigger_date>.+?)\.",
        r"The (?P<target>.+?) shall (?:cease to have effect|cease to be effective|expire|terminate) on (?P<sunset_date>.+?)\.",
        r"The authority (?:provided by|under) (?P<target>.+?) shall (?:cease to have effect|cease to be effective|expire|terminate) on (?P<sunset_date>.+?)\.",
    ],
    ActionType.TABLE_OF_CONTENTS: [
        r"The table of contents (for|of) this Act is as follows:"
    ],
    ActionType.TABLE_OF_CHAPTERS: [r"The table of chapters for title (?P<title>)"],
    ActionType.INSERT_CHAPTER_AT_END: [
        r"Title (?P<title>\d\d?A?), (?P<document_title>.+), is amended by adding at the end the following new chapter:?"
    ],
    ActionType.TERM_DEFINITION: [
        r"The term \"(?P<term>.+?)\" means (?P<term_def>.+)\.?",
        r"The term (?P<term>.+?) means (?P<term_def>.+)\.?",
    ],
    ActionType.TERM_DEFINITION_SECTION: [
        r"The term (?P<term>.+?) means-",
        r"the term (?P<term>.+?) means-",
        r"the term (?P<term>.+?)-$",
    ],
    ActionType.TERM_DEFINITION_REF: [
        r"The term \"(?P<term>.+?)\" has the meaning given that term in",
        r"The term (?P<term>.+?) has the meaning given that term in",
    ],
    ActionType.DATE: [
        r"(?:(?P<month>(?:Jan|Febr)uary|March|April|May|Ju(?:ne|ly)|August|(?:Septem|Octo|Novem|Decem)ber) (?P<day>\d\d?)\, (?P<year>\d\d\d\d))"
    ],
    ActionType.FINANCIAL: [r"(?P<dollar>\$\s?(\d{1,3}\,?)(\d{3}\,?)*(\.\d\d)?)"],
    ActionType.TRANSFER_FUNDS: [
        r"Notwithstanding any other provision of law, amounts made available to carry out (?P<from_budget>.*) shall be made available to (?P<to_budget>.*) to carry out (?P<target>.*)",
        r"There is appropriated to the (?P<to_budget>.*?), out of any money in the (?P<from_budget>(Treasury)) not otherwise appropriated, (?P<amount>\$[\d,]*) for (?:the )?fiscal year (?P<fiscal_year>\d{4}), to remain available (?P<available>.*)\.",
    ],
    ActionType.RECISSION: [
        r"The (?P<target>unobligated balances of amounts appropriated by (?P<section_ref>section .+? of Public Law .+?)) (?:\((?P<stat_ref>.+?)\) )?are rescinded\.",
        r"(?P<target>The unobligated balances of amounts appropriated by (?P<section_ref>section .+? of Public Law .+?)) (?:\((?P<stat_ref>.+?)\) )?are rescinded\.",
        r"(?P<target>.+?) (?:appropriated by (?P<section_ref>section .+? of Public Law .+?)) (?:\((?P<stat_ref>.+?)\) )?are rescinded\.",
    ],
}

# Matches "Section 1234(" or "paragraph 5(" to extract the section number
SuchCodeRegex = re.compile(r"(Section|paragraph) (?P<section>\d*)\(", re.IGNORECASE)
# Matches parenthesized subsection references like "(a)", "(1)", "(A)(ii)"
SubParts = re.compile(r"\((.*?)\)")
# Detects duplicate path segments in constructed citations (e.g. "/a/a" → "/a")
DupeFinder = re.compile(r"(\/.{1,}\b)\1")


# Pre-compile all regex patterns at module load time for performance.
# Case-insensitive matching since legislative text varies in capitalization.
for action in regex_holder:
    regex_holder[action] = [re.compile(x, flags=re.I) for x in regex_holder[action]]


# Text without any of these words can't match the patterns of the action. Looking for a
# word is much faster than trying the patterns, and most text has none of them.
REQUIRED_WORDS = {
    ActionType.SHORT_TITLE: ["may be cited as"],
    ActionType.PURPOSE: ["the purpose of this act"],
    ActionType.CONGRESS_FINDS: ["congress finds"],
    ActionType.REPLACE_SECTION: ["to read as follows"],
    ActionType.IN_CONTEXT: ["in "],
    ActionType.AMEND_MULTIPLE: ["amended"],
    ActionType.STRIKE_TEXT: ["striking"],
    ActionType.STRIKE_END: ["striking"],
    ActionType.STRIKE_TEXT_MULTIPLE: ["striking"],
    ActionType.STRIKE_INSERT_SECTION: ["striking"],
    ActionType.INSERT_SECTION_AFTER: ["inserting after"],
    ActionType.INSERT_END: ["insert the following", "adding at the end"],
    ActionType.INSERT_TEXT_AFTER: ["inserting"],
    ActionType.INSERT_TEXT_BEFORE: ["inserting before"],
    ActionType.INSERT_TEXT: ["inserting"],
    ActionType.INSERT_TEXT_END: ["adding"],
    ActionType.STRIKE_SECTION_INSERT: ["striking"],
    ActionType.STRIKE_SUBSECTION: ["striking"],
    ActionType.STRIKE_PARAGRAPHS_MULTIPLE: ["striking"],
    ActionType.REDESIGNATE: ["redesignating"],
    ActionType.REPEAL: ["repealed"],
    ActionType.EFFECTIVE_DATE: ["enactment", "effective date", "taxable years", "effect"],
    ActionType.SUNSET: ["shall cease to", "shall expire", "shall terminate"],
    ActionType.TABLE_OF_CONTENTS: ["the table of contents"],
    ActionType.TABLE_OF_CHAPTERS: ["the table of chapters"],
    ActionType.INSERT_CHAPTER_AT_END: ["new chapter"],
    ActionType.TERM_DEFINITION: ["the term "],
    ActionType.TERM_DEFINITION_SECTION: ["the term "],
    ActionType.TERM_DEFINITION_REF: ["the term "],
    ActionType.FINANCIAL: ["$"],
    ActionType.TRANSFER_FUNDS: ["notwithstanding", "there is appropriated"],
    ActionType.RECISSION: ["rescinded"],
}


class Action(TypedDict):
    action_type: ActionType

    # Come from the regex groups
    target: Optional[str]
    within: Optional[str]
    to_remove_text: Optional[str]
    to_replace: Optional[str]
    to_insert_text: Optional[str]
    target_text: Optional[str]
    target_section: Optional[str]
    to_remove_section: Optional[str]
    redesignation: Optional[str]
    effective_date: Optional[str]
    sunset_date: Optional[str]
    trigger_date: Optional[str]
    document_title: Optional[str]
    term: Optional[str]
    term_def: Optional[str]
    month: Optional[str]
    day: Optional[str]
    year: Optional[str]
    dollar: Optional[str]
    from_budget: Optional[str]
    to_budget: Optional[str]
    amount: Optional[str]
    fiscal_year: Optional[str]
    available: Optional[str]
    section: Optional[str]
    section_ref: Optional[str]
    stat_ref: Optional[str]


def determine_action(text: str) -> Dict[ActionType, Action]:
    """
    Parses the input string against all the regexes
    Searches each action's regexes until it finds one
    The order in which the regexes are placed are important, because the most general ones need to be last
    Especially if there is information in the more specific ones that is important for action.

    Args:
        text (str): Input bill clause string

    Returns:
        dict: A dict of the matching action regexes
    """
    actions = {}
    text = unidecode(text).replace("--", "-")

    lower_text = text.lower()

    for action in regex_holder:
        words = REQUIRED_WORDS.get(action)
        if words and not any(x in lower_text for x in words):
            continue
        c = 0
        for reg in regex_holder[action]:
            res = reg.search(text)
            c = c + 1
            if res is not None:
                gg = res.groupdict()
                if action == ActionType.DATE:
                    gg["_full_match"] = res.group(0)
                if action == ActionType.EFFECTIVE_DATE:
                    if gg.get("amount", None) is None and gg.get("unit", None) is None:
                        gg["amount"] = "0"
                        gg["unit"] = "days"
                    try:
                        gg["amount"] = str(int(gg["amount"]))
                    except:
                        if gg["amount"] == "one":
                            gg["amount"] = "1"
                if action == ActionType.INSERT_TEXT_BEFORE:
                    if gg.get("period_at_end", None) is None:
                        gg["period_at_end"] = True
                if action == ActionType.SUNSET:
                    if gg.get("amount", None) is not None:
                        try:
                            gg["amount"] = str(int(gg["amount"]))
                        except:
                            if gg["amount"] == "one":
                                gg["amount"] = "1"
                gg["REGEX"] = c
                gg["action_type"] = action
                actions[action] = gg
                break
            elif action == ActionType.TRANSFER_FUNDS:
                # print("No match for", action, text)
                pass
    return actions


def parse_such_code(text: str, title: str) -> str:
    """
    Sometimes clauses in a bill will reference "such code", which means we've already been given the Chapter
    and all we have to do is attempt to match up the section to that Chapter

    Args:
        text (str): String containing the such code reference
        title (str): Chapter

    Returns:
        str: A usc cite according to the such code logic
    """
    SuchCodeRegex_match = SuchCodeRegex.search(text)
    if SuchCodeRegex_match:
        cite = "/us/usc/t{}/s{}".format(title, SuchCodeRegex_match["section"])
        possibles = SubParts.findall(text)
        if len(possibles) > 0:
            cite += "/" + "/".join(possibles)
        return cite
    return ""


class ActionObject(object):
    def __init__(self, **kwargs):
        self.action_key = kwargs.get("action_key", "")
        self.action = kwargs.get("action", {})
        self.parent_cite = kwargs.get("parent_cite", "")
        self.parsed_cite = kwargs.get("parsed_cite", "")
        self.version_id = kwargs.get("version_id", None)
        self.cited_content = kwargs.get("cited_content", None)
        self.last_title = kwargs.get("last_title", "")
        self.next = kwargs.get("next", None)
        self.legislation_content = kwargs.get("legislation_content", None)
        self.diff_id = None
        # print(kwargs)

    def set_diff_id(self, diff_id):
        self.diff_id = diff_id

    def set_action(self, action):
        # print("set_action")
        # TODO: We need a way to say the cite is fully parsed already
        # print(action)
        self.action = action
        within = action.get("within", None)
        target = action.get("target", None)
        # print(f"{self.parsed_cite=}")
        if self.parsed_cite == "" and (self.last_title != "") and (target is not None):
            # print("Parse such code")
            if within is None or within.lower() == "such code":
                # print("suchcode")
                try:
                    self.parsed_cite = parse_such_code(
                        target, self.last_title.split("/")[-1][1:]
                    )
                except:
                    pass
                # print(self.parsed_cite)
        elif target is not None:
            # print('Add target?')
            if target.split(" ")[-1] not in self.parsed_cite:
                self.parsed_cite = "/".join(
                    [self.parsed_cite] + SubParts.findall(action.get("target", ""))
                )
            # print(f"{self.parsed_cite=}")
        target_section = action.get("target_section", None)

        if target_section is not None and len(self.parsed_cite.split("/")) < 5:
            # print("Add target section", self.parsed_cite.split("/"))
            self.parsed_cite = "/".join(
                [self.parsed_cite] + SubParts.findall(target_section)
            )

        if action.get("to_remove_section", None) is not None:
            found_parts = SubParts.findall(action.get("to_remove_section", ""))
            if not "/".join(found_parts) in self.parsed_cite:
                self.parsed_cite = "/".join([self.parsed_cite] + found_parts)
        found_dupes = DupeFinder.findall(self.parsed_cite)
        if len(found_dupes) > 1:
            log.debug("Found duplicates", found_dupes)
            for dupe in found_dupes[1:]:
                self.parsed_cite = self.parsed_cite.replace(f"{dupe}{dupe}", dupe)
        self.parsed_cite = self.parsed_cite.replace("//", "/")

    def to_dict(self):
        return {
            self.action_key: self.action,
            "parsed_cite": self.parsed_cite,
            "diff_id": self.diff_id,
        }
