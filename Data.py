"""Load the travel-survey trip chains and keep those relevant to the charging model.

A trip chain is one traveler's day, stored as a list of trips. Each trip is a list:

    [traveler info, origin tract, destination tract, start, end, distance, location type]

Times are 15-minute intervals (96 per day) and distances are in miles. After
processing, the dwell time at the destination is appended as an eighth field.
"""
import ast
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent / "Chainlist-new.txt"

INTERVALS_PER_DAY = 96
DAY_START = 12                  # the model day starts at 3 AM (12 intervals after midnight)

STATIONS = ["17-31-770201", "17-31-770202"]   # census tracts with chargers

CHARGING_LOCATION_TYPES = [1, 2, 3, 4]        # home, work, school, transit
HOME = 1

MIN_STATION_VISITS = 2
MAX_TRIP_DISTANCE = 50          # miles
MILES_PER_DWELL_INTERVAL = 10   # range gained per interval of charging (4 kWh at 0.4 kWh/mile)

# Field positions within a trip
ORIGIN, DEST, START, END, DISTANCE, LOC_TYPE, DWELL = 1, 2, 3, 4, 5, 6, 7


def shift_time(t):
    """Convert intervals after midnight to intervals after the start of the model day."""
    t -= DAY_START
    return t + INTERVALS_PER_DAY if t < 0 else t


def merge_trips(chain, skip_stop):
    """Merge each trip into the next one when skip_stop(trip, next_trip) is true."""
    i = 0
    while i < len(chain) - 1:
        trip, next_trip = chain[i], chain[i + 1]
        if skip_stop(trip, next_trip):
            next_trip[ORIGIN] = trip[ORIGIN]
            next_trip[START] = trip[START]
            next_trip[DISTANCE] += trip[DISTANCE]
            chain.pop(i)
        else:
            i += 1


def is_short_stop(trip, next_trip):
    return next_trip[START] - trip[END] < 1


def has_no_charger_type(trip, next_trip):
    return trip[LOC_TYPE] not in CHARGING_LOCATION_TYPES


def clean_chain(chain):
    """Shift times and remove stops that are too short or not suitable for charging."""
    for trip in chain:
        trip[START] = shift_time(trip[START])
        trip[END] = shift_time(trip[END])

    merge_trips(chain, is_short_stop)

    # Every trip must take at least one interval
    for trip in chain:
        if trip[START] == trip[END]:
            trip[END] += 1
            if trip[END] == INTERVALS_PER_DAY:
                trip[END] = 0

    merge_trips(chain, is_short_stop)
    merge_trips(chain, has_no_charger_type)


def is_relevant(chain):
    """Keep chains that end at home, visit the stations often enough and have no long trips."""
    return (
        len(chain) >= 2
        and chain[-1][LOC_TYPE] == HOME
        and sum(trip[DEST] in STATIONS for trip in chain) >= MIN_STATION_VISITS
        and all(trip[DISTANCE] < MAX_TRIP_DISTANCE for trip in chain)
    )


def add_dwell_times(chain):
    """Append the time parked after each trip. The last stop lasts until the first departure."""
    for i, trip in enumerate(chain):
        next_start = int(chain[(i + 1) % len(chain)][START])
        dwell = next_start - int(trip[END])
        trip.append(dwell if dwell >= 0 else dwell + INTERVALS_PER_DAY)


def can_recharge(chain):
    """Check that the time parked at stations is enough to recover the day's driving."""
    station_dwell = sum(trip[DWELL] for trip in chain if trip[DEST] in STATIONS)
    return station_dwell * MILES_PER_DWELL_INTERVAL > sum(trip[DISTANCE] for trip in chain)


def load_chains(path=DATA_FILE):
    """Return the processed trip chains, one per EV."""
    chains = ast.literal_eval(Path(path).read_text())
    for chain in chains:
        clean_chain(chain)

    chains = [chain for chain in chains if is_relevant(chain)]
    for chain in chains:
        add_dwell_times(chain)
    chains = [chain for chain in chains if can_recharge(chain)]

    # Prices do not differ by location type, so all stops use a single type
    for chain in chains:
        for trip in chain:
            trip[LOC_TYPE] = 1
    return chains
