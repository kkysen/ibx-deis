"""Bus stops near the IBX: `python -m ibx_deis.sources.bus_stops` writes `data/bus-stops.csv`.

They come from the MTA's dataset of bus stops,
which changes with every new schedule, so the build reads what was written here instead.
"""

import csv
import json
from pathlib import Path
from typing import TypedDict
from urllib.parse import urlencode
from urllib.request import urlopen

URL = "https://data.ny.gov/resource/2ucp-7wg5.json"  # MTA Bus Stops
OUT = Path(__file__).resolve().parent.parent.parent / "data" / "bus-stops.csv"
AROUND = "latitude between 40.60 and 40.76 and longitude between -74.04 and -73.86"
PLACES = 5  # digits after the point: about 3 feet
MOST = 50_000  # how many the dataset gives at once


class Row(TypedDict):
    route_id: str
    latitude: str
    longitude: str


def main() -> None:
    query = {
        "$select": "route_id, latitude, longitude",
        "$where": f"in_effect = 'true' and revenue_stop = '1' and {AROUND}",
        "$limit": str(MOST),
    }
    with urlopen(f"{URL}?{urlencode(query)}", timeout=60) as found:
        rows: list[Row] = json.load(found)
    if len(rows) == MOST:
        raise ValueError("there are more stops than the dataset gives at once")
    stops = {
        (
            row["route_id"],
            f"{float(row['latitude']):.{PLACES}f}",
            f"{float(row['longitude']):.{PLACES}f}",
        )
        for row in rows
    }
    with OUT.open("w", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(("route", "latitude", "longitude"))
        writer.writerows(sorted(stops))


if __name__ == "__main__":
    main()
