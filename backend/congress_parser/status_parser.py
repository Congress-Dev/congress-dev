"""
Bill status XML parser.

Reads what happened to a bill from govinfo's bill status files, which have another schema
than the text of the bill: actions, committees, policy area, subjects, titles, summaries
and related bills. The amendments in them are read by importers/amendments.py.

Status XML structure (simplified):
    <billStatus>
        <bill>
            <number>1234</number>
            <updateDate>2025-02-01T12:00:00Z</updateDate>
            <type>HR</type>
            <congress>118</congress>
            <committees>  (<billCommittees> in older files)
                <item>
                    <systemCode>hsju00</systemCode>
                    <name>Judiciary Committee</name>
                    <chamber>House</chamber>
                    <activities><item><name>Referred To</name><date>...</date></item></activities>
                    <subcommittees><item>...</item></subcommittees>
                </item>
            </committees>
            <relatedBills>
                <item>
                    <title>...</title><congress>118</congress>
                    <number>5</number><type>S</type>
                    <relationshipDetails>
                        <item><type>Identical bill</type><identifiedBy>CRS</identifiedBy></item>
                    </relationshipDetails>
                </item>
            </relatedBills>
            <actions><item>...</item></actions>
            <subjects><legislativeSubjects><item><name>...</name></item></legislativeSubjects></subjects>
            <policyArea><name>Law</name></policyArea>
            <summaries><summary><versionCode>00</versionCode>...</summary></summaries>
            <titles><item><titleType>...</titleType><title>...</title></item></titles>
        </bill>
    </billStatus>
"""

import logging
from datetime import date, datetime
from typing import Dict, List, Optional
from zipfile import ZipFile

from dateutil.parser import parse
from lxml import etree
from lxml.etree import Element

from congress_db.models import (
    Congress,
    Legislation,
    LegislationAction,
    LegislationChamber,
    LegislationCommittee,
    LegislationCommitteeAssociation,
    LegislationCRSSummary,
    LegislationRelatedBill,
    LegislationTitle,
    LegislativePolicyArea,
    LegislativePolicyAreaAssociation,
    LegislativeSubject,
    LegislativeSubjectAssociation,
)
from congress_parser.importers.amendments import BILL_TYPES

logger = logging.getLogger(__name__)


def _nested_dict(element: Element):
    """
    Recursively converts an XML element tree to a nested Python dictionary.
    Leaf elements (no children) map tag→text; branch elements map tag→nested dict.
    This is preferred over repeated XPath queries when the full structure is needed,
    e.g. for storing the raw action dict in the database for deduplication.
    """
    return {e.tag: e.text if len(e) == 0 else _nested_dict(e) for e in element}


def _date(value: Optional[str]) -> Optional[date]:
    return date.fromisoformat(value[:10]) if value else None


def _time(value: Optional[str]) -> Optional[datetime]:
    return parse(value).replace(tzinfo=None) if value else None


def save_actions(bill: Element, legislation: Legislation, session) -> None:
    """Adds the actions we don't have. Those of amendments are elsewhere in the file."""
    existing = [
        raw
        for (raw,) in session.query(LegislationAction.raw).filter(
            LegislationAction.legislation_id == legislation.legislation_id
        )
    ]
    for item in bill.findall("actions/item"):
        action = _nested_dict(item)
        if action in existing:
            continue
        source = action.get("sourceSystem") or {}
        session.add(
            LegislationAction(
                legislation_id=legislation.legislation_id,
                action_date=_date(action.get("actionDate")),
                text=action.get("text"),
                action_type=action.get("type"),
                action_code=action.get("actionCode"),
                source_code=source.get("code"),
                source_name=source.get("name"),
                raw=action,
            )
        )


def find_committee(
    system_code: str,
    chamber: LegislationChamber,
    congress_id: int,
    parent: Optional[LegislationCommittee],
    session,
) -> Optional[LegislationCommittee]:
    """
    The committee of this Congress with a code like "hsju00", or "hsju01" for a
    subcommittee. Those of importers/committees.py only have the parts of it, "HSJU" and
    "01", until they are found here.
    """
    committees = session.query(LegislationCommittee).filter(
        LegislationCommittee.chamber == chamber,
        LegislationCommittee.congress_id == congress_id,
    )
    found = committees.filter(LegislationCommittee.system_code == system_code).first()
    if found is not None:
        return found
    if parent is None:
        committees = committees.filter(
            LegislationCommittee.parent_id.is_(None),
            LegislationCommittee.thomas_id == system_code[:4].upper(),
        )
    else:
        committees = committees.filter(
            LegislationCommittee.parent_id == parent.legislation_committee_id,
            LegislationCommittee.thomas_id == system_code[4:],
        )
    return committees.filter(LegislationCommittee.system_code.is_(None)).first()


