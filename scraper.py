import argparse, requests, json, csv, os, traceback, logging, time
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from bs4 import BeautifulSoup
from breach_dates import DATE_FIELDS, normalize_dates


"""
Scrapes in the indexed/available datasets from several data aggregators/indexers. Currently supports Dehashed, Leak-Lookup, HaveIBeenPwned
"""

# Disable logging from 'requests' and 'urllib3'
logging.getLogger("requests").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)

REQUEST_TIMEOUT = (10, 60)
FLARESOLVERR_TIMEOUT = (10, 75)
DEHASHED_MAX_ATTEMPTS = 3
DEHASHED_MAX_RETRY_DELAY = 60

def add_source(breaches, source):
    """
    Adds a source field to a list of breaches.
    """
    for breach in breaches:
        breach["source"] = source
    return breaches

def remove_non_digits(string):
    """
    Removes non-digits from a string.
    """
    return ''.join(filter(lambda x: x.isdigit(), string))

def generate_requests_session():
    """
    Generates a requests session.
    """
    session = requests.Session()
    session.headers.update({
        'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36'
    })
    return session

def get_via_flaresolverr(url, cookies_only=False):
    # This function uses a specified FlareSolverr instance to get around Cloudflare captchas/bot detection
    flaresolverr_url = os.getenv('FLARESOLVERR_URL')
    resp = requests.post(flaresolverr_url, json={
        'cmd': 'request.get',
        'url': url,
        'maxTimeout': 60000, # 60s
        'returnOnlyCookies': cookies_only
    }, timeout=FLARESOLVERR_TIMEOUT)
    if resp.status_code != 200:
        raise RuntimeError(f"FlareSolverr returned HTTP {resp.status_code} for {url}")
    payload = resp.json()
    if not isinstance(payload, dict) or payload.get("status") != "ok":
        raise RuntimeError(f"FlareSolverr reported a failed request for {url}")
    solution = payload.get("solution")
    if not isinstance(solution, dict):
        raise RuntimeError(f"FlareSolverr returned no solution for {url}")
    target_status = solution.get("status")
    if target_status is not None and target_status != 200:
        raise RuntimeError(f"FlareSolverr target returned HTTP {target_status} for {url}")
    if cookies_only:
        cookies, user_agent = solution.get("cookies"), solution.get("userAgent")
        if not isinstance(cookies, list) or not user_agent:
            raise RuntimeError(f"FlareSolverr returned incomplete cookies or user agent for {url}")
        return cookies, user_agent
    response = solution.get("response")
    if not isinstance(response, str) or not response.strip():
        raise RuntimeError(f"FlareSolverr returned an empty response for {url}")
    return response

def scrape_leaklookup(session=generate_requests_session()):
    """
    Scrapes the Leak-Lookup dataset.
    """
    breaches = []
    url = "https://leak-lookup.com/breaches"
    response = session.get(url, timeout=REQUEST_TIMEOUT)
    if response.status_code == 200:
        soup = BeautifulSoup(response.text, 'html.parser')
        data_table = soup.find('table', {'id': 'datatables-indexed-breaches'})
        for entry in data_table.find('tbody').find_all('tr'):
            """
            Example <tr>
            <tr>
                <td>astropid.com</td>
                <td class="d-xl-table-cell">5,789</td>
                <td class="d-xl-table-cell">2017-02-20</td>
                <td class="table-action text-center">
                    <div class="dropdown position-relative">
                        <a href="#" data-bs-toggle="dropdown" data-bs-display="static">
                            <i class="align-middle" data-feather="more-horizontal"></i>
                        </a>

                        <div class="dropdown-menu dropdown-menu-end">
                            <a id="astropid-com" class="dropdown-item" data-bs-toggle="modal" data-id="1" data-bs-target="#breachModal">Information</a>
                        </div>
                    </div>
                </td>
            </tr>
            """
            tds = entry.find_all('td')
            dump_name = tds[0].text.strip()
            record_count = remove_non_digits(tds[1].text.replace(",","").strip())
            # YYYY-MM-DD
            date = tds[2].text.strip()
            breaches.append({"dump_name": dump_name, "record_count": record_count, "index_date": date, "source": "Leak-Lookup"})
        return breaches
    else:
        raise RuntimeError(f"Leak-Lookup returned HTTP {response.status_code}")

