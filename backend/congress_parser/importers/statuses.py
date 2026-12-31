from datetime import date

from congress_parser.importers.bills import download_path
from congress_parser.status_parser import parse_archive
from congress_parser.utils.congresses import congresses_to_import

url_format = "https://www.govinfo.gov/bulkdata/BILLSTATUS/{congress}/{prefix}/BILLSTATUS-{congress}-{prefix}.zip"

if __name__ == "__main__":
    for congress in congresses_to_import(date.today()):
        for prefix in ["hr"]:
            url = url_format.format(**{"congress": congress, "prefix": prefix})
            path = download_path(url, dir_name="statuses")
            if path is None:
                print(f"No statuses for the {congress}th Congress yet")
                continue
            parse_archive(path)