def save_committee(
    item: Element,
    chamber: LegislationChamber,
    legislation: Legislation,
    session,
    parent: Optional[LegislationCommittee] = None,
) -> None:
    """Links the bill to a committee, and to its subcommittees"""
    system_code = item.findtext("systemCode")
    committee = find_committee(
        system_code, chamber, legislation.congress_id, parent, session
    )
    if committee is None:
        committee = LegislationCommittee(
            name=item.findtext("name"),
            chamber=chamber,
            congress_id=legislation.congress_id,
            parent_id=parent.legislation_committee_id if parent else None,
        )
        session.add(committee)
    committee.system_code = system_code
    committee.committee_type = item.findtext("type") or committee.committee_type
    session.flush()

    # A bill can be referred to the same committee more than once
    dates: Dict[str, List[datetime]] = {}
    for activity in item.findall("activities/item"):
        when = _time(activity.findtext("date"))
        if when is not None:
            name = (activity.findtext("name") or "").lower()
            dates.setdefault(name, []).append(when)

    link = (
        session.query(LegislationCommitteeAssociation)
        .filter(
            LegislationCommitteeAssociation.legislation_committee_id
            == committee.legislation_committee_id,
            LegislationCommitteeAssociation.legislation_id
            == legislation.legislation_id,
        )
        .first()
    )
    if link is None:
        link = LegislationCommitteeAssociation(
            legislation_committee_id=committee.legislation_committee_id,
            legislation_id=legislation.legislation_id,
            congress_id=legislation.congress_id,
        )
        session.add(link)
    link.referred_date = min(dates.get("referred to", []), default=None)
    link.discharge_date = max(dates.get("discharged from", []), default=None)

    for subcommittee in item.findall("subcommittees/item"):
        save_committee(subcommittee, chamber, legislation, session, committee)


def save_committees(bill: Element, legislation: Legislation, session) -> None:
    for item in bill.xpath(
        "committees/item | committees/billCommittees/item | billCommittees/item"
    ):
        try:
            chamber = LegislationChamber(item.findtext("chamber"))
        except ValueError:
            # Joint committees, which don't have a chamber here
            continue
        save_committee(item, chamber, legislation, session)


def save_subject(name: str, legislation: Legislation, session) -> None:
    subject = session.query(LegislativeSubject).filter_by(subject=name).first()
    if subject is None:
        subject = LegislativeSubject(subject=name, congress_id=legislation.congress_id)
        session.add(subject)
        session.flush()
    link = {
        "legislation_id": legislation.legislation_id,
        "legislative_subject_id": subject.legislative_subject_id,
    }
    if session.query(LegislativeSubjectAssociation).filter_by(**link).first() is None:
        session.add(LegislativeSubjectAssociation(**link))


def save_policy_area(name: str, legislation: Legislation, session) -> None:
    area = session.query(LegislativePolicyArea).filter_by(name=name).first()
    if area is None:
        area = LegislativePolicyArea(name=name, congress_id=legislation.congress_id)
        session.add(area)
        session.flush()
    link = {
        "legislation_id": legislation.legislation_id,
        "legislative_policy_area_id": area.legislative_policy_area_id,
    }
    links = session.query(LegislativePolicyAreaAssociation)
    if links.filter_by(**link).first() is None:
        session.add(LegislativePolicyAreaAssociation(**link))


def parse_titles(bill: Element) -> List[dict]:
    titles = [
        {
            "title": item.findtext("title"),
            "title_type": item.findtext("titleType"),
            "chamber": item.findtext("chamberName"),
            "version_code": item.findtext("billTextVersionCode"),
        }
        for item in bill.findall("titles/item")
    ]
    return [x for x in titles if x["title"]]