def scrape_breachdirectory(session=generate_requests_session()):
    """
    Scrapes the BreachDirectory dataset index.
    """
    breaches = []
    url = "https://breachdirectory.org/tables"
    response = get_via_flaresolverr(url)
    if response:
        soup = BeautifulSoup(response, 'html.parser')
        data_table = soup.find('table', {'class': 'chakra-table'})
        for entry in data_table.find('tbody').find_all('tr'):
            """
            <tr class="css-1whkjwr">
                <td class="css-osmp5g">collection-1</td>
                <td class="css-osmp5g">2,147,483,647</td>
                <td class="css-osmp5g">2019-01-24</td>
            </tr>
            """
            tds = entry.find_all('td')
            dump_name = tds[0].text.strip()
            breach_date = tds[2].text.strip()
            record_count = remove_non_digits(tds[1].text.strip())
            breaches.append({"dump_name": dump_name, "breach_date": breach_date, "record_count": record_count, "source": "BreachDirectory"})
        return breaches
    else:
        raise RuntimeError(f"FlareSolverr returned no BreachDirectory page for {url}")

def scrape_leakcheck(session=generate_requests_session()):
    """
    Scrapes the LeakCheck dataset index.
    """
    breaches = []
    url = "https://leakcheck.io/databases-list"
    response = get_via_flaresolverr(url)
    if response:
        # load as json
        soup = BeautifulSoup(response, 'html.parser')
        json_data = soup.find('pre').text.strip()
        data = json.loads(json_data)
        for entry in data['data']:
            """
            {"id":1,"name":"MyHeritage.com","count":89769623,"breach_date":"2017-10","unverified":0,"passwordless":0,"compilation":0}
            """
            dump_name = entry['name']
            breach_date = entry['breach_date']
            record_count = entry['count']
            breaches.append({"dump_name": dump_name, "breach_date": breach_date, "record_count": record_count, "source": "LeakCheck.io"})
        return breaches
    else:
        raise RuntimeError(f"FlareSolverr returned no LeakCheck page for {url}")

def scrape_scatteredsecrets(session=generate_requests_session()):
    """
    Scrapes the ScatteredSecrets dataset.
    """
    breaches = []
    url = "https://scatteredsecrets.com/"
    response = session.get(url, timeout=REQUEST_TIMEOUT)
    if response.status_code == 200:
        soup = BeautifulSoup(response.text, 'html.parser')
        data_table = soup.find('table', {'id': 'dumps_table'})
        for entry in data_table.find('tbody').find_all('tr'):
            try:
                """
                <tr class="odd">
                    <td class="sorting_1">0-o.ca</td>
                </tr>
                """
                    # valid entry
                dump_name = entry.find('td').text.strip()
                breaches.append({"dump_name": dump_name, "source": "ScatteredSecrets"})
            except Exception as e:
                print(f"Error grabbing dump name: {entry}")
        return breaches
    else:
        raise RuntimeError(f"ScatteredSecrets returned HTTP {response.status_code}")
    
def scrape_hashmob_official(session=generate_requests_session()):
    # Scrapes the "official" hashlists from the hashmob.net website.
    api_key = os.getenv('HASHMOB_API_KEY')
    url = "https://hashmob.net/api/v2/hashlist/official"
    response = session.get(url, headers={'api-key':api_key}, timeout=REQUEST_TIMEOUT)
    breaches = []
    if response.status_code == 200:
        for entry in response.json():
            breaches.append({'dump_name':entry['name'], 'info': entry['algorithm'], 'record_count': entry['total_hashes'], 'source':'Hashmob'})
        return breaches
    raise RuntimeError(f"Hashmob returned HTTP {response.status_code}")

