#!/usr/bin/env python3
# xlrates: a daily copy of official exchange rates, for xl-Calculator when it can't reach the sources itself.
# Copyright (C) 2026 Wesley Hayslip
#
# This program is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software Foundation,
# either version 3 of the License, or (at your option) any later version.
# It is distributed WITHOUT ANY WARRANTY; see <https://www.gnu.org/licenses/>.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Downloads the European Central Bank's, the UN Treasury's and the Bank of Canada's rates, checks them, and
writes them to rates.json in the format xl-Calculator keeps its own downloaded rates in.

    python3 scripts/update_rates.py rates.json           download, check, and write if they changed
    python3 scripts/update_rates.py --check rates.json   only check the file as it is

The European Central Bank's rates are required: if they can't be had, or don't look right, nothing is written
and the script fails, so the file is never replaced by a broken one (and the failed run shows on GitHub). The UN
Treasury's and the Bank of Canada's are kept from the last time if they can't be had today, as xl-Calculator
does. The parsing is xl-Calculator's own (usr/lib/xl-calculator/currency.py), so the file is checked the way
a direct download is."""

import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from fractions import Fraction

ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
UN_URL = "https://treasury.un.org/operationalrates/xsql2XML.php"
BOC_URL = "https://www.bankofcanada.ca/valet/observations/FXTWDCAD/json?recent=1"
USER_AGENT = "xlrates/1.0 (+https://github.com/xlcheese/xlrates)"
MAX_SIZE = 500000                           # bytes; the bank's file is about 2 kB, the UN's about 50 kB
UN_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
CODE_RE = re.compile(r"[A-Z]{3}")
KEEP_DAYS = {"un": 60, "boc": 14}           # how old a source's rates may get before they're dropped, not kept
MAX_CHANGE = Fraction(3, 2)                 # a currency moving more than this in a day against the euro: suspect
BANK_MINIMUM = 25                           # the bank publishes about 30 currencies


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read(MAX_SIZE).decode("utf-8", "replace")


def parse_ecb(text):
    """The bank's XML: (date, {code: units per euro}), with the euro."""
    date = re.search(r'''time=['"](\d{4}-\d{2}-\d{2})['"]''', text)
    pairs = re.findall(r'''currency=['"]([A-Z]{3})['"]\s+rate=['"](\d+(?:\.\d+)?)['"]''', text)
    rates = {code: Fraction(rate) for code, rate in pairs if Fraction(rate) > 0}
    if not date or len(rates) < BANK_MINIMUM or "USD" not in rates or "CAD" not in rates:
        raise ValueError("not the European Central Bank's rates file")
    datetime.strptime(date.group(1), "%Y-%m-%d")
    rates["EUR"] = Fraction(1)
    return date.group(1), rates


def parse_un(text):
    """The UN Treasury's XML: (date, {code: units per US dollar}). The date is the latest any rate took effect."""
    rates, dates = {}, set()
    for entry in re.findall(r"<UN_OPERATIONAL_RATES>(.*?)</UN_OPERATIONAL_RATES>", text, re.S):
        code = re.search(r"<f_curr_code>\s*([A-Z]{3})\s*</f_curr_code>", entry)
        rate = re.search(r"<rate>\s*(\d+(?:\.\d+)?)\s*</rate>", entry)
        date = re.search(r"<eff_date>\s*(\d{1,2}) ([A-Z][a-z]{2}) (\d{4})\s*</eff_date>", entry)
        if not (code and rate and date) or date.group(2) not in UN_MONTHS or Fraction(rate.group(1)) <= 0:
            continue
        rates[code.group(1)] = Fraction(rate.group(1))
        dates.add(f"{date.group(3)}-{UN_MONTHS.index(date.group(2)) + 1:02d}-{int(date.group(1)):02d}")
    if len(rates) < 100:
        raise ValueError("not the UN Treasury's rates file")
    rates.pop("USD", None)
    return max(dates), rates


