"""Sites the app never reads (hard rule 3, ADR-012 point 6).

These portals need a login or forbid automated access. Their jobs reach the app only through
alert emails (Phase 4). The list is in code, so config can add domains but never remove one.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final

from jobhunter.sources.domains import normalise_host, registrable_domain

DENIED_DOMAINS: Final[frozenset[str]] = frozenset(
    {
        # LinkedIn
        "linkedin.com",
        "linkedin.cn",
        "lnkd.in",
        # Naukri
        "naukri.com",
        "naukrigulf.com",
        # Indeed (also caught by the brand rule below for any other country domain)
        "indeed.com",
        "indeed.co.in",
        "indeed.co.uk",
        "indeed.ca",
        "indeed.com.au",
        "indeed.de",
        "indeed.fr",
        "indeed.jobs",
        "indeed.ae",
        "indeed.com.sg",
        "indeed.ie",
        "indeed.nl",
        "indeed.es",
        "indeed.it",
        "indeedjobs.com",
        # Glassdoor
        "glassdoor.com",
        "glassdoor.co.in",
        "glassdoor.co.uk",
        "glassdoor.ca",
        # Foundit and Monster
        "foundit.in",
        "foundit.sg",
        "foundit.my",
        "foundit.ae",
        "foundit.hk",
        "monsterindia.com",
        "monster.com",
        "monster.co.uk",
        "monster.ca",
        # Instahyre, Cutshort
        "instahyre.com",
        "cutshort.io",
        # Wellfound (formerly AngelList Talent)
        "wellfound.com",
        "angel.co",
        "angellist.com",
        # Internshala, Hirist, iimjobs
        "internshala.com",
        "hirist.com",
        "hirist.tech",
        "iimjobs.com",
        # Shine, TimesJobs, Apna
        "shine.com",
        "timesjobs.com",
        "apna.co",
    }
)

# A registrable domain whose first label is one of these names is denied under any ending
# ("indeed.co.za", "glassdoor.de"), so a country domain that is missing above is still caught.
DENIED_BRANDS: Final[frozenset[str]] = frozenset(
    {
        "linkedin",
        "naukri",
        "indeed",
        "glassdoor",
        "foundit",
        "monsterindia",
        "instahyre",
        "cutshort",
        "wellfound",
        "internshala",
        "hirist",
        "iimjobs",
        "timesjobs",
    }
)


def is_denied(host: str, extra: Iterable[str] = ()) -> bool:
    """True when host is a listed domain or a subdomain of one, or carries a listed brand.

    extra holds the domains from config (http.extra_denied_domains). They are added to the
    built-in list; nothing can take a built-in domain away.
    """
    name = normalise_host(host)
    if not name:
        return False
    denied = DENIED_DOMAINS | {normalise_host(item) for item in extra if normalise_host(item)}
    if any(name == domain or name.endswith("." + domain) for domain in denied):
        return True
    return registrable_domain(name).split(".", 1)[0] in DENIED_BRANDS
