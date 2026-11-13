"""The normalized inspection ID: one human-readable identifier per inspected tower.

    {TOWER_IDENTIFIER}-{VOLTAGE_CAPACITY}-{SITE_NAME}-{REGION}

for example `TOWER_2-400KV-SITE_B-KAMALANGA`. The same ID names the inspection in the
database, its folder under the local input directory and its Temporal workflow.

Tower, voltage and site are read from the dataset folder's name, which is how the
datasets are named at the source: `400KV_Tower_2_Site_B`. The region is the folder the
dataset is stored in. Nothing is abbreviated or made up: a name that does not carry all
the parts is rejected.
"""

import re

# <voltage>_Tower_<identifier>_Site_<name>, as in 400KV_Tower_2_Site_B.
DATASET_NAME = re.compile(
    r"(?P<voltage>.+?)[_ ]+(?P<tower>Tower[_ ]+.+?)[_ ]+(?P<site>Site[_ ]+.+)", re.IGNORECASE)
VOLTAGE = re.compile(r"(\d+(?:\.\d+)?)KV")


def parse_dataset_name(name):
    """The tower identifier, voltage capacity and site name a dataset folder is named with."""
    match = DATASET_NAME.fullmatch(name.strip())
    if match is None:
        raise ValueError(
            f"dataset folder name {name!r} does not identify a voltage, tower and site; "
            "expected <voltage>_Tower_<identifier>_Site_<name>, such as 400KV_Tower_2_Site_B")
    return match["tower"], match["voltage"], match["site"]


def _component(value, label):
    """One part of the ID: upper case, with anything but letters and digits as underscores."""
    text = re.sub(r"[^A-Z0-9]+", "_", (value or "").strip().upper()).strip("_")
    if not text:
        raise ValueError(f"the inspection ID needs a {label}, and none was given")
    return text


def normalize_inspection_id(tower, voltage, site, region):
    """Build the normalized inspection ID from its four parts.

    The voltage is written as a number followed by KV, whatever its case or spacing was
    (`400 kv`, `400_KV`). A voltage without the unit is rejected rather than assumed to be
    in kilovolts.
    """
    voltage_text = re.sub(r"[\s_]+", "", (voltage or "").upper())
    if VOLTAGE.fullmatch(voltage_text) is None:
        raise ValueError(f"voltage capacity {voltage!r} is not a kV value such as 400KV")
    return "-".join([_component(tower, "tower identifier"), voltage_text,
                     _component(site, "site name"), _component(region, "region")])