def parse_boc(text):
    """The Bank of Canada's Taiwan dollar: (date, {"TWD": Canadian dollars per Taiwan dollar})."""
    observation = json.loads(text)["observations"][-1]
    rate = Fraction(observation["FXTWDCAD"]["v"])
    datetime.strptime(observation["d"], "%Y-%m-%d")
    if rate <= 0:
        raise ValueError("not a rate")
    return observation["d"], {"TWD": rate}


def part(date, rates, now):
    return {"date": date, "downloaded": now, "rates": {code: str(rate) for code, rate in sorted(rates.items())}}


def checked_part(data):
    """One source's rates from the file: (date, {code: Fraction}), or None if anything is wrong with them."""
    try:
        rates = {code: Fraction(rate) for code, rate in data["rates"].items()}
        datetime.strptime(data["date"], "%Y-%m-%d")
        float(data["downloaded"])
        if not rates or not all(CODE_RE.fullmatch(code) and rate > 0 for code, rate in rates.items()):
            return None
        return data["date"], rates
    except (ValueError, KeyError, TypeError, AttributeError, ZeroDivisionError):
        return None


def check_file(data):
    """Raises ValueError unless the file is one xl-Calculator would accept: the bank's rates, at least."""
    bank = checked_part(data)
    if bank is None or len(bank[1]) < BANK_MINIMUM or "USD" not in bank[1]:
        raise ValueError("no usable European Central Bank rates")
    for key in ("un", "boc"):
        if key in data and checked_part(data[key]) is None:
            raise ValueError(f"the {key.upper()} rates are damaged")


def check_changes(old, new):
    """Raises ValueError if a currency the bank published both times moved implausibly against the euro."""
    for code, rate in new.items():
        before = old.get(code)
        if before and not (1 / MAX_CHANGE <= rate / before <= MAX_CHANGE):
            raise ValueError(f"{code} moved from {before} to {rate} per euro: not trusted")


def read_json(path):
    try:
        with open(path, encoding="utf-8") as source:
            data = json.load(source)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_json(path, data):
    """Writes through a temporary file, so the file is never left half written."""
    temporary = path + ".new"
    with open(temporary, "w", encoding="utf-8") as target:
        json.dump(data, target, indent=1, sort_keys=True)
        target.write("\n")
    os.replace(temporary, path)


def same_rates(a, b):
    """Whether two files hold the same rates and dates (the download times aside)."""
    def strip(data):
        return {key: ({k: v for k, v in value.items() if k != "downloaded"} if isinstance(value, dict) else value)
                for key, value in data.items() if key not in ("downloaded", "generated")}
    return strip(a) == strip(b)


def update(path):
    now = time.time()
    previous = read_json(path)
    date, rates = parse_ecb(fetch(ECB_URL))          # required: fails the run, and changes nothing, if it can't
    old_bank = checked_part(previous)
    if old_bank is not None:
        check_changes(old_bank[1], rates)
    data = part(date, rates, now)
    for key, url, parse in (("un", UN_URL, parse_un), ("boc", BOC_URL, parse_boc)):
        try:
            data[key] = part(*parse(fetch(url)), now)
        except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
            print(f"Couldn't download the {key.upper()} rates, keeping the last ones if recent enough: {error}")
            kept = previous.get(key)
            if isinstance(kept, dict) and checked_part(kept) is not None \
                    and now - float(kept.get("downloaded", 0)) < KEEP_DAYS[key] * 86400:
                data[key] = kept
    data["generated"] = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    check_file(data)
    if previous and same_rates(previous, data):
        print(f"No new rates (European Central Bank {date}): rates.json left as it is")
        return
    write_json(path, data)
    print(f"Wrote {path}: European Central Bank {date}, {len(rates)} currencies; "
          + ", ".join(f"{key.upper()} {data[key]['date']}, {len(data[key]['rates'])}" for key in ("un", "boc")
                      if key in data))


def main(arguments):
    if len(arguments) == 2 and arguments[0] == "--check":
        check_file(read_json(arguments[1]))
        print(f"{arguments[1]}: OK")
    elif len(arguments) == 1:
        update(arguments[0])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError) as error:
        sys.exit(f"Failed: {error}")
