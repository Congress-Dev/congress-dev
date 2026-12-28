"""
Congressional Record import, on a cut down copy of govinfo's package format.
"""

import io
import os
import subprocess
import sys
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from congress_db.models import CRECGranule, CRECSection, CRECSpeech
from congress_parser.importers import congressional_record
from congress_parser.importers.congressional_record import (
    congress_for,
    import_package,
)
from congress_parser.importers.crec_text import (
    clean_text,
    match_member,
    parse_mods,
    speaker_label,
    split_speeches,
)
from congress_parser.utils.cite_parser import extract_bill_references

MODS = """<mods xmlns="http://www.loc.gov/mods/v3">
  <relatedItem type="constituent">
    <titleInfo><title>CONGRESSIONAL RECORD</title></titleInfo>
    <extension>
      <granuleClass>HOUSE</granuleClass>
      <accessId>CREC-2025-01-06-pt1-PgH-FrontMatter</accessId>
      <subGranuleClass>FRONTMATTER</subGranuleClass>
    </extension>
  </relatedItem>
  <relatedItem type="constituent">
    <titleInfo><title>COUNTING ELECTORAL VOTES</title></titleInfo>
    <part><extent unit="pages"><start>H45</start><end>H48</end></extent></part>
    <extension>
      <granuleClass>HOUSE</granuleClass>
      <accessId>CREC-2025-01-06-pt1-PgH45</accessId>
      <congMember bioGuideId="S001213" role="SPEAKING">
        <name type="parsed">Mr. STEIL</name>
        <name type="authority-fnf">Bryan Steil</name>
      </congMember>
    </extension>
  </relatedItem>
</mods>"""

DOCUMENT = """<html>
<head>
<title>Congressional Record, Volume 171 Issue 2</title>
</head>
<body><pre>
[Congressional Record Volume 171, Number 2 (Monday, January 6, 2025)]
[House]
[Pages H45-H48]
From the Congressional Record Online through the Government Publishing Office [<a href="https://www.gpo.gov">www.gpo.gov</a>]




 COUNTING ELECTORAL VOTES--JOINT SESSION OF THE HOUSE AND SENATE HELD
      PURSUANT TO SENATE CONCURRENT RESOLUTION 2

  At 12:56 p.m., the Speaker of the House occupying
the chair on her

[[Page H46]]

left.

                              {time}  1300

  The VICE PRESIDENT. Without objection, the tellers will dispense with
reading H.R. 210.
  There was no objection.
  Mr. STEIL. Madam President, the certificate of the State of Alaska
seems to be regular.
  It was signed.
  Senator FISCHER. Madam President, I agree.

                          ____________________


</pre></body>
</html>"""


def package():
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("CREC-2025-01-06/mods.xml", MODS)
        z.writestr("CREC-2025-01-06/html/CREC-2025-01-06-pt1-PgH45.htm", DOCUMENT)
    return archive.getvalue()


def test_index_gives_section_pages_and_speakers_without_front_matter():
    (entry,) = parse_mods(MODS.encode())
    assert entry["section"] == "House"
    assert (entry["page_start"], entry["page_end"]) == ("H45", "H48")
    assert entry["members"] == [{"bioguide_id": "S001213", "names": ["Mr. STEIL"]}]


def test_text_loses_page_furniture():
    text = clean_text(DOCUMENT)
    assert text.startswith("  At 12:56 p.m.")
    for furniture in ("[[Page", "{time}", "____", "gpo.gov", "COUNTING"):
        assert furniture not in text


def test_speeches_are_split_and_unwrapped():
    speeches = split_speeches(clean_text(DOCUMENT), "House")
    assert [s["speaker_raw"] for s in speeches] == [
        None,
        "The VICE PRESIDENT",
        None,
        "Mr. STEIL",
        "Senator FISCHER",
    ]
    assert speeches[0]["content_text"] == (
        "At 12:56 p.m., the Speaker of the House occupying the chair on her left."
    )
    assert speeches[3]["content_text"] == (
        "Mr. STEIL. Madam President, the certificate of the State of Alaska "
        "seems to be regular.\n\nIt was signed."
    )