def parse_summaries(bill: Element) -> List[dict]:
    summaries = [
        {
            "version_code": item.findtext("versionCode"),
            "action_date": _date(item.findtext("actionDate")),
            "action_description": item.findtext("actionDesc"),
            # Some files have it inside of another element
            "text": (item.findtext(".//text") or "").strip(),
        }
        for item in bill.xpath("summaries//*[versionCode]")
    ]
    return [x for x in summaries if x["text"]]


def parse_related_bills(bill: Element) -> List[dict]:
    related = {}
    for item in bill.findall("relatedBills/item"):
        key = (
            int(item.findtext("congress")),
            item.findtext("type").upper(),
            int(item.findtext("number")),
        )
        row = related.setdefault(
            key,
            {
                "congress": key[0],
                "bill_type": key[1],
                "bill_number": key[2],
                "title": item.findtext("title"),
                "relationships": [],
            },
        )
        row["relationships"] += [
            {"type": x.findtext("type"), "identified_by": x.findtext("identifiedBy")}
            for x in item.findall("relationshipDetails/item")
        ]
    return list(related.values())


def parse_status(document: bytes, session, replace: bool = False) -> bool:
    """
    Stores what a bill status file says about a bill. Returns False if there was nothing
    to do, because we don't have the bill or the file is the same as last time.
    """
    bill = etree.fromstring(document).find("bill")
    chamber, legislation_type = BILL_TYPES[
        (bill.findtext("type") or bill.findtext("billType")).upper()
    ]
    legislation: Optional[Legislation] = (
        session.query(Legislation)
        .join(Congress, Congress.congress_id == Legislation.congress_id)
        .filter(
            Congress.session_number == int(bill.findtext("congress")),
            Legislation.chamber == chamber,
            Legislation.legislation_type == legislation_type,
            Legislation.number == int(bill.findtext("number")),
        )
        .first()
    )
    if legislation is None:
        return False
    updated_at = _time(bill.findtext("updateDate"))
    if updated_at and legislation.status_updated_at == updated_at and not replace:
        return False

    save_actions(bill, legislation, session)
    save_committees(bill, legislation, session)
    for name in {x for x in bill.xpath(".//policyArea/name/text()")}:
        save_policy_area(name, legislation, session)
    for name in {x for x in bill.xpath(".//legislativeSubjects/item/name/text()")}:
        save_subject(name, legislation, session)
    for model, rows in [
        (LegislationTitle, parse_titles(bill)),
        (LegislationCRSSummary, parse_summaries(bill)),
        (LegislationRelatedBill, parse_related_bills(bill)),
    ]:
        session.query(model).filter(
            model.legislation_id == legislation.legislation_id
        ).delete(synchronize_session=False)
        session.add_all(
            model(legislation_id=legislation.legislation_id, **x) for x in rows
        )
    legislation.status_updated_at = updated_at
    return True


def link_related_bills(session) -> int:
    """Links related bills to those we have, which may have been imported after them"""
    linked = 0
    for name, (chamber, legislation_type) in BILL_TYPES.items():
        found = (
            session.query(LegislationRelatedBill, Legislation.legislation_id)
            .join(
                Congress, Congress.session_number == LegislationRelatedBill.congress
            )
            .join(
                Legislation,
                (Legislation.congress_id == Congress.congress_id)
                & (Legislation.number == LegislationRelatedBill.bill_number),
            )
            .filter(
                LegislationRelatedBill.related_legislation_id.is_(None),
                LegislationRelatedBill.bill_type == name,
                Legislation.chamber == chamber,
                Legislation.legislation_type == legislation_type,
            )
            .all()
        )
        for related, legislation_id in found:
            related.related_legislation_id = legislation_id
        linked += len(found)
    return linked


def parse_archive(f_path: str, session, replace: bool = False) -> Dict[str, int]:
    """Imports every file of an archive, one transaction per bill"""
    counts = {"files": 0, "saved": 0, "failed": 0}
    with ZipFile(f_path) as archive:
        for name in archive.namelist():
            counts["files"] += 1
            try:
                counts["saved"] += parse_status(archive.read(name), session, replace)
                session.commit()
            except Exception:
                logger.exception(f"Error importing {name}")
                session.rollback()
                counts["failed"] += 1
    return counts