def scrape_hibp(session=generate_requests_session()):
    """
    Scrapes the HaveIBeenPwned dataset.
    """
    breaches = []
    url = "https://haveibeenpwned.com/api/v3/breaches"
    response = session.get(url, timeout=REQUEST_TIMEOUT)
    if response.status_code == 200:
        data = response.json()
        for entry in data:
            breaches.append({"dump_name": entry['Name'], "record_count": entry['PwnCount'], "breach_date": entry['BreachDate'], "index_date": entry['AddedDate'], "description": entry['Description'], "info": entry['Description'], "source": "HaveIBeenPwned"})
        return breaches
    else:
        raise RuntimeError(f"HaveIBeenPwned returned HTTP {response.status_code}")


def scrape_haveibeenransomed(session=generate_requests_session()):
    """Fetch the public HaveIBeenRansomed breach catalog."""
    response = session.get("https://haveibeenransom.com/breaches/full",
                           timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict) or not isinstance(data.get("breaches"), list):
        raise ValueError("HaveIBeenRansomed returned an invalid breach list")

    breaches = []
    for number, entry in enumerate(data["breaches"], start=1):
        if not isinstance(entry, dict):
            raise ValueError(f"HaveIBeenRansomed returned an invalid breach at row {number}")
        name = entry.get("post_title")
        count = entry.get("doc_count")
        if (not isinstance(name, str) or not name.strip()
                or type(count) is not int or count < 0):
            raise ValueError(f"HaveIBeenRansomed returned invalid breach metadata at row {number}")

        # Use the provider's discovery date as its breach timeline date.
        discovered = entry.get("discovered")
        indexed = entry.get("indexed")
        breaches.append({
            "dump_name": name.strip(),
            "record_count": count,
            "breach_date": datetime.fromisoformat(discovered).date().isoformat() if discovered else None,
            "index_date": datetime.fromisoformat(indexed).isoformat() if indexed else None,
            "description": entry.get("description", ""),
            "info": " / ".join(filter(None, (entry.get("type"), entry.get("group_name")))),
            "source": "HaveIBeenRansomed",
        })
    return breaches