def test_speaker_labels():
    assert speaker_label("Mr. SMITH of New Jersey. I rise.") == (
        "Mr. SMITH of New Jersey"
    )
    assert speaker_label("Mrs. McCLAIN (during the reading). I ask.") == "Mrs. McCLAIN"
    assert speaker_label("Ms. JACKSON LEE. I rise.") == "Ms. JACKSON LEE"
    assert speaker_label("The SPEAKER pro tempore (Mr. TIFFANY). The Chair.") == (
        "The SPEAKER pro tempore"
    )
    assert speaker_label("Mr. President, we are ready.") is None
    assert speaker_label("Dr. Smith testified.") is None


def test_member_is_not_guessed_between_two_of_the_same_surname():
    members = [
        {"bioguide_id": "A", "names": ["Mr. SCOTT of Virginia"]},
        {"bioguide_id": "B", "names": ["Mr. SCOTT of Georgia"]},
    ]
    assert match_member("Mr. SCOTT of Georgia", members, members) == "B"
    assert match_member("Mr. SCOTT", members, members) is None


def test_bill_references_start_at_a_word():
    refs = extract_bill_references("In 4 years 5 bills passed: S. 5 and H.R. 29.")
    assert [(r["chamber"], r["number"]) for r in refs] == [
        ("Senate", 5),
        ("House", 29),
    ]


def test_import_package_builds_rows():
    session = MagicMock()
    session.query.return_value.filter.return_value.__iter__.return_value = iter(
        [("S001213",)]
    )
    session.query.return_value.filter.return_value.all.return_value = []
    session.query.return_value.filter.return_value.first.return_value = None

    assert import_package(package(), date(2025, 1, 6), session, 1) == 1

    added = [call.args[0] for call in session.add.call_args_list]
    (granule,) = [row for row in added if isinstance(row, CRECGranule)]
    assert granule.section == CRECSection.House
    speeches = [row for row in added if isinstance(row, CRECSpeech)]
    assert [s.legislator_bioguide_id for s in speeches] == [
        None,
        None,
        None,
        "S001213",
        None,
    ]
    session.commit.assert_not_called()


def test_new_congress_starts_on_january_third():
    assert congress_for(date(2025, 1, 2)) == 118
    assert congress_for(date(2025, 1, 3)) == 119


def test_every_day_runs_and_failures_are_reported():
    seen = []

    def fake_import(day, session, replace):
        seen.append(day)
        if day == date(2025, 1, 7):
            raise ValueError("boom")

    with patch.object(congressional_record, "Session") as sessions, patch.object(
        congressional_record, "import_daily_record", fake_import
    ):
        failed = congressional_record.run_import(
            date(2025, 1, 6), date(2025, 1, 8), workers=1
        )

    assert seen == [date(2025, 1, 6), date(2025, 1, 7), date(2025, 1, 8)]
    assert failed == [date(2025, 1, 7)]
    # Each day hands its connection back
    assert sessions.remove.call_count == 3


def test_run_without_a_start_fills_the_whole_congress():
    seen = []
    with patch.object(congressional_record, "Session"), patch.object(
        congressional_record,
        "import_daily_record",
        lambda day, session, replace: seen.append(day),
    ):
        congressional_record.run_import(end_date=date.today(), workers=1)

    assert seen[0] == congressional_record.get_congress_start_date(
        congress_for(date.today())
    )
    assert seen[-1] == date.today()


def test_command_line_can_start_worker_processes():
    # Nothing listens on port 1, so each day fails, but only once it has reached
    # a worker process
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "congress_parser.importers.congressional_record",
            "--start=2025-01-06",
            "--end=2025-01-07",
            "--workers=2",
        ],
        cwd=Path(__file__).parents[2],
        env={**os.environ, "db_host": "127.0.0.1:1"},
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert "PicklingError" not in result.stderr
    assert "2 days failed: 2025-01-06, 2025-01-07" in result.stderr
    assert result.returncode == 1
