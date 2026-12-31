import requests
from datetime import date
from typing import List, Set
import logging
import zipfile
import json
import io
import json

from congress_db.session import Session
from congress_db.models import Legislator
from congress_parser.bioguide.types import BioGuideMember
from congress_parser.utils.congresses import congress_for

BULK_BIOGUIDE_URL = "https://bioguide.congress.gov/bioguide/data/BioguideProfiles.zip"
SENATE_LIST_URL = "https://www.senate.gov/legislative/LIS_MEMBER/cvc_member_data.xml"


def congresses_of_terms(terms: List[dict], current_congress: int) -> List[int]:
    """
    The congresses in which somebody served, from the terms in legislators-*.json.
    A term of a senator covers three of them, but only those up to the current one count.
    """
    congresses = set()
    for term in terms:
        start_year = int(term["start"][:4])
        end_year = int(term["end"][:4])
        if term["end"][5:] <= "01-03":
            # The term ended when the next congress began
            end_year -= 1
        first = (start_year - 1789) // 2 + 1
        last = (end_year - 1789) // 2 + 1
        congresses.update(range(first, min(last, current_congress) + 1))
    return sorted(congresses)


class BioGuideImporter:
    def __init__(
        self, bulk_bioguide_url=BULK_BIOGUIDE_URL, senate_list_url=SENATE_LIST_URL
    ):
        self.bulk_bioguide_url = bulk_bioguide_url
        self.senate_list_url = senate_list_url
        self.session = Session()

    def _download_zip(self) -> zipfile.ZipFile:
        logging.debug("Starting download of bulk bioguide data")
        r = requests.get(self.bulk_bioguide_url)
        logging.debug(
            "Finished download of bulk bioguide data",
            extra={"headers": r.headers, "status_code": r.status_code},
        )
        z = zipfile.ZipFile(io.BytesIO(r.content))
        return z

    def run_import(self) -> List[BioGuideMember]:
        items = []
        # with self._download_zip() as z:
        with zipfile.ZipFile('./.sources/BioguideProfiles.zip', 'r') as z:
            names = z.namelist()
            logging.debug(
                f"Found {len(names)} files in zip", extra={"name_count": len(names)}
            )
            for filename in names:
                with z.open(filename) as f:
                    jdata = json.load(f)
                    if jdata.get('data') is None:
                        legis = BioGuideMember(**jdata)
                    else:
                        legis = BioGuideMember(**jdata.get('data'))
                    items.append(legis)

        return items

    def run_metadata(self):
        member_lis_lookup = {}

        with open('./.sources/legislators-current.json', 'r') as f:
            for legislator in json.load(f):
                if legislator['id'].get('lis') is not None:
                    member_lis_lookup[legislator['id'].get('bioguide')] = legislator['id'].get('lis')

        with open('./.sources/legislators-historical.json', 'r') as f:
            for legislator in json.load(f):
                if legislator['id'].get('lis') is not None:
                    member_lis_lookup[legislator['id'].get('bioguide')] = legislator['id'].get('lis')

        return member_lis_lookup

    def run_socials(self):
        member_social_lookup = {}

        with open('./.sources/legislators-social.json', 'r') as f:
            for legislator in json.load(f):
                if legislator['id'].get('bioguide') is not None:
                    member_social_lookup[legislator['id'].get('bioguide')] = legislator['social']

        return member_social_lookup

    def run_recent_members(self) -> List[dict]:
        """
        Members of the current congress from legislators-*.json, as values for Legislator.
        These files are kept up to date, unlike the profiles, and include the delegates.
        """
        current_congress = congress_for(date.today())
        members = []
        for name in ['legislators-current.json', 'legislators-historical.json']:
            with open(f'./.sources/{name}', 'r') as f:
                members += json.load(f)

        records = []
        for member in members:
            congress_id = congresses_of_terms(member['terms'], current_congress)
            if current_congress not in congress_id:
                continue
            term = member['terms'][-1]
            record = {
                'bioguide_id': member['id']['bioguide'],
                'lis_id': member['id'].get('lis'),
                'first_name': member['name'].get('nickname') or member['name']['first'],
                'middle_name': member['name'].get('middle'),
                'last_name': member['name']['last'],
                'party': term.get('party'),
                'state': term['state'],
                'job': 'Senator' if term['type'] == 'sen' else 'Representative',
                'congress_id': congress_id,
            }
            records.append({key: value for key, value in record.items() if value})
        return records

    def add_recent_members(self, imported: Set[str], social_lookup: dict) -> None:
        """
        Adds or updates the current members that the profiles don't have
        """
        added = 0
        for record in self.run_recent_members():
            bioguide_id = record['bioguide_id']
            if bioguide_id in imported:
                continue
            socials = social_lookup.get(bioguide_id) or {}
            for key in ['twitter', 'facebook', 'youtube', 'instagram']:
                if socials.get(key):
                    record[key] = socials[key]
            existing = (
                self.session.query(Legislator)
                .filter(Legislator.bioguide_id == bioguide_id)
                .first()
            )
            if existing is None:
                self.session.add(Legislator(**record))
                added += 1
            else:
                for key, value in record.items():
                    setattr(existing, key, value)
        self.session.commit()
        print(f"Added {added} current members that have no profile")

    def download_to_database(self) -> None:
        legislators = self.run_import()
        lis_lookup = self.run_metadata()
        social_lookup = self.run_socials()

        db_items = []
        imported = set()
        with self.session.begin():
            for legislator in legislators:
                try:
                    # TODO: Make this look nicer, but not everybody has a party
                    # TODO: If we're modeling this for real, we'd want to have a table for the jobs
                    # TODO: What can I do to extract the image url?
                    party = legislator.jobPositions[-1].congressAffiliation.partyAffiliation[0].party.name
                except:
                    party = None

                try:
                    state = legislator.jobPositions[-1].congressAffiliation.represents.regionCode
                except:
                    state = None

                try:
                    job = legislator.jobPositions[-1].job.name
                except:
                    job = None

                if job is not None:
                    if job != 'Senator' and job != 'Representative':
                        continue

                try:
                    congress_id = []
                    for jobPosition in legislator.jobPositions:
                        congress_id.append(jobPosition.congressAffiliation.congress.congressNumber)
                except:
                    congress_id = []

                try:
                    image_url = "https://bioguide.congress.gov/photo/"
                    image_url += legislator.asset[-1]['contentUrl'].split("/")[-1]
                    image_source = legislator.asset[-1]['creditLine']
                except:
                    image_url = None
                    image_source = None

                try:
                    socials = social_lookup[ legislator.usCongressBioId]

                    if socials is not None:
                        twitter = socials.get('twitter', None)
                        facebook = socials.get('facebook', None)
                        youtube = socials.get('youtube', None)
                        instagram = socials.get('instagram', None)
                except:
                    twitter = None
                    facebook = None
                    youtube = None
                    instagram = None

                imported.add(legislator.usCongressBioId)
                record_data = {}

                if lis_lookup.get(legislator.usCongressBioId, None):
                    record_data['lis_id'] = lis_lookup.get(legislator.usCongressBioId, None)
                if legislator.usCongressBioId:
                    record_data['bioguide_id'] = legislator.usCongressBioId
                if legislator.nickName or legislator.unaccentedGivenName or legislator.givenName:
                    record_data['first_name'] = legislator.nickName or legislator.unaccentedGivenName or legislator.givenName
                if legislator.unaccentedFamilyName or legislator.familyName:
                    record_data['last_name'] = legislator.unaccentedFamilyName or legislator.familyName
                if legislator.unaccentedMiddleName or legislator.middleName:
                    record_data['middle_name'] = legislator.unaccentedMiddleName or legislator.middleName
                if party:
                    record_data['party'] = party
                if state:
                    record_data['state'] = state
                if job:
                    record_data['job'] = job
                if congress_id:
                    record_data['congress_id'] = congress_id
                if image_url:
                    record_data['image_url'] = image_url
                if image_source:
                    record_data['image_source'] = image_source
                if legislator.profileText:
                    record_data['profile'] = legislator.profileText
                if twitter:
                    record_data['twitter'] = twitter
                if facebook:
                    record_data['facebook'] = facebook
                if youtube:
                    record_data['youtube'] = youtube
                if instagram:
                    record_data['instagram'] = instagram

                existing_record = self.session.query(Legislator).filter(Legislator.bioguide_id == legislator.usCongressBioId).first()
                if existing_record is None:
                    new_legislator = Legislator(**record_data)
                    db_items.append(new_legislator)
                else:
                    for key, value in record_data.items():
                        setattr(existing_record, key, value)

            self.session.add_all(db_items)
            self.session.commit()
        self.add_recent_members(imported, social_lookup)
        logging.debug("Finished adding legislators to database")