def dehashed_retry_delay(headers, attempt):
    retry_after = headers.get("Retry-After", "").strip()
    if retry_after.isascii() and retry_after.isdecimal():
        return int(retry_after)
    if retry_after:
        try:
            retry_at = parsedate_to_datetime(retry_after)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            return max(0, (retry_at - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            pass
    reset = headers.get("X-Ratelimit-Reset", "").strip()
    if reset.isascii() and reset.isdecimal():
        seconds = int(reset)
        if seconds >= 1_000_000_000:
            seconds = max(0, seconds - time.time())
        return seconds
    return 2 ** (attempt - 1)


def get_dehashed_page(session=generate_requests_session(), page=1):
    url = f"https://web-api.dehashed.com/datawells?page={page}&sort=name-ASC&count=50"
    for attempt in range(1, DEHASHED_MAX_ATTEMPTS + 1):
        try:
            response = session.get(url, timeout=REQUEST_TIMEOUT)
        except (requests.ConnectionError, requests.Timeout) as exc:
            reason = type(exc).__name__
            headers = {}
        else:
            status = response.status_code
            if status == 200:
                return response.json()
            reason = f"HTTP {status}"
            headers = response.headers
            if status != 429 and not 500 <= status < 600:
                raise RuntimeError(f"Dehashed page {page} returned {reason}")
        if attempt == DEHASHED_MAX_ATTEMPTS:
            raise RuntimeError(f"Dehashed page {page} failed after {attempt} attempts ({reason})")
        delay = dehashed_retry_delay(headers, attempt)
        if delay > DEHASHED_MAX_RETRY_DELAY:
            raise RuntimeError(f"Dehashed page {page} requested a retry in {delay:.0f}s ({reason})")
        logging.warning("Dehashed page %d returned %s, retrying in %.1fs", page, reason, delay)
        time.sleep(delay)

def scrape_dehashed(session=generate_requests_session()):
    """
    Scrapes the Dehashed dataset index.
    """
    breaches = []
    page = 1
    while True:
        data = get_dehashed_page(session, page)
        has_next = data.get("next_page") if isinstance(data, dict) else None
        if (not isinstance(data, dict) or not isinstance(data.get("data_wells"), list)
                or not data["data_wells"] or type(has_next) not in (bool, int)
                or has_next not in (0, 1)):
            raise RuntimeError(f"Dehashed page {page} returned missing or invalid pagination data")
        for entry in data["data_wells"]:
            breaches.append({"dump_name": entry["name"], "breach_date": entry["date"], "record_count": entry["records"], "info": entry["description"], "source": "Dehashed"})
        if not has_next:
            return breaches
        page += 1

def scrape_leaked_domains(session=generate_requests_session()):
    breaches = []
    url = "https://leaked.domains/Info/"
    # get cf_clearance
    cookies, userAgent = get_via_flaresolverr(url, cookies_only=True)
    # update cookies
    req_cookies = {}
    for cookie in cookies:
        req_cookies[cookie['name']] = cookie['value']
    # Update user-agent to match FlareSolverr's
    session.headers.update({"User-Agent":userAgent})
    # send request with new cookies
    response = session.get(url, cookies=req_cookies, timeout=REQUEST_TIMEOUT)
    if response.status_code == 200:
        soup = BeautifulSoup(response.text, 'html.parser')
        data_table = soup.find('table', {'id': 'leak_summery'})
        for entry in data_table.find('tbody').find_all('tr'):
            #print(entry)
            tds = entry.find_all('td')
            entry_type = tds[1].text.strip()
            if entry_type == "Leakdb":
                dump_name = tds[0].text.strip()
                breach_date = tds[5].text.strip()
                record_count = remove_non_digits(tds[6].text.replace(",","").strip())
                info = tds[4].text.strip()
                breaches.append({"dump_name": dump_name, "breach_date": breach_date, "record_count": record_count, "info": info, "source": "Leaked.Domains"})
        return breaches
    else:
        raise RuntimeError(f"Leaked.Domains returned HTTP {response.status_code}")

def scrape_9ghz(session=generate_requests_session()):
    """
    Scrapes the 9Ghz dataset from the JSON page context embedded in its
    server-rendered breach list.
    """
    breaches = []
    url = "https://9ghz.com/breach_list/"
    response = session.get(url, timeout=REQUEST_TIMEOUT)
    if response.status_code != 200:
        logging.error("9Ghz breach list returned HTTP %d", response.status_code)
        return None

    soup = BeautifulSoup(response.text, 'html.parser')
    page_context = soup.find('script', {'id': 'vike_pageContext'})
    if not page_context or not page_context.string:
        logging.error("9Ghz breach list did not contain an embedded page context")
        return None

    data = json.loads(page_context.string).get('data')
    if not isinstance(data, list):
        logging.error("9Ghz page context did not contain a breach list")
        return None

    for entry in data:
        breaches.append({
            "dump_name": entry['title'],
            "breach_date": entry['breach_date'],
            "record_count": entry['record_count'],
            "info": entry.get('domain', ''),
            "source": "9Ghz.com"
        })
    return breaches


def parse_databreach_feed(body):
    """Read the public breach-list metadata from React Router's reference table."""
    table = json.loads(body)
    if not isinstance(table, list) or not table:
        raise ValueError("DataBreach.com returned an invalid reference table")

    def resolve(index):
        if type(index) is not int:
            raise ValueError("DataBreach.com returned a non-integer reference")
        if index in (-5, -7):  # turbo-stream null and undefined
            return None
        if not 0 <= index < len(table):
            raise ValueError("DataBreach.com returned an invalid reference index")
        return table[index]

    def object_fields(index):
        node = resolve(index)
        if not isinstance(node, dict):
            raise ValueError("DataBreach.com returned an invalid object")
        fields = {}
        for key, value in node.items():
            if not key.startswith("_") or not key[1:].isascii() or not key[1:].isdecimal():
                raise ValueError("DataBreach.com returned an invalid object key")
            name = resolve(int(key[1:]))
            if not isinstance(name, str):
                raise ValueError("DataBreach.com returned an invalid field name")
            fields[name] = value
        return fields

    try:
        route = object_fields(object_fields(0)["routes/breach/index"])
        entries = resolve(object_fields(route["data"])["breaches"])
    except KeyError as exc:
        raise ValueError("DataBreach.com response did not contain the breach list") from exc
    if not isinstance(entries, list) or not entries:
        raise ValueError("DataBreach.com returned an empty or invalid breach list")

    breaches = []
    for number, reference in enumerate(entries, start=1):
        try:
            fields = object_fields(reference)
            name = resolve(fields["label"])
            record_count = resolve(fields["parsed_rows"])
            breach_date = resolve(fields.get("attack_date", -7))
            index_date = resolve(fields.get("upload_date", -7))
            unverified = resolve(fields.get("unverified", -7))
            group = resolve(fields.get("ransomware_group", -7))
            if (not isinstance(name, str) or not name.strip()
                    or type(record_count) is not int or record_count < 0
                    or any(value is not None and not isinstance(value, str)
                           for value in (breach_date, index_date, group))
                    or (unverified is not None and type(unverified) is not bool)):
                raise ValueError("unexpected metadata type")
        except (KeyError, ValueError) as exc:
            raise ValueError(f"DataBreach.com returned an invalid breach at row {number}") from exc
        notes = []
        if group and group.strip() and group.strip().casefold() != "unknown":
            notes.append(f"Ransomware group: {group.strip()}")
        if unverified:
            notes.append("Marked unverified by DataBreach.com")
        breaches.append({
            "dump_name": name.strip(),
            "breach_date": breach_date,
            "index_date": index_date,
            "record_count": record_count,
            "info": "; ".join(notes),
            "source": "DataBreach.com",
        })
    return breaches


def scrape_databreach(session=generate_requests_session()):
    response = session.get("https://databreach.com/breach.data", timeout=REQUEST_TIMEOUT)
    if response.status_code != 200:
        raise RuntimeError(f"DataBreach.com returned HTTP {response.status_code}")
    return parse_databreach_feed(response.text)


def scrape_darkscout(session=generate_requests_session()):
    """Read the pages used by DarkScout's public breach directory."""
    url = "https://qa.getdarkscout.com/breaches"
    page_size = 10
    total = None
    page = 1
    breaches = []
    seen = set()
    while total is None or len(breaches) < total:
        response = session.get(url, params={"page": page, "size": page_size},
                               timeout=REQUEST_TIMEOUT)
        if response.status_code != 200:
            raise RuntimeError(f"DarkScout page {page} returned HTTP {response.status_code}")
        payload = response.json()
        data = payload.get("data") if isinstance(payload, dict) and not payload.get("err") else None
        if not isinstance(data, dict):
            raise ValueError(f"DarkScout page {page} returned no listing data")
        reported_total = data.get("total")
        if (type(reported_total) is not int or reported_total <= 0
                or (total is not None and reported_total != total)
                or data.get("page") != page or data.get("page_size") != page_size):
            raise ValueError(f"DarkScout page {page} returned inconsistent pagination metadata")
        total = reported_total
        items = data.get("items")
        if not isinstance(items, list) or len(items) != min(page_size, total - len(breaches)):
            raise ValueError(f"DarkScout page {page} returned an incomplete list")

        for entry in items:
            if not isinstance(entry, dict):
                raise ValueError(f"DarkScout page {page} returned an invalid entry")
            name = entry.get("Name")
            title = entry.get("Title")
            count = entry.get("PwnCount")
            breach_date = entry.get("BreachDate")
            index_date = entry.get("AddedDate")
            domain = entry.get("Domain")
            classes = entry.get("DataClasses")
            verified = entry.get("IsVerified")
            fabricated = entry.get("IsFabricated")
            if (not isinstance(name, str) or not name.strip()
                    or type(count) is not int or count < 0
                    or any(value is not None and not isinstance(value, str)
                           for value in (title, breach_date, index_date, domain))
                    or (classes is not None and (not isinstance(classes, list)
                        or any(not isinstance(value, str) for value in classes)))
                    or any(flag is not None and type(flag) is not bool
                           for flag in (verified, fabricated))):
                raise ValueError(f"DarkScout page {page} returned invalid breach metadata")
            if name in seen:
                raise ValueError(f"DarkScout page {page} returned a duplicate breach")
            seen.add(name)

            notes = []
            if domain:
                notes.append(f"Domain: {domain}")
            if classes:
                notes.append(f"Exposed data: {', '.join(classes)}")
            if verified is False:
                notes.append("Marked unverified by DarkScout")
            if fabricated:
                notes.append("Marked fabricated by DarkScout")
            breaches.append({
                "dump_name": (title or "").strip() or name.strip(),
                "breach_date": breach_date,
                "index_date": index_date,
                "record_count": count,
                "info": "; ".join(notes),
                "source": "DarkScout",
            })
        page += 1
        if len(breaches) < total:
            time.sleep(0.15)
    return breaches


def scrape_xposedornot(session=generate_requests_session()):
    """Read the public XposedOrNot breach catalog."""
    response = session.get("https://api.xposedornot.com/v1/breaches", timeout=REQUEST_TIMEOUT)
    if response.status_code != 200:
        raise RuntimeError(f"XposedOrNot returned HTTP {response.status_code}")
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("status") != "success":
        raise ValueError("XposedOrNot returned an unsuccessful catalog response")
    entries = payload.get("exposedBreaches")
    if not isinstance(entries, list) or not entries:
        raise ValueError("XposedOrNot returned an empty or invalid breach list")

    breaches = []
    for number, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            raise ValueError(f"XposedOrNot returned an invalid breach at row {number}")
        name = entry.get("breachID")
        count = entry.get("exposedRecords")
        breach_date = entry.get("breachedDate")
        index_date = entry.get("addedDate")
        domain = entry.get("domain")
        category = entry.get("breachType")
        exposed_data = entry.get("exposedData", [])
        verified = entry.get("verified")
        if (not isinstance(name, str) or not name.strip()
                or type(count) is not int or count < 0
                or any(value is not None and not isinstance(value, str)
                       for value in (breach_date, index_date, domain, category))
                or not isinstance(exposed_data, list)
                or any(not isinstance(value, str) for value in exposed_data)
                or (verified is not None and type(verified) is not bool)):
            raise ValueError(f"XposedOrNot returned invalid breach metadata at row {number}")

        notes = []
        if domain:
            notes.append(f"Domain: {domain}")
        if category:
            notes.append(f"Type: {category}")
        if exposed_data:
            notes.append(f"Exposed data: {', '.join(exposed_data)}")
        if verified is False:
            notes.append("Marked unverified by XposedOrNot")
        breaches.append({
            "dump_name": name.strip(),
            "breach_date": breach_date,
            "index_date": index_date,
            "record_count": count,
            "info": "; ".join(notes),
            "source": "XposedOrNot",
        })
    return breaches


SCRAPE_TARGETS = {
    "breachdirectory": {
        "scraper": scrape_breachdirectory,
        "filename": "BreachDirectory",
        "fieldnames": ["dump_name", "breach_date", "record_count", "source"],
        "requires": "FLARESOLVERR_URL",
    },
    "databreach": {
        "scraper": scrape_databreach,
        "filename": "DataBreach.com",
        "fieldnames": ["dump_name", "breach_date", "index_date", "record_count", "info", "source"],
    },
    "darkscout": {
        "scraper": scrape_darkscout,
        "filename": "DarkScout",
        "fieldnames": ["dump_name", "breach_date", "index_date", "record_count", "info", "source"],
    },
    "leakcheck": {
        "scraper": scrape_leakcheck,
        "filename": "LeakCheck.io",
        "fieldnames": ["dump_name", "breach_date", "record_count", "source"],
        "requires": "FLARESOLVERR_URL",
    },
    "leakeddomains": {
        "scraper": scrape_leaked_domains,
        "filename": "Leaked.Domains",
        "fieldnames": ["dump_name", "breach_date", "record_count", "info", "source"],
        "requires": "FLARESOLVERR_URL",
    },
    "9ghz": {
        "scraper": scrape_9ghz,
        "filename": "9Ghz",
        "fieldnames": ["dump_name", "breach_date", "record_count", "info", "source"],
    },
    "dehashed": {
        "scraper": scrape_dehashed,
        "filename": "Dehashed",
        "fieldnames": ["dump_name", "breach_date", "record_count", "info", "source"],
    },
    "scatteredsecrets": {
        "scraper": scrape_scatteredsecrets,
        "filename": "ScatteredSecrets",
        "fieldnames": ["dump_name", "breach_date", "record_count", "source"],
    },
    "hashmob": {
        "scraper": scrape_hashmob_official,
        "filename": "Hashmob",
        "fieldnames": ["dump_name", "breach_date", "record_count", "source", "info"],
        "requires": "HASHMOB_API_KEY",
    },
    "hibp": {
        "scraper": scrape_hibp,
        "filename": "HaveIBeenPwned",
        "fieldnames": ["dump_name", "breach_date", "record_count", "info", "index_date", "description", "source"],
    },
    "haveibeenransomed": {
        "scraper": scrape_haveibeenransomed,
        "filename": "HaveIBeenRansomed",
        "fieldnames": ["dump_name", "breach_date", "index_date", "record_count", "description", "info", "source"],
    },
    "leaklookup": {
        "scraper": scrape_leaklookup,
        "filename": "Leak-Lookup",
        "fieldnames": ["dump_name", "record_count", "index_date", "source"],
    },
    "xposedornot": {
        "scraper": scrape_xposedornot,
        "filename": "XposedOrNot",
        "fieldnames": ["dump_name", "breach_date", "index_date", "record_count", "info", "source"],
    },
}


def save_snapshot(config, results, directory):
    """Finish serializing both exports before replacing either live file."""
    staged = []
    try:
        for extension in ("json", "csv"):
            destination = directory / f"{config['filename']}.{extension}"
            if destination.exists() and not destination.is_file():
                raise ValueError(f"Snapshot destination is not a file: {destination}")
            with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=directory,
                                    prefix=f".{destination.name}-", delete=False) as temporary:
                path = Path(temporary.name)
                staged.append((path, destination))
                if extension == "json":
                    json.dump(results, temporary)
                else:
                    writer = csv.DictWriter(temporary, fieldnames=config["fieldnames"])
                    writer.writeheader()
                    writer.writerows(results)
            path.chmod((destination.stat().st_mode & 0o777) if destination.exists() else 0o644)
        for path, destination in staged:
            path.replace(destination)
    finally:
        for path, _ in staged:
            path.unlink(missing_ok=True)


def scrape_single_target(target, directory=Path("datasets")):
    """Scrape and save one live source."""
    config = SCRAPE_TARGETS[target]
    required_variable = config.get("requires")
    if required_variable and not os.getenv(required_variable):
        raise RuntimeError(
            f"{target} requires the {required_variable} environment variable"
        )

    logging.info("Scraping %s", config["filename"])
    results = config["scraper"]()
    if not results:
        raise RuntimeError(f"Scraping {target} returned no results")

    save_snapshot(config, results, directory)
    logging.info("Saved %d breaches from %s", len(results), config["filename"])


def scrape_all(directory=Path("datasets")):
    status = {"refreshed": [], "cached": [], "failed": [], "skipped": []}
    for target, config in SCRAPE_TARGETS.items():
        name = config["filename"]
        required_variable = config.get("requires")
        if required_variable and not os.getenv(required_variable):
            status["skipped"].append(name)
            logging.info("Skipping %s because %s is unset", name, required_variable)
            continue
        try:
            scrape_single_target(target, directory)
        except Exception as exc:
            logging.error("%s refresh failed: %s", name, exc)
            logging.debug("Provider failure traceback", exc_info=True)
            snapshot = directory / f"{name}.json"
            status["cached" if snapshot.is_file() else "failed"].append(name)
        else:
            status["refreshed"].append(name)

    for outcome, names in status.items():
        logging.info("Sources %s (%d): %s", outcome, len(names), ", ".join(names) or "none")
    rebuild_combined(directory)
    if not status["refreshed"] and (status["cached"] or status["failed"]):
        logging.error("Every attempted provider refresh failed")
        return 1
    return 0

def rebuild_combined(directory=Path("datasets")):
    """Build the searchable export from the latest saved provider snapshots."""
    output = directory / "combined.json"
    live_names = [config["filename"] for config in SCRAPE_TARGETS.values()]
    paths = sorted(
        (path for path in directory.glob("*.json") if path != output),
        key=lambda path: (live_names.index(path.stem) if path.stem in live_names
                          else len(live_names), path.name),
    )
    if not paths:
        raise ValueError(f"No provider datasets found in {directory}")

    fields = {"dump_name", "record_count", "info", "description", "source",
              *DATE_FIELDS.values()}
    count = 0
    temporary_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory,
                                prefix=".combined-", delete=False) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write("[")
            for path in paths:
                coverage = {kind: Counter() for kind in DATE_FIELDS}
                with path.open(encoding="utf-8") as source_file:
                    rows = json.load(source_file)
                if not isinstance(rows, list):
                    raise ValueError(f"Expected a list of records in {path}")
                for row in rows:
                    record = {key: value for key, value in row.items() if key in fields}
                    if path.stem not in live_names or not record.get("source"):
                        record["source"] = path.stem
                    dates = normalize_dates(row, path.stem, coverage)
                    if dates:
                        record["dates"] = dates
                    if count:
                        temporary.write(",")
                    temporary.write(json.dumps(record, separators=(",", ":")))
                    count += 1
                logging.info("%s (%d rows) date coverage %s", path.stem, len(rows),
                             {kind: dict(stats) for kind, stats in coverage.items() if stats})
            temporary.write("]")
        if not count:
            raise ValueError("Cannot rebuild combined.json from empty datasets")
        temporary_path.chmod((output.stat().st_mode & 0o777) if output.exists() else 0o644)
        temporary_path.replace(output)
        logging.info("Saved %d records to %s", count, output)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Update known breach datasets")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "-t",
        "--target",
        choices=["all", *SCRAPE_TARGETS],
        default="all",
        help="scrape one source, or all sources (default: all)",
    )
    mode.add_argument("--rebuild-only", action="store_true",
                      help="rebuild combined.json from saved datasets without scraping")
    args = parser.parse_args()

    # initialize logging
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )

    if args.rebuild_only:
        rebuild_combined()
        raise SystemExit(0)

    if args.target != "all":
        try:
            scrape_single_target(args.target)
        except Exception as e:
            logging.error("Single-target scrape failed: %s", str(e))
            logging.debug("Traceback: %s", traceback.format_exc())
            raise SystemExit(1)
        logging.info("Single-target refresh complete")
        raise SystemExit(0)

    raise SystemExit(scrape_all())
