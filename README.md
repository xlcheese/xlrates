# xlrates

A daily copy of official exchange rates, for [xl-Calculator](https://github.com/xlcheese/xlcalculator)'s
Currency Converter.

xl-Calculator downloads its rates straight from the official sources. Only when it can't reach them (some
networks block one of the sites) does it fall back to this copy, `rates.json`. Nothing here changes the rates:
they're the sources' own figures, checked and put together in the format xl-Calculator keeps its downloaded
rates in.

## Sources

| Source | What it gives | How often |
|---|---|---|
| [European Central Bank](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html) | euro reference rates, about 30 currencies | working days |
| [UN Treasury](https://treasury.un.org/operationalrates/OperationalRates.php) | UN operational rates of exchange, about 150 currencies, in US dollars | once or twice a month |
| [Bank of Canada](https://www.bankofcanada.ca/rates/exchange/) | the New Taiwan dollar, in Canadian dollars | working days |

The rates belong to their sources, which allow them to be reused with the source named. They are for
information only, as the sources themselves say: not for transactions.

## How it's updated

A GitHub Action (`.github/workflows/update-rates.yml`) runs `scripts/update_rates.py` once a day, after the
European Central Bank publishes. It commits `rates.json` only when the rates have changed, so there's a new
commit on working days.

The script never replaces the file with a doubtful one:

- The European Central Bank's rates are required. If they can't be downloaded, or a currency moved more than
  50 % against the euro since the last copy, nothing is written and the run fails (and shows as failed under
  Actions).
- If the UN Treasury's or the Bank of Canada's can't be downloaded, the last ones are kept for a while
  (60 and 14 days).
- The parsing is xl-Calculator's own, so the file is checked the way a direct download is.

xl-Calculator itself checks the file again, says where its rates came from and how old they are, and doesn't use
a copy that's more than a few days old.

To run it by hand: **Actions → Update rates → Run workflow**, or locally:

```
python3 scripts/update_rates.py rates.json
python3 scripts/update_rates.py --check rates.json
```

## The file

`rates.json` holds the European Central Bank's rates at the top level (`date`, `rates` in units per euro),
and the other sources under `un` (units per US dollar) and `boc` (Canadian dollars per Taiwan dollar), each
with its own `date`. Rates are exact fractions written as text, such as `"4103/2500"`. `generated` is when the
copy was made.

## License

The script is free software under the GNU General Public License, version 3 or later (see [LICENSE](LICENSE)).
The rates are the sources' own.
