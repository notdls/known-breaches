# Known Breaches
A compilation of breach information gathered from data aggregators, breach lookup services, and similar sources. The static search interface runs in the browser and can be served locally or from a web server. You can search the data on the [live site](https://breaches.dls.sh/).

## Indexed Services
| Service Name | Breach Count | Total Records | Automatic Updates |
| ------------ | ------------ | ------------- |        :--:       |
| 9Ghz | 1,272 | 40,104,598,425 | ✅ |
| BreachDirectory | 4,437 | 27,978,047,211 | ✅ |
| DarkScout | 1,060 | 18,140,330,358 | ✅ |
| DataBreach.com | 989 | 28,108,354,387 | ✅ |
| Dehashed | 24,092 | 26,143,944,499 | ✅ |
| Hashmob | 3,312 | 5,999,259,468 | ✅ |
| HaveIBeenPwned | 1,060 | 18,140,330,358 | ✅ |
| HaveIBeenRansomed | 26,176 | 103,008,683,304 | ✅ |
| Leak-Lookup | 4,766 | 28,388,568,424 | ✅ |
| LeakCheck.io | 1,476 | 7,157,984,002 | ✅ |
| Leaked.Domains | 316 | Unavailable | ✅ |
| ScatteredSecrets | 5,126 | Unavailable | ✅ |
| XposedOrNot | 806 | 11,736,152,445 | ✅ |
| BreachAware | 3,685 | 6,117,426,271 | ❌ |
| BreachForums_Official_Index | 1,006 | 16,041,441,468 | ❌ |
| BreachForums_Unofficial_Index | 184 | 1,335,823,055 | ❌ |
| BreachNet.pw | 662 | 3,220,636,003 | ❌ |
| Cit0day | 23,562 | 1,215,545 | ❌ |
| Citadel.pw | 475 | Unavailable | ❌ |
| databases.today | 1,256 | Unavailable | ❌ |
| DataViper.io | 8,225 | 14,699,175,144 | ❌ |
| DeepSearch | 111 | 2,292,279,815 | ❌ |
| Hacked-Emails | 16,497 | 10,767,621,128 | ❌ |
| HackNotice.com | 50,967 | 11,194,593,862 | ❌ |
| Hashes.org | 2,508 | 3,259,811,660 | ❌ |
| Keeper | 2,939 | Unavailable | ❌ |
| LeakBase.pw | 655 | 4,335,625,510 | ❌ |
| LeakCheck.net | 780 | Unavailable | ❌ |
| leakfind | 660 | Unavailable | ❌ |
| RaidForums | 505 | 10,586,929,316 | ❌ |
| Siphon | 765 | Unavailable | ❌ |
| Snusbase | 673 | Unavailable | ❌ |
| vigilante-pw | 6,413 | 6,263,886,497 | ❌ |
| WeLeakInfo_1 | 10,369 | Unavailable | ❌ |
| WeLeakInfo_2 | 945 | Unavailable | ❌ |
| xam | 308 | 5,789,597 | ❌ |


You can find the datasets in `datasets/`, each file here contains data obtained from the individual providers with the exception of `combined.json` which is a compilation of all data.

As vigilante.pw is currently down and has been for a while, the data set from the following github repository was used [https://github.com/wedataintelligence/Vigilante.pw](https://github.com/wedataintelligence/Vigilante.pw).

If you have any suggestions feel free to create an issue or submit a PR :)

## Usage
### Updating the datasets
If you would like to run this yourself, the scraper now requires two things to run successfully:
 - A FlareSolverr Host (`FLARESOLVERR_URL`) - This is used to get around Cloudflare bot checks
 - A Hashmob API Key (`HASHMOB_API_KEY`) - This is used to interact with the Hashmob API to retrieve a list of official breaches.

These values are expected to be passed as environment variables (`FLARESOLVERR_URL` and `HASHMOB_API_KEY`).

It is possible to run the script without them. The combined dataset uses the
latest saved snapshot for each provider.

To run the script, you simply need to run the following command. This will reach out to all of the live providers, and update their datasets as well as regenerate the combined dataset.

```
$ FLARESOLVERR_URL=REPLACEME HASHMOB_API_KEY=REPLACEME python3 scraper.py
```

To scrape and update only one live source for debugging, use `--target` (or
`-t`). A single-target run does not regenerate `datasets/combined.json`.

```
$ python3 scraper.py --target 9ghz
```

Run `python3 scraper.py --help` to see all available targets.

To rebuild the combined dataset and log date coverage using the saved provider
files, run `python3 scraper.py --rebuild-only`.

### Viewing the datasets
A very simple static site is provided within this repository, you can simply drag and drop, clone or copy this repository to a webserver and it should work fine, alternatively, you can also run a simple python webserver by running `python3 -m http.server` and viewing the site on `http://localhost:8000`, or view the public instance [here](https://breaches.dls.sh/).

Search by breach name, details, or source and choose which datasets to include.
Use **Export results** below the table to download all matches as CSV or JSON
with the fields you choose.

The search page filters by breach, index or publication date. The From and To
fields accept `YYYY`, `YYYY-MM` or `YYYY-MM-DD`, and match any date range that
overlaps them. Rows without a usable date of the selected type are excluded
when a date bound is set.

In `combined.json`, the original date fields are preserved. The optional
`dates` object groups normalized dates by `breach`, `index` or `publication`.
Each group contains an array of inclusive `start` and `end` ISO dates with
`day`, `month`, `year` or `range` precision. Separate dates for one record
are stored as separate intervals.
