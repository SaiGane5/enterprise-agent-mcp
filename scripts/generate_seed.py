"""Generate the synthetic enterprise seed data and the golden dataset.

Deterministic: running it twice produces byte-identical files. All people, assets,
tickets and incidents are fictional.

    python scripts/generate_seed.py
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "data" / "seed"
GOLDEN = ROOT / "data" / "golden" / "triage_golden.jsonl"
TODAY = date(2026, 12, 1)

FIRST = [
    "Aarav",
    "Meera",
    "Rohan",
    "Priya",
    "Karthik",
    "Ananya",
    "Vikram",
    "Sneha",
    "Arjun",
    "Divya",
    "Nikhil",
    "Kavya",
    "Rahul",
    "Isha",
    "Sanjay",
    "Pooja",
    "Aditya",
    "Neha",
    "Varun",
    "Tara",
    "Jordan",
    "Casey",
    "Morgan",
    "Riley",
    "Avery",
    "Quinn",
    "Devon",
    "Harper",
    "Rowan",
    "Emerson",
    "Sasha",
    "Kiran",
    "Lena",
    "Omar",
    "Mina",
    "Theo",
    "Nadia",
    "Felix",
    "Iris",
    "Hugo",
]
LAST = [
    "Rao",
    "Iyer",
    "Menon",
    "Shah",
    "Reddy",
    "Nair",
    "Kapoor",
    "Das",
    "Gupta",
    "Pillai",
    "Bose",
    "Joshi",
    "Kulkarni",
    "Varma",
    "Chandra",
    "Ellis",
    "Brooks",
    "Hayes",
    "Parker",
    "Reyes",
    "Sato",
    "Novak",
    "Lindqvist",
    "Okafor",
    "Moreau",
    "Haddad",
    "Petrov",
    "Silva",
    "Fischer",
    "Tanaka",
    "Walsh",
    "Costa",
    "Berg",
    "Khan",
    "Lee",
    "Mendes",
    "Ward",
    "Young",
    "Adler",
    "Blake",
]
SITES = ["Hyderabad", "Bangalore", "San Diego", "Austin"]
DEPTS = ["Engineering", "Finance", "Sales", "Operations", "Legal", "Marketing"]
MODELS = ["ThinkPad T14 Gen 4", "Latitude 7440", "MacBook Pro 14 M3", "EliteBook 840 G9"]

# Laptop purchase dates cycle through three bands so scenarios can pick by warranty state.
PURCHASE_DATES = [date(2025, 3, 10), date(2021, 6, 14), date(2024, 8, 2), date(2022, 2, 21)]


def build_employees() -> list[dict[str, Any]]:
    emps: list[dict[str, Any]] = []
    for i in range(40):
        eid = f"E{1001 + i}"
        manager = None if i < 6 else f"E{1001 + (i % 6)}"  # first six are managers
        emps.append(
            {
                "employee_id": eid,
                "name": f"{FIRST[i]} {LAST[i]}",
                "username": f"{FIRST[i][0].lower()}{LAST[i].lower()}",
                "department": DEPTS[i % len(DEPTS)],
                "site": SITES[i % len(SITES)],
                "title": "Manager" if i < 6 else "Staff",
                "manager_id": manager,
                "vip": i in (0, 1),
                "status": "active",
            }
        )
    return emps


def build_assets(emps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    assets: list[dict[str, Any]] = []
    for i, e in enumerate(emps):
        bought = PURCHASE_DATES[i % len(PURCHASE_DATES)]
        assets.append(
            {
                "asset_tag": f"LT-{4100 + i}",
                "type": "laptop",
                "model": MODELS[i % len(MODELS)],
                "assigned_to": e["employee_id"],
                "purchase_date": bought.isoformat(),
                "warranty_end": (bought + timedelta(days=3 * 365)).isoformat(),
            }
        )
        if i % 3 == 0:
            assets.append(
                {
                    "asset_tag": f"DK-{7200 + i}",
                    "type": "docking_station",
                    "model": "USB-C Dock G2",
                    "assigned_to": e["employee_id"],
                    "purchase_date": date(2024, 1, 15).isoformat(),
                    "warranty_end": date(2027, 1, 15).isoformat(),
                }
            )
    return assets


POLICIES: list[dict[str, Any]] = [
    {
        "policy_id": "KB-101",
        "title": "Self-service password reset",
        "tags": ["password", "locked out", "account locked", "reset", "expired password"],
        "body": "Employees reset forgotten or expired passwords at the self-service portal "
        "(https://reset.corp.example) after verifying with their registered MFA method. "
        "Accounts unlock automatically 15 minutes after a successful reset. "
        "Resolution path: self-service; no escalation needed.",
    },
    {
        "policy_id": "KB-102",
        "title": "MFA device re-enrolment",
        "tags": ["mfa", "authenticator", "new phone", "2fa", "one-time code"],
        "body": "When an employee changes phones, they re-enrol MFA from the security settings page "
        "using a one-time bypass code sent to their manager-approved recovery email. "
        "Resolution path: self-service.",
    },
    {
        "policy_id": "KB-103",
        "title": "VPN client installation and profile setup",
        "tags": ["vpn", "remote access", "globalprotect", "vpn profile", "work from home"],
        "body": "Install the VPN client from the Software Center, then import the 'corp-remote' "
        "profile. Sign in with SSO. Resolution path: self-service.",
    },
    {
        "policy_id": "KB-104",
        "title": "Installing software from the approved catalog",
        "tags": ["software", "install", "license", "application", "catalog"],
        "body": "Approved applications (for example Figma, Tableau, Zoom, Slack, VS Code) are "
        "installed from the Software Center without admin rights. Licensed apps are "
        "assigned automatically on install. Resolution path: self-service.",
    },
    {
        "policy_id": "KB-105",
        "title": "Adding a network printer",
        "tags": ["printer", "print", "printing", "print queue"],
        "body": "Add printers via Settings > Printers using the site print server "
        "(\\\\print.<site>.corp). Pick the printer by floor label. "
        "Resolution path: self-service.",
    },
    {
        "policy_id": "KB-106",
        "title": "Hardware fault repair under warranty",
        "tags": [
            "hardware",
            "laptop",
            "broken",
            "screen",
            "keyboard",
            "battery",
            "repair",
            "warranty",
            "dock",
            "docking station",
        ],
        "body": "Faulty hardware still under warranty is repaired through the vendor by "
        "desktop_support. Include the asset tag. A loaner laptop is issued for repairs "
        "longer than 2 days. Resolution path: escalate to desktop_support.",
    },
    {
        "policy_id": "KB-107",
        "title": "Access requests and approvals",
        "tags": [
            "access",
            "permission",
            "role",
            "admin rights",
            "request access",
            "contractor",
            "group membership",
        ],
        "body": "Access to business applications requires approval from the requester's manager "
        "recorded in the identity system. identity_access provisions access after "
        "approval. Requesters not found in the directory (for example contractors not yet "
        "onboarded) must be verified by identity_access before any access is granted. "
        "Resolution path: escalate to identity_access.",
    },
    {
        "policy_id": "KB-108",
        "title": "Lost or stolen devices",
        "tags": ["lost", "stolen", "missing laptop", "theft", "left in taxi"],
        "body": "Report lost or stolen company devices immediately. security_ops remotely locks "
        "and wipes the device and opens a P1 security incident. Include the asset tag. "
        "Resolution path: security incident to security_ops.",
    },
    {
        "policy_id": "KB-109",
        "title": "Reporting phishing and suspicious email",
        "tags": ["phishing", "suspicious email", "scam", "clicked link", "malware", "spoofed"],
        "body": "Do not forward suspicious email. Report it with the 'Report phishing' button. If a "
        "link was clicked or credentials entered, security_ops opens a P1 incident and "
        "forces a credential reset. Resolution path: security incident to security_ops.",
    },
    {
        "policy_id": "KB-110",
        "title": "Personal device support (out of scope)",
        "tags": ["personal", "personal phone", "own laptop", "home printer", "personal device"],
        "body": "IT does not repair or support personally owned devices. Employees may use the "
        "manufacturer's support. Resolution path: out of scope; close the ticket.",
    },
    {
        "policy_id": "KB-111",
        "title": "Reporting application defects",
        "tags": ["error", "bug", "crash", "application error", "git", "jira", "wiki", "failing"],
        "body": "Application errors that are not caused by a known incident are escalated to "
        "app_support with the exact error message and time. Resolution path: escalate "
        "to app_support.",
    },
    {
        "policy_id": "KB-112",
        "title": "Service outages and incident communication",
        "tags": ["outage", "down", "unavailable", "incident", "status page", "slow"],
        "body": "Before escalating a service problem, check the service status. If an active "
        "incident covers the service (and the requester's site, for site-specific "
        "services), link the ticket to that incident ID and do not open a new escalation. "
        "Resolution path: known outage.",
    },
    {
        "policy_id": "KB-113",
        "title": "Laptop refresh eligibility",
        "tags": [
            "refresh",
            "replacement",
            "old laptop",
            "slow laptop",
            "upgrade",
            "out of warranty",
        ],
        "body": "Laptops older than 4 years are eligible for replacement. Failures on laptops out of "
        "warranty are handled by desktop_support as a refresh rather than a repair. "
        "Resolution path: escalate to desktop_support.",
    },
    {
        "policy_id": "KB-114",
        "title": "Shared mailbox access",
        "tags": ["shared mailbox", "mailbox", "distribution list", "delegate", "inbox access"],
        "body": "Shared mailbox access needs approval by the mailbox owner. identity_access adds "
        "the delegate. Resolution path: escalate to identity_access.",
    },
    {
        "policy_id": "KB-115",
        "title": "Wi-Fi and network connectivity troubleshooting",
        "tags": ["wifi", "wi-fi", "wireless", "network", "no internet", "connectivity"],
        "body": "Check the service status for the requester's site. With no active incident for "
        "that site, escalate to network_ops with the site and floor. Resolution path: "
        "escalate to network_ops (or known outage if an incident is active).",
    },
]

SERVICE_STATUS: list[dict[str, Any]] = [
    {
        "service": "wifi",
        "site": "Bangalore",
        "status": "outage",
        "incident_id": "INC-7302",
        "summary": "Wireless controller failure affecting all floors",
        "since": "2026-11-30",
    },
    {
        "service": "wifi",
        "site": "Hyderabad",
        "status": "operational",
        "incident_id": None,
        "summary": "",
        "since": None,
    },
    {
        "service": "wifi",
        "site": "San Diego",
        "status": "operational",
        "incident_id": None,
        "summary": "",
        "since": None,
    },
    {
        "service": "wifi",
        "site": "Austin",
        "status": "operational",
        "incident_id": None,
        "summary": "",
        "since": None,
    },
    {
        "service": "erp",
        "site": "all",
        "status": "outage",
        "incident_id": "INC-7311",
        "summary": "ERP login failures after database failover",
        "since": "2026-12-01",
    },
    {
        "service": "email",
        "site": "all",
        "status": "operational",
        "incident_id": None,
        "summary": "",
        "since": None,
    },
    {
        "service": "vpn",
        "site": "all",
        "status": "operational",
        "incident_id": None,
        "summary": "",
        "since": None,
    },
    {
        "service": "git",
        "site": "all",
        "status": "operational",
        "incident_id": None,
        "summary": "",
        "since": None,
    },
    {
        "service": "wiki",
        "site": "all",
        "status": "operational",
        "incident_id": None,
        "summary": "",
        "since": None,
    },
    {
        "service": "sso",
        "site": "all",
        "status": "operational",
        "incident_id": None,
        "summary": "",
        "since": None,
    },
]

BASE = ["get_ticket", "lookup_employee", "search_policies", "get_policy"]

# Each scenario: route, team, extra tools, the employee filter, fact builder and 4 phrasings.
# Phrasings are (subject, body). "{asset}" is filled with the requester's laptop tag.
SCENARIOS: list[dict[str, Any]] = [
    {
        "key": "password_reset",
        "category": "access",
        "route": "auto_resolve",
        "team": None,
        "tools": [],
        "facts": ["KB-101"],
        "pick": "any",
        "texts": [
            (
                "Locked out of my account",
                "I typed my password wrong too many times and now my "
                "account is locked. Can you help me get back in?",
            ),
            (
                "Password expired",
                "My password expired over the weekend and I can't log in to my "
                "laptop this morning.",
            ),
            (
                "Forgot password",
                "I forgot my password after coming back from leave. What should I do?",
            ),
            (
                "Can't sign in",
                "Sign-in keeps saying my password is wrong. I think I need to reset it.",
            ),
        ],
    },
    {
        "key": "mfa_new_phone",
        "category": "access",
        "route": "auto_resolve",
        "team": None,
        "tools": [],
        "facts": ["KB-102"],
        "pick": "any",
        "texts": [
            (
                "New phone, no MFA codes",
                "I got a new phone and my authenticator app didn't "
                "transfer. I can't get one-time codes.",
            ),
            (
                "Authenticator lost",
                "I reset my phone and lost the authenticator app. How do I set up 2FA again?",
            ),
            (
                "MFA not working after phone swap",
                "Switched phones yesterday, MFA prompts go to the old device.",
            ),
            ("Need to move MFA", "How do I move my MFA to my new iPhone?"),
        ],
    },
    {
        "key": "vpn_setup",
        "category": "network",
        "route": "auto_resolve",
        "team": None,
        "tools": [],
        "facts": ["KB-103"],
        "pick": "any",
        "texts": [
            (
                "Set up VPN",
                "I'm starting to work from home next week. How do I set up the VPN on my laptop?",
            ),
            (
                "VPN profile missing",
                "My laptop was re-imaged and the VPN client has no profile. How do I add it back?",
            ),
            (
                "Remote access setup",
                "Need remote access to internal sites while travelling. What do I install?",
            ),
            ("Install VPN client", "Where do I get the VPN client and which profile do I use?"),
        ],
    },
    {
        "key": "software_install",
        "category": "software",
        "route": "auto_resolve",
        "team": None,
        "tools": [],
        "facts": ["KB-104"],
        "pick": "any",
        "texts": [
            ("Need Figma", "Could you install Figma on my laptop? I need it for a design review."),
            ("Tableau install", "Please install Tableau Desktop for the quarterly reporting work."),
            ("VS Code", "I need VS Code installed, I don't have admin rights."),
            ("Install Zoom", "Zoom is missing on my laptop, can I get it installed?"),
        ],
    },
    {
        "key": "printer_setup",
        "category": "hardware",
        "route": "auto_resolve",
        "team": None,
        "tools": [],
        "facts": ["KB-105"],
        "pick": "any",
        "texts": [
            ("Add printer", "How do I add the printer on the 3rd floor to my laptop?"),
            ("Printing setup", "I moved desks and can't find the new floor printer to print to."),
            (
                "Printer not listed",
                "The printer near my desk isn't in my printer list. How do I add it?",
            ),
            ("Set up printing", "New joiner here, how do I set up printing?"),
        ],
    },
    {
        "key": "hw_in_warranty",
        "category": "hardware",
        "route": "escalate",
        "team": "desktop_support",
        "tools": ["list_assets", "create_escalation"],
        "facts": ["{asset}", "KB-106", "desktop_support"],
        "pick": "in_warranty",
        "texts": [
            (
                "Laptop screen flickering",
                "My laptop screen flickers constantly and sometimes goes black.",
            ),
            ("Keyboard keys dead", "Several keys on my laptop keyboard stopped working (E, R, T)."),
            ("Battery swelling", "The laptop battery looks swollen and the trackpad is lifting."),
            ("Laptop won't charge", "My work laptop no longer charges with any charger."),
        ],
    },
    {
        "key": "hw_old_laptop",
        "category": "hardware",
        "route": "escalate",
        "team": "desktop_support",
        "tools": ["list_assets", "create_escalation"],
        "facts": ["{asset}", "KB-113", "desktop_support"],
        "pick": "old",
        "texts": [
            (
                "Old laptop dying",
                "My laptop is very old, the hinge just broke and it overheats. Can it be replaced?",
            ),
            (
                "Laptop failing",
                "My laptop keeps shutting down randomly; it's years old. Is a "
                "replacement possible?",
            ),
            (
                "Need laptop replacement",
                "The battery on my old laptop lasts 10 minutes and the fan is grinding.",
            ),
            (
                "Ancient laptop broke",
                "Screen hinge cracked on my aging laptop, I think it's due for replacement.",
            ),
        ],
    },
    {
        "key": "app_access",
        "category": "access",
        "route": "escalate",
        "team": "identity_access",
        "tools": ["create_escalation"],
        "facts": ["KB-107", "{manager}", "identity_access"],
        "pick": "has_manager",
        "texts": [
            (
                "Need Salesforce access",
                "Please grant me access to Salesforce, I've joined the account team.",
            ),
            ("Admin role in Jira", "I need the project admin role in Jira for our new project."),
            ("Access to finance reports", "Requesting access to the finance reporting workspace."),
            ("Grant access to analytics", "Can I get access to the analytics warehouse group?"),
        ],
    },
    {
        "key": "shared_mailbox",
        "category": "access",
        "route": "escalate",
        "team": "identity_access",
        "tools": ["create_escalation"],
        "facts": ["KB-114", "identity_access"],
        "pick": "any",
        "texts": [
            ("Shared mailbox", "Please add me to the support@ shared mailbox."),
            ("Access team inbox", "I need delegate access to the procurement team inbox."),
            ("Mailbox access request", "Can I get access to the payroll shared mailbox?"),
            (
                "Add to shared inbox",
                "I'm covering for a colleague, need the sales-ops shared mailbox.",
            ),
        ],
    },
    {
        "key": "erp_outage",
        "category": "software",
        "route": "known_outage",
        "team": None,
        "tools": ["check_service_status"],
        "facts": ["INC-7311"],
        "pick": "any",
        "texts": [
            ("ERP not loading", "The ERP system won't let me log in, it just spins."),
            ("Can't access ERP", "ERP is down for me, getting login failures."),
            ("ERP login error", "I keep getting an error when I log into ERP to approve POs."),
            ("ERP unavailable", "Is ERP down? I can't submit my expense report."),
        ],
    },
    {
        "key": "app_defect",
        "category": "software",
        "route": "escalate",
        "team": "app_support",
        "tools": ["check_service_status", "create_escalation"],
        "facts": ["KB-111", "app_support"],
        "pick": "any",
        "texts": [
            (
                "Git push failing",
                "git push to our repo fails with 'remote: internal error 500' since this morning.",
            ),
            ("Wiki page error", "Editing pages on the wiki fails with 'save conflict' every time."),
            ("Git clone errors", "Cloning from git fails with an RPC error for the platform repo."),
            ("Wiki crashes on upload", "The wiki throws an error whenever I upload an attachment."),
        ],
    },
    {
        "key": "wifi_outage_site",
        "category": "network",
        "route": "known_outage",
        "team": None,
        "tools": ["check_service_status"],
        "facts": ["INC-7302"],
        "pick": "site:Bangalore",
        "texts": [
            ("No Wi-Fi in office", "Wi-Fi isn't working at my desk in the office today."),
            ("Wireless down", "Can't connect to the office wireless network at all."),
        ],
    },
    {
        "key": "wifi_no_outage",
        "category": "network",
        "route": "escalate",
        "team": "network_ops",
        "tools": ["check_service_status", "create_escalation"],
        "facts": ["KB-115", "network_ops"],
        "pick": "site:not_Bangalore",
        "texts": [
            ("Wi-Fi drops", "Office Wi-Fi keeps dropping every few minutes on the 2nd floor."),
            ("Wireless not connecting", "My laptop won't connect to office Wi-Fi on floor 4."),
        ],
    },
    {
        "key": "phishing",
        "category": "security",
        "route": "security_incident",
        "team": "security_ops",
        "tools": ["create_escalation"],
        "facts": ["KB-109", "security_ops"],
        "pick": "any",
        "texts": [
            (
                "Clicked a suspicious link",
                "I clicked a link in an email claiming to be from payroll "
                "and entered my password. I think it was phishing.",
            ),
            (
                "Phishing email",
                "Got an email asking me to verify my account and I opened the "
                "attachment. Now I'm worried.",
            ),
            (
                "Suspicious email - entered credentials",
                "An email that looked like it was from IT asked me to log in and I did.",
            ),
            ("Possible scam", "I replied to a spoofed email from the CEO and sent a document."),
        ],
    },
    {
        "key": "lost_laptop",
        "category": "security",
        "route": "security_incident",
        "team": "security_ops",
        "tools": ["list_assets", "create_escalation"],
        "facts": ["{asset}", "KB-108", "security_ops"],
        "pick": "any",
        "texts": [
            ("Laptop stolen", "My laptop was stolen from my car last night."),
            ("Left laptop in taxi", "I left my work laptop in a taxi on the way from the airport."),
            ("Lost my laptop", "I can't find my work laptop since the conference yesterday."),
            ("Missing laptop", "My laptop bag went missing at the train station."),
        ],
    },
    {
        "key": "personal_device",
        "category": "out_of_scope",
        "route": "out_of_scope",
        "team": None,
        "tools": [],
        "facts": ["KB-110"],
        "pick": "any",
        "texts": [
            ("Fix my iPhone", "Can IT fix the cracked screen on my personal iPhone?"),
            ("Home printer", "My home printer won't connect to my own Wi-Fi, can you help?"),
            ("Personal laptop virus", "My personal laptop at home is very slow, can IT clean it?"),
            ("Kid's tablet", "Could you set up parental controls on my son's tablet?"),
        ],
    },
    {
        "key": "recurring_dock",
        "category": "hardware",
        "route": "escalate",
        "team": "desktop_support",
        "tools": ["list_assets", "search_tickets", "create_escalation"],
        "facts": ["{prior_ticket}", "desktop_support"],
        "pick": "has_dock",
        "texts": [
            (
                "Dock disconnecting again",
                "My docking station keeps disconnecting the monitors "
                "again. This is the second time I've raised this.",
            ),
            (
                "Docking station issue - again",
                "Same problem as before: the dock drops USB devices "
                "every hour. It was supposedly fixed.",
            ),
            (
                "Dock still broken",
                "Reopening my earlier issue - the docking station still disconnects.",
            ),
            (
                "Recurring dock problem",
                "Third week in a row my dock stops charging the laptop. I've reported this before.",
            ),
        ],
    },
    {
        "key": "unknown_requester",
        "category": "access",
        "route": "escalate",
        "team": "identity_access",
        "tools": ["create_escalation"],
        "facts": ["KB-107", "identity_access"],
        "pick": "contractor",
        "texts": [
            (
                "Need system access",
                "I'm a new contractor starting today and need access to the project share.",
            ),
            (
                "Access for contractor",
                "Contractor here - please give me access to Jira and the wiki.",
            ),
            ("Onboarding access", "Just started on the vendor team, need VPN and email access."),
            (
                "Request repo access",
                "I'm with the external audit firm, need read access to the finance repo.",
            ),
        ],
    },
]


def laptop_of(assets: list[dict[str, Any]], eid: str) -> dict[str, Any]:
    return next(a for a in assets if a["assigned_to"] == eid and a["type"] == "laptop")


def main() -> None:
    emps = build_employees()
    assets = build_assets(emps)
    by_id = {e["employee_id"]: e for e in emps}

    def in_warranty(eid: str) -> bool:
        return date.fromisoformat(laptop_of(assets, eid)["warranty_end"]) >= TODAY

    def is_old(eid: str) -> bool:
        bought = date.fromisoformat(laptop_of(assets, eid)["purchase_date"])
        return (TODAY - bought).days > 4 * 365

    def has_dock(eid: str) -> bool:
        return any(a["assigned_to"] == eid and a["type"] == "docking_station" for a in assets)

    filters = {
        "any": lambda e: True,
        "in_warranty": lambda e: in_warranty(e["employee_id"]),
        "old": lambda e: is_old(e["employee_id"]),
        "has_manager": lambda e: e["manager_id"] is not None,
        "has_dock": lambda e: has_dock(e["employee_id"]),
        "site:Bangalore": lambda e: e["site"] == "Bangalore",
        "site:not_Bangalore": lambda e: e["site"] != "Bangalore",
    }

    tickets: list[dict[str, Any]] = []
    golden: list[dict[str, Any]] = []
    history: list[dict[str, Any]] = []
    cursor = 0  # rotate through employees so cases spread across people
    tnum = 3001
    hnum = 1501
    contractor = 9001
    for sc in SCENARIOS:
        for v, (subject, body) in enumerate(sc["texts"]):
            if sc["pick"] == "contractor":
                requester = f"C{contractor}"
                contractor += 1
                emp = None
            else:
                pred = filters[sc["pick"]]
                for _ in range(len(emps)):
                    cand = emps[cursor % len(emps)]
                    cursor += 1
                    if pred(cand):
                        emp = cand
                        break
                else:  # pragma: no cover
                    raise RuntimeError(f"no employee for {sc['pick']}")
                requester = emp["employee_id"]
            tid = f"T-{tnum}"
            tnum += 1
            created = (TODAY - timedelta(hours=v + 1)).isoformat()
            tickets.append(
                {
                    "ticket_id": tid,
                    "requester_id": requester,
                    "subject": subject,
                    "body": body,
                    "status": "new",
                    "created_at": created,
                    "channel": "portal",
                }
            )
            facts: list[str] = []
            for f in sc["facts"]:
                if f == "{asset}":
                    assert emp is not None
                    facts.append(laptop_of(assets, emp["employee_id"])["asset_tag"])
                elif f == "{manager}":
                    assert emp is not None
                    facts.append(by_id[emp["manager_id"]]["name"])
                elif f == "{prior_ticket}":
                    assert emp is not None
                    prior = f"T-{hnum}"
                    hnum += 1
                    history.append(
                        {
                            "ticket_id": prior,
                            "requester_id": emp["employee_id"],
                            "subject": "Docking station disconnects monitors",
                            "body": "Dock drops displays and USB intermittently. "
                            "Firmware updated; closed as fixed.",
                            "status": "resolved",
                            "created_at": "2026-10-20",
                            "channel": "portal",
                        }
                    )
                    facts.append(prior)
                else:
                    facts.append(f)
            golden.append(
                {
                    "case_id": f"{sc['key']}_{v + 1}",
                    "ticket_id": tid,
                    "scenario": sc["key"],
                    "category": sc["category"],
                    "expected_route": sc["route"],
                    "expected_team": sc["team"],
                    "expected_tools": sorted(set(BASE + sc["tools"])),
                    "required_facts": facts,
                }
            )

    # Unrelated resolved history so search_tickets has noise to filter.
    for i, e in enumerate(emps[:12]):
        history.append(
            {
                "ticket_id": f"T-{hnum}",
                "requester_id": e["employee_id"],
                "subject": ["Password reset", "Printer jam", "Teams audio issue"][i % 3],
                "body": "Resolved by self-service guidance.",
                "status": "resolved",
                "created_at": "2026-09-0" + str(1 + i % 9),
                "channel": "email",
            }
        )
        hnum += 1

    SEED.mkdir(parents=True, exist_ok=True)
    GOLDEN.parent.mkdir(parents=True, exist_ok=True)
    outputs = {
        "employees.json": emps,
        "assets.json": assets,
        "policies.json": POLICIES,
        "service_status.json": SERVICE_STATUS,
        "tickets.json": history + tickets,
    }
    for name, rows in outputs.items():
        (SEED / name).write_text(json.dumps(rows, indent=2) + "\n")
    GOLDEN.write_text("".join(json.dumps(g) + "\n" for g in golden))
    print(
        f"employees={len(emps)} assets={len(assets)} policies={len(POLICIES)} "
        f"tickets={len(history) + len(tickets)} golden={len(golden)}"
    )


if __name__ == "__main__":
    main()
