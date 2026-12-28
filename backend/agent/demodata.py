"""Realistic demo data for the generated app, worked out from the design without AI.

The Architect (or a blueprint) gives a handful of rows per table. This module grows them into an app that
looks used: named people with accounts for every role, dozens of linked records, statuses that agree with
their dates, and totals that add up. The result is app/seed_data.json, which app/seed.py loads.

How a table is filled depends on what it holds:
- people (Patient, Member): more people, each with a matching name and e-mail;
- a catalogue (Book, Product, anything with a title): the given rows, because made-up titles look fake;
- records (Appointment, Order, Loan): dozens of rows, linked to the tables above.

Dates are laid out around ANCHOR; the loader moves them so that ANCHOR is the day the app first starts.
Everything is deterministic: the same design always gives the same data.
"""

from __future__ import annotations

import datetime as dt
import random
import re
from typing import Any

from .state import EntitySpec, FieldSpec, ProjectSpec

ANCHOR = dt.date(2026, 1, 15)
PEOPLE, STAFF_PEOPLE, RECORDS, MAX_RECORDS = 24, 8, 40, 80
USERS_PER_ROLE, STAFF_PER_ROLE = 10, 3
FULL = 6  # how many book a popular class that is still to come

FIRST = (
    "Aarav", "Maya", "Liam", "Zainab", "Noah", "Priya", "Mateo", "Hana", "Oliver", "Amara", "Lucas", "Ananya",
    "Ethan", "Sofia", "Kofi", "Emma", "Ravi", "Chloe", "Omar", "Isla", "Daniel", "Mei", "Samuel", "Leila",
    "Arjun", "Grace", "Tomas", "Nadia", "Felix", "Divya", "Marcus", "Elena", "Yusuf", "Clara", "Kiran", "Ruth",
    "Diego", "Farah", "Jonas", "Nisha",
)
LAST = (
    "Patel", "Okafor", "Kim", "Rossi", "Nair", "Fernandez", "Schmidt", "Haddad", "Mensah", "Tanaka", "Novak",
    "Silva", "Reddy", "Walsh", "Ibrahim", "Larsen", "Costa", "Menon", "Dubois", "Chen", "Joseph", "Moreno",
    "Khan", "Bauer", "Pillai", "Santos", "Eriksen", "Das", "Murphy", "Varghese", "Lopez", "Ito", "Thomas",
    "Petrov", "Rao", "Clarke", "Hassan", "Weber", "Mathew", "Quinn",
)
CITIES = (
    "Kochi", "London", "Bengaluru", "Lisbon", "Toronto", "Nairobi", "Berlin", "Mumbai", "Austin", "Singapore",
    "Dublin", "Melbourne",
)

_PERSON = re.compile(r"person|people|patient|member|customer|client|student|guest|tenant|contact|subscriber|visitor|donor|"
                     r"passenger|attendee|lead|candidate|applicant|borrower|resident|pupil|learner|participant|buyer|profile")
_STAFF = re.compile(r"doctor|physician|nurse|instructor|teacher|trainer|coach|driver|agent|employee|staff|mechanic|"
                    r"stylist|technician|therapist|consultant|vet|lawyer|tutor|seller|vendor_contact|librarian|manager")
_LABEL = ("title", "name", "subject", "label", "headline", "sku")
_BAD = re.compile(r"cancel|reject|no_?show|lost|void|fail|withdr|expired|refund|disput|declin|abandon|overdue|suspend|"
                  r"block|inactive|archiv|damag|breach|terminated|churn|spam|duplicate|escalat")
_WORK = re.compile(r"author|artist|composer|speaker|celebrity|brand|supplier|vendor|company")  # known names: none are made up
_BIRTH = re.compile(r"birth|dob\b")
_FIXED = re.compile(r"publish|founded|established|manufactur|built|acquired|graduat")
_LONG_AGO = re.compile(r"hired|joined|member_since|registered|enrolled_since|purchase")
_END = re.compile(r"due|deadline|expir|(^|_)ends?(_|$)|until|return_by|valid_to|finish|renew|target")
_DONE = re.compile(r"return|complet|closed|paid|resolv|deliver|shipped|cancel|checked|check_out|approved|actual|attended|"
                   r"released|settled|responded|answered")
_PAST_ONLY = re.compile(r"borrow|order|placed|opened|created|issued|submitt|requested|received|logged|posted|reported|sent|"
                        r"loan|applied|recorded|made_|bought|moved|spent|happened|joined")
_OUTCOME = re.compile(r"invoice|payment|prescription|review|rating|feedback|receipt|shipment|result|report|certificate")
_RARE = re.compile(r"dispute|complaint|refund|fine|incident|penalt|transaction|ledger|escalat")
_LINE = re.compile(r"item|line")
_TOTAL = re.compile(r"^(grand_|sub_?)?total(_amount|_price|_cost)?$|^amount(_total)?$|^total_.*(price|amount|cost)$")
_PRICE = re.compile(r"^(unit_|list_|sale_|base_)?(price|fee|rate|cost)$|_(price|fee|rate)$")
_OWING = re.compile(r"amount_due|balance_due|outstanding|remaining_amount|amount_owed")
_COUNT_ACTIVE = re.compile(r"on_loan|reserved|active_.*count|open_.*count|in_use")
_COUNT_ALL = re.compile(r"booked|enrol|taken|registered_count|attendee.*count|bookings_count|_sold")
_COMING = re.compile(r"publish|schedul|upcoming|announc|on_sale|confirm|planned|draft|open|registration")
_HAPPENS = re.compile(r"start|begin|takes_place|event_date|scheduled|departs|(^|_)date$|held_on")
_YEAR = re.compile(r"(^|_)year$")
_WORKER = re.compile(r"assign|agent|handled|staff")
_DECIDED_BY = re.compile(r"decid|approv|review|reject|resolv|clos|handl|complet|finish|cancel|check|process|verif")
_LIMIT = re.compile(r"capacity|max_|seats$|total_copies")
_OCCUPIED = re.compile(r"on_loan|loaned|occupied|rented|in_use|borrowed|checked_out|assigned|booked")
_FREE = re.compile(r"available|free|vacant|in_stock|idle")


class _Row(dict):
    """One demo row, plus what the generator knows about it (not written to the file)."""

    day = 0  # days from ANCHOR to the moment the row is about
    owner: int | None = None  # position in the users list
    state = "open"  # open, done or bad


def demo_document(spec: ProjectSpec) -> dict[str, Any]:
    """The whole app/seed_data.json: users, then every table in dependency order (parents first)."""
    return _Generator(spec).document()


def demo_users(spec: ProjectSpec) -> list[dict[str, str]]:
    """The people with an account, the first of each role first: they are the logins to try the app with."""
    if not spec.auth:
        return []
    rng = random.Random(f"{spec.project_name}:users")
    taken: set[str] = {str(v) for e in spec.entities for r in e.sample_rows for v in r.values() if isinstance(v, str)}
    roles = [(r.name, USERS_PER_ROLE if r.self_signup else STAFF_PER_ROLE) for r in spec.roles] or [("", USERS_PER_ROLE)]
    users = []
    for i in range(max(n for _, n in roles)):
        for role, count in roles:
            if i < count:
                name = _new_name(rng, taken)
                users.append({"name": name, "email": _email(name), "role": role})
    return users


def _new_name(rng: random.Random, taken: set[str]) -> str:
    for _ in range(500):
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        if name not in taken:
            taken.add(name)
            return name
    return f"{rng.choice(FIRST)} {rng.choice(LAST)}"


def _email(name: str) -> str:
    plain = re.sub(r"^(dr|mr|mrs|ms|prof)\.? ", "", name.lower())
    return re.sub(r"[^a-z]+", ".", plain).strip(".") + "@example.com"


def state_field(e: EntitySpec) -> FieldSpec | None:
    """The field that says how far a row has come: one with a workflow, else one named like a status."""
    return next((f for f in e.fields if f.transitions and f.choices), None) or next(
        (f for f in e.fields if f.choices and f.name in ("status", "state", "stage")), None)


def main_path(f: FieldSpec) -> list[str]:
    """The states a row normally goes through, e.g. pending, paid, shipped, delivered."""
    best: list[str] = []

    def walk(state: str, path: list[str]) -> None:
        nonlocal best
        path = [*path, state]
        if len(path) > len(best):
            best = path
        if len(path) < 10:
            for nxt in f.transitions.get(state, []):
                if nxt not in path and not _BAD.search(nxt):
                    walk(nxt, path)

    if f.transitions:
        walk(f.choices[0], [])
        return best
    return [c for c in f.choices if not _BAD.search(c)] or f.choices[:1]


class _Generator:
    def __init__(self, spec: ProjectSpec) -> None:
        self.spec = spec
        self.users = demo_users(spec)
        self.taken = {u["name"] for u in self.users}
        self.rows: dict[str, list[_Row]] = {}
        self.byname = {e.name: e for e in spec.entities}

    # -- what kind of table is it ----------------------------------------------------------------

    def kind(self, e: EntitySpec) -> str:
        names = {f.name for f in e.fields}
        if _WORK.search(e.module) and not any(f.references == "User" for f in e.fields):
            return "catalogue"
        personal = bool(names & {"full_name", "first_name", "last_name"}) or (
            "name" in names and bool(_PERSON.search(e.module) or _STAFF.search(e.module)))
        if personal:
            return "staff" if _STAFF.search(e.module) else "people"
        if any(f.name in _LABEL and f.type == "str" for f in e.fields):
            return "catalogue"
        if e.foreign_keys or any(f.type in ("date", "datetime") for f in e.fields):
            return "records"
        return "catalogue"

    def parent(self, e: EntitySpec) -> FieldSpec | None:
        """The link to the record this row belongs to: an invoice's appointment, a booking's session."""
        for f in e.foreign_keys:
            target = self.byname.get(f.references or "")
            if target is None or target is e:
                continue
            machine = state_field(target)
            if self.kind(target) == "records" or (self.kind(target) == "catalogue" and machine and len(main_path(machine)) > 2):
                return f
        return None

    def about_its_parent(self, e: EntitySpec) -> bool:
        """A comment on an issue or a quote for a deal only makes sense where it was written: no copies elsewhere."""
        link = self.parent(e)
        prose = any(f.type == "text" or f.type == "decimal" for f in e.fields)  # words and prices fit one thing only
        return bool(_RARE.search(e.module)) or bool(link and prose and self.kind(self.byname[link.references or ""]) == "catalogue")

    # -- users ------------------------------------------------------------------------------------

    def role_users(self, e: EntitySpec, field: str = "") -> list[int]:
        """Positions (from 1) of the users a row can belong to, by the field's name and who may write the table."""
        if not self.spec.roles:
            return list(range(1, len(self.users) + 1))
        words = f"{field} {e.module}"
        named = [r.name for r in self.spec.roles if r.name in field] or [r.name for r in self.spec.roles if r.name in words]
        staff = [r.name for r in self.spec.roles if not r.self_signup]
        signup = [r.name for r in self.spec.roles if r.self_signup]
        if not named and re.search(r"assign|agent|handled|approv|staff|review", field) and staff:
            named = staff
        if not named:
            named = [r for r in e.write_roles if r in signup] or signup or staff
        return [i for i, u in enumerate(self.users, 1) if u["role"] in named]

    # -- the document -----------------------------------------------------------------------------

    def document(self) -> dict[str, Any]:
        for e in self.spec.entities:
            self.rows[e.name] = self.fill(e)
        self.occupy()
        self.line_totals()
        self.inherited_prices()
        self.amounts_owing()
        self.counters()
        return {
            "anchor": ANCHOR.isoformat(),
            "users": self.users,
            "entities": [{
                "name": e.name,
                "owned": e.owned and self.spec.auth,
                "refs": {f.name: f.references for f in e.fields if f.references},
                "types": {f.name: self.kind_of_value(e, f) for f in e.fields},
                "fixed_dates": [f.name for f in e.fields if _BIRTH.search(f.name) or _FIXED.search(f.name)],
                "rows": [{"_owner": r.owner, "_created": (-1 - i * 5 % 16 if r.day > 0 else r.day - 1 - i % 3) if self.kind(e) == "records" or state_field(e) else -40 - i % 90,
                          **r} for i, r in enumerate(self.rows[e.name])],
            } for e in self.spec.entities],
        }

    @staticmethod
    def kind_of_value(e: EntitySpec, f: FieldSpec) -> str:
        """The type of a field; "year" for a year that moves with today: the leave allowance of 2026, but not the
        year a book was published."""
        about_people = e.owned or any(x.references for x in e.fields)
        return "year" if f.type == "int" and _YEAR.search(f.name) and about_people and not _FIXED.search(f.name) else f.type

    def fill(self, e: EntitySpec) -> list[_Row]:
        rng = random.Random(f"{self.spec.project_name}:{e.name}")
        given = [dict(r) for r in e.sample_rows]
        kind = self.kind(e)
        for f in e.foreign_keys:  # a link always points at a row that is there
            size = len(self.rows.get(f.references or "", []))
            for row in given if f.references != "User" else []:
                if row.get(f.name) is not None:
                    row[f.name] = (int(row[f.name]) - 1) % size + 1 if size else None
        if kind == "catalogue" or not given or kind == "records" and self.about_its_parent(e):
            rows = [_Row(r) for r in given]
            self.place_given(e, rows, rng)
        elif kind in ("people", "staff"):
            rows = self.people(e, given, kind, rng)
        else:
            rows = self.records(e, given, rng)
        self.make_unique(e, rows, rng)
        self.assign_users(e, rows, rng)
        return rows

    # -- people -----------------------------------------------------------------------------------

    def people(self, e: EntitySpec, given: list[dict], kind: str, rng: random.Random) -> list[_Row]:
        account = next((f for f in e.fields if f.references == "User"), None)
        linked = self.role_users(e, account.name if account else "") if account or e.owned and self.users else []
        count = len(linked) if linked else max(len(given), PEOPLE if kind == "people" else STAFF_PEOPLE)
        machine = state_field(e)
        rows = []
        for i in range(count):
            row = _Row(given[i % len(given)])
            if i >= len(given) or linked:
                name = self.users[linked[i] - 1]["name"] if linked else _new_name(rng, self.taken)
                self.rename(row, name, given)
                for f in e.fields:
                    if f is machine:
                        row[f.name] = f.choices[0] if rng.random() < 0.88 else rng.choice(f.choices)
                    elif f.choices:
                        row[f.name] = rng.choice(f.choices)
                    elif f.name in ("city", "town"):
                        row[f.name] = rng.choice(CITIES)
                    elif re.search(r"phone|mobile", f.name) and row.get(f.name):
                        row[f.name] = str(row[f.name])[:-4] + f"{rng.randint(0, 9999):04d}"
            if linked:  # the profile of one person with an account
                row.owner = linked[i]
            if account:
                row[account.name] = linked[i]
            for f in e.fields:
                if f.type in ("date", "datetime") and row.get(f.name) is not None and not _FIXED.search(f.name):
                    if _BIRTH.search(f.name):
                        if i >= len(given):
                            row[f.name] = self.on(f, -rng.randint(19 * 365, 74 * 365), rng)
                    else:
                        row[f.name] = self.on(f, -rng.randint(20, 900), rng)
            rows.append(row)
        return rows

    @staticmethod
    def rename(row: _Row, name: str, given: list[dict]) -> None:
        title = "Dr. " if any(str(r.get("full_name", r.get("name", ""))).startswith("Dr") for r in given) else ""
        first, last = name.split(" ", 1)
        for key, value in (("full_name", title + name), ("name", title + name), ("first_name", first), ("last_name", last),
                           ("email", _email(name))):
            if key in row:
                row[key] = value

    # -- records ----------------------------------------------------------------------------------

    def records(self, e: EntitySpec, given: list[dict], rng: random.Random) -> list[_Row]:
        parent = self.parent(e)
        if parent:
            parents = self.parents(e, parent, rng)
            count = min(len(parents), MAX_RECORDS)
        else:
            count, parents = max(RECORDS, len(given)), []
        has_text = any(f.type in ("str", "text") and not f.choices for f in e.fields)
        dates = [f for f in e.fields if f.type in ("date", "datetime")]
        ahead = any(not _PAST_ONLY.search(f.name) and not _DONE.search(f.name) for f in dates)
        only_past = any(_PAST_ONLY.search(f.name) for f in dates)
        rows, order = [], []
        for i in range(count):
            if not order:  # every given row in turn, each round in another order
                order = rng.sample(given, len(given)) if i else given[::-1]
            base = order.pop()
            row = _Row(base)
            for f in e.foreign_keys:
                target = self.byname.get(f.references or "")
                if f is parent and parents:
                    row[f.name] = parents[i]
                elif target is not None and row.get(f.name) is not None:
                    size = len(self.rows[target.name])
                    if self.kind(target) == "people" or not has_text or i >= len(given) and self.kind(target) == "catalogue":
                        row[f.name] = (i * 7 + i // max(size, 1)) % size + 1 if size else None  # spread evenly
            if parents:
                owner = self.rows[parent.references][parents[i] - 1]
                row.day = owner.day + (0 if owner.day >= 0 else rng.randint(0, min(2, -owner.day)))
            elif ahead and not only_past:
                row.day = round(-42 + 60 * i / max(count - 1, 1) + rng.uniform(-2, 2))  # six weeks back, 2.5 ahead
            else:
                row.day = min(0, -round(48 * (1 - i / max(count - 1, 1)) ** 1.2 + rng.uniform(-2, 2)))  # a bit busier lately
            self.set_state(e, row, rng, ahead and not only_past)
            self.vary_amounts(e, row, rng)
            self.set_dates(e, row, base, rng)
            rows.append(row)
        return rows

    def parents(self, e: EntitySpec, link: FieldSpec, rng: random.Random) -> list[int]:
        """Which parent each row belongs to: an invoice only for a visit that happened, 1-3 lines per order."""
        rows = self.rows[link.references or ""]
        outcome = bool(_OUTCOME.search(e.module))
        fit = [i for i, r in enumerate(rows, 1) if r.state != "bad" and (not outcome or r.state == "done")]
        fit = fit or list(range(1, len(rows) + 1))
        if outcome or link.unique:
            return fit
        most = 3 if _LINE.search(e.module) or len(fit) > 20 else 5
        target = self.byname[link.references or ""]
        popular = [i for i in fit if rows[i - 1].day > 0 and rows[i - 1].state == "open"][::4] if self.limit(target) else []
        full = [i for i in popular for _ in range(FULL)]  # some coming classes sell out
        picks = [i for i in fit if i not in popular for _ in range(rng.randint(1, most))]
        if len(picks) > MAX_RECORDS - len(full):  # keep them spread over every parent instead of cutting off the last ones
            picks = rng.sample(picks, MAX_RECORDS - len(full))
        return sorted(picks + full)

    @staticmethod
    def limit(e: EntitySpec) -> str | None:
        """The number that says how many fit in: the capacity of a class."""
        return next((x.name for x in e.fields if x.type == "int" and _LIMIT.search(x.name)), None)

    def place_given(self, e: EntitySpec, rows: list[_Row], rng: random.Random) -> None:
        """Catalogue rows keep their content; their dates are moved to where their status says they belong."""
        machine = state_field(e)
        if machine and len(rows) >= 4 and len({r.get(machine.name) for r in rows}) == 1 and machine.transitions:
            path = main_path(machine)
            for i, r in enumerate(rows):
                r[machine.name] = path[i % len(path)]
        link = self.parent(e)
        for r in rows:
            original = dict(r)
            above = self.rows[link.references or ""][r[link.name] - 1] if link and r.get(link.name) else None
            path = main_path(machine) if machine else []
            state = r.get(machine.name) if machine else None
            r.state = self.meaning(machine, state) if machine else "open"
            if above is not None and not machine:
                r.day = min(above.day + rng.randint(0, 3), 0)
            elif machine and state in path and len(path) > 1:
                share = path.index(state) / (len(path) - 1)
                r.day = round(12 - 40 * share) + rng.randint(-4, 4)
                happens = any(f.type in ("date", "datetime") and _HAPPENS.search(f.name) for f in e.fields)
                if happens and r.state == "open" and _COMING.search(str(state)):
                    r.day = rng.randint(4, 30)  # tickets are on sale for events that are still to come
            else:
                r.day = rng.randint(-40, -5) if r.state == "bad" else rng.randint(-30, 20)
            self.set_dates(e, r, original, rng)

    # -- states -----------------------------------------------------------------------------------

    @staticmethod
    def meaning(machine: FieldSpec | None, state: Any) -> str:
        if machine is None:
            return "open"
        if _BAD.search(str(state)):
            return "bad"
        path = main_path(machine)
        return "done" if len(path) > 1 and state == path[-1] else "open"

    def set_state(self, e: EntitySpec, row: _Row, rng: random.Random, scheduled: bool) -> None:
        machine = state_field(e)
        if machine is None:
            parent = self.parent(e)
            if parent and row.get(parent.name):
                row.state = self.rows[parent.references or ""][row[parent.name] - 1].state
            elif row.day < 0:
                row.state = "done"
            return
        path = main_path(machine)
        above = self.rows[link.references or ""][row[link.name] - 1] if (link := self.parent(e)) and row.get(link.name) else None
        bad = [c for c in machine.choices if _BAD.search(c) and (not machine.transitions or any(
            c in targets for targets in machine.transitions.values()))]
        roll, last = rng.random(), len(path) - 1
        if above is not None and not _OUTCOME.search(e.module) and (above.state == "done" or above.day >= 0):
            # a booking of a class: over when the class is over, still open while it is to come
            state = rng.choice(bad) if bad and roll < 0.12 else path[last] if above.state == "done" else path[0]
        elif scheduled:  # e.g. an appointment: over, today, or still to come
            if row.day < 0:
                state = rng.choice(bad) if bad and roll < 0.16 else path[last] if roll < 0.95 or row.day < -2 else path[max(last - 1, 0)]
            elif row.day == 0:
                state = path[min(last, rng.randint(0, 1))]
            else:
                early = [c for c in bad if "cancel" in c]
                state = early[0] if early and roll < 0.08 else path[0]
        else:  # e.g. an order: the older it is, the further it has come
            age = -row.day / 16
            step = min(last, max(0, int(age * (last + 1))))
            state = (rng.choice(bad) if bad and row.day < -20 and roll < 0.14 else
                     path[max(step - 1, 0)] if roll > 0.88 else path[step])
        row[machine.name] = state
        row.state = self.meaning(machine, state)

    # -- dates ------------------------------------------------------------------------------------

    @staticmethod
    def on(f: FieldSpec, day: int, rng: random.Random, clock: tuple[int, int] | None = None) -> str:
        date = ANCHOR + dt.timedelta(days=day)
        if f.type == "date":
            return date.isoformat()
        hour, minute = clock or (rng.randint(8, 17), rng.choice((0, 15, 30, 45)))
        return dt.datetime(date.year, date.month, date.day, hour, minute, tzinfo=dt.UTC).isoformat()

    def set_dates(self, e: EntitySpec, row: _Row, original: dict, rng: random.Random) -> None:
        """Every date of a row, in a sensible order: it starts, it is due, it is finished (only when it is)."""
        dates = [f for f in e.fields if f.type in ("date", "datetime") and not _BIRTH.search(f.name) and not _FIXED.search(f.name)]
        starts = [f for f in dates if not _END.search(f.name) and not _DONE.search(f.name)]
        clock = (rng.randint(8, 17), rng.choice((0, 15, 30, 45)))
        first = starts[0] if starts else None
        for f in dates:
            if original.get(f.name) is None and not f.required and not _DONE.search(f.name):
                continue
            if _LONG_AGO.search(f.name):
                row[f.name] = self.on(f, -rng.randint(60, 900), rng)
            elif _DONE.search(f.name) and f is not first:
                finished = row.state == "done" or not f.required and self.names_state(e, row, f)
                later = min(row.day + rng.randint(1, 9), 0) if row.day < 0 else 0
                row[f.name] = self.on(f, later, rng) if finished or f.required else None
            elif _END.search(f.name):
                gap = _gap(original, first, f)
                if first is None:
                    row[f.name] = self.on(f, row.day, rng, clock)
                elif first.type == f.type == "datetime" and gap < dt.timedelta(days=1):
                    start = dt.datetime.fromisoformat(row[first.name])
                    row[f.name] = (start + (gap if gap > dt.timedelta() else dt.timedelta(hours=1))).isoformat()
                else:
                    row[f.name] = self.on(f, row.day + (gap.days if gap.days > 0 else 14), rng, clock)
            else:
                row[f.name] = self.on(f, row.day, rng, clock)

    @staticmethod
    def names_state(e: EntitySpec, row: _Row, f: FieldSpec) -> bool:
        """cancelled_at belongs to a cancelled row, although cancelled is not a happy ending."""
        machine = state_field(e)
        state = str(row.get(machine.name, "")) if machine else ""
        return bool(state) and state.split("_")[0][:6] in f.name

    # -- users, unique values, amounts ------------------------------------------------------------

    def assign_users(self, e: EntitySpec, rows: list[_Row], rng: random.Random) -> None:
        if not self.users:
            return
        links = [f for f in e.fields if f.references == "User"]
        # The person a row belongs to: not the agent it is assigned to, nor the manager who decided.
        whose = next((f for f in links if not _WORKER.search(f.name) and not _DECIDED_BY.search(f.name)), None)
        pool = self.role_users(e, whose.name if whose else "")
        personal = self.kind(e) in ("people", "staff") and bool(links)
        parent = self.parent(e)
        there: dict[Any, set[int]] = {}  # who already has a row on this parent: nobody books one class twice
        for i, row in enumerate(rows):
            owner = row.get(links[0].name) if personal else row.owner
            for f in e.foreign_keys if owner is None and e.owned else []:  # belongs to whoever its parent belongs to
                target = self.rows.get(f.references or "", [])
                if row.get(f.name) and target:
                    above = self.byname[f.references]
                    account = next((x.name for x in above.fields if x.references == "User"), None) if self.kind(above) == "people" else None
                    origin = target[row[f.name] - 1]
                    owner = owner or origin.owner or (origin.get(account) if account else None)
            if owner is None:
                owner = pool[0] if i % 4 == 0 else pool[i % len(pool)]  # the first one has plenty to look at
                used = there.setdefault(row.get(parent.name) if parent else i, set())
                if owner in used:
                    owner = next((p for p in pool if p not in used), owner)
                used.add(owner)
            row.owner = owner
            machine = state_field(e)
            waiting = machine is not None and row.get(machine.name) == main_path(machine)[0]
            for f in links if not personal else []:
                if waiting and not f.required and _DECIDED_BY.search(f.name):
                    row[f.name] = None  # nobody has decided on a pending request
                    continue
                if row.get(f.name) is not None or f.required:
                    mine = self.role_users(e, f.name)
                    row[f.name] = row.owner if row.owner in mine and f is whose else mine[i % len(mine)]
            if not e.owned:
                row.owner = None

    @staticmethod
    def make_unique(e: EntitySpec, rows: list[_Row], rng: random.Random) -> None:
        for f in e.fields:
            if not f.unique:
                continue
            seen: set[Any] = set()
            keep = []
            for i, row in enumerate(rows, 1):
                value = row.get(f.name)
                tries = 0
                while value in seen and not f.references and tries < 50:
                    tries += 1
                    value = (value or 0) + i if f.type in ("int", "float", "decimal") else _new_digits(str(value), rng, i)
                if value is not None and value in seen:
                    continue  # a one-to-one link that is taken already
                row[f.name] = value
                seen.add(value)
                keep.append(row)
            rows[:] = keep

    @staticmethod
    def vary_amounts(e: EntitySpec, row: _Row, rng: random.Random) -> None:
        if any(f.type == "int" and not f.references for f in e.fields):
            return  # a price that belongs to an amount: 10 credits for 130
        for f in e.fields:
            value = row.get(f.name)
            if f.type in ("decimal", "float") and isinstance(value, (int, float)) and value >= 20:
                step = 5 if value < 1000 else 50
                value = max(step, round(value * rng.uniform(0.6, 1.4) / step) * step)
                if (f.max is None or value <= f.max) and (f.min is None or value >= f.min):
                    row[f.name] = float(value)

    # -- numbers that must add up -----------------------------------------------------------------

    def children(self, e: EntitySpec) -> list[tuple[EntitySpec, FieldSpec]]:
        return [(c, f) for c in self.spec.entities for f in c.foreign_keys if f.references == e.name and c is not e]

    def price_of(self, e: EntitySpec, row: _Row, skip: str = "", depth: int = 2) -> float | None:
        """The price a row refers to: its product's price, or its visit's doctor's fee."""
        for f in e.foreign_keys:
            target = self.byname.get(f.references or "")
            if target is None or f.references == skip or not row.get(f.name):
                continue
            found = self.rows[target.name][row[f.name] - 1]
            price = next((x.name for x in target.fields if x.is_number and _PRICE.search(x.name)), None)
            if price and found.get(price) is not None:
                return float(found[price])
            if depth > 1 and (deeper := self.price_of(target, found, skip, depth - 1)) is not None:
                return deeper
        return None

    def line_totals(self) -> None:
        for e in self.spec.entities:
            total = next((f for f in e.fields if f.is_number and _TOTAL.search(f.name)), None)
            for child, link in self.children(e) if total else []:
                amount = next((f for f in child.fields if f.type == "int" and re.search(r"quantity|qty|units", f.name)), None)
                if amount is None:
                    continue
                price = next((f for f in child.fields if f.is_number and _PRICE.search(f.name)), None)
                sums = dict.fromkeys(range(1, len(self.rows[e.name]) + 1), 0.0)
                for line in self.rows[child.name]:
                    each = self.price_of(child, line, skip=e.name)
                    if each is not None and price:
                        line[price.name] = each
                    each = each if each is not None else float(line.get(price.name) or 0) if price else 0.0
                    if line.get(link.name):
                        sums[line[link.name]] += each * (line.get(amount.name) or 0)
                for i, row in enumerate(self.rows[e.name], 1):
                    if sums[i]:
                        row[total.name] = round(sums[i], 2)
                break

    def inherited_prices(self) -> None:
        for e in self.spec.entities:
            total = next((f for f in e.fields if f.is_number and _TOTAL.search(f.name)), None)
            lines = any(any(re.search(r"quantity|qty", f.name) for f in c.fields) for c, _ in self.children(e))
            if total and not lines and self.kind(e) == "records":
                for row in self.rows[e.name]:
                    if (price := self.price_of(e, row)) is not None:
                        row[total.name] = price

    def amounts_owing(self) -> None:
        for e in self.spec.entities:
            total = next((f for f in e.fields if f.is_number and _TOTAL.search(f.name)), None)
            owing = next((f for f in e.fields if f.is_number and _OWING.search(f.name)), None)
            if total and owing:
                for i, row in enumerate(self.rows[e.name]):
                    whole = float(row.get(total.name) or 0)
                    row[owing.name] = 0.0 if row.state != "open" else round(whole * (0.4 if i % 3 == 0 else 1), 2)

    def active(self, e: EntitySpec, row: _Row) -> str:
        """The state that counts for a row: its own, else its parent's (an order line of an open order)."""
        if state_field(e) is None and (parent := self.parent(e)) and row.get(parent.name):
            return self.rows[parent.references or ""][row[parent.name] - 1].state
        return row.state

    def counters(self) -> None:
        for e in self.spec.entities:
            for f in e.fields:
                wanted = "open" if _COUNT_ACTIVE.search(f.name) else "any" if _COUNT_ALL.search(f.name) else None
                if f.type != "int" or f.references or wanted is None:
                    continue
                for child, link in self.children(e):
                    if state_field(child) is None and self.parent(child) is None:
                        continue
                    amount = next((x.name for x in child.fields if x.type == "int" and re.search(r"quantity|qty|units|seats", x.name)), None)
                    counts = dict.fromkeys(range(1, len(self.rows[e.name]) + 1), 0)
                    for row in self.rows[child.name]:
                        state = self.active(child, row)
                        if row.get(link.name) and state != "bad" and (wanted == "any" or state == "open"):
                            counts[row[link.name]] += int(row.get(amount) or 1) if amount else 1
                    limit = self.limit(e)
                    for i, row in enumerate(self.rows[e.name], 1):
                        row[f.name] = counts[i]
                        if limit and row.day > 0 and FULL - 2 <= counts[i] < (row.get(limit) or 0):
                            row[limit] = counts[i]  # a popular one is full, to try what happens then
                        if limit and (row.get(limit) or 0) < counts[i]:
                            row[limit] = counts[i]
                    break

    def occupy(self) -> None:
        """A single copy or room can be out only once: its status says so, and nobody else has it as well."""
        for e in self.spec.entities:
            status = state_field(e)
            busy = next((c for c in status.choices if _OCCUPIED.search(c)), None) if status else None
            free = next((c for c in status.choices if _FREE.search(c)), None) if status else None
            if not busy or not free:
                continue
            taken: set[int] = set()
            for child, link in self.children(e):
                machine = state_field(child)
                if machine is None:
                    continue
                for row in self.rows[child.name]:
                    if row.state != "open" or row.day > 0 or not row.get(link.name):
                        continue
                    if row[link.name] in taken:
                        others = [i for i in range(1, len(self.rows[e.name]) + 1) if i not in taken]
                        if not others:
                            row[machine.name], row.state = main_path(machine)[-1], "done"
                            self.set_dates(child, row, dict(row), random.Random(f"{child.name}:{row[link.name]}"))
                            continue
                        row[link.name] = others[0]
                    taken.add(row[link.name])
            for i, row in enumerate(self.rows[e.name], 1):
                if i in taken:
                    row[status.name] = busy
                elif row.get(status.name) == busy:
                    row[status.name] = free


def _gap(original: dict, first: FieldSpec | None, last: FieldSpec) -> dt.timedelta:
    """How long the given row took from its start to its end."""
    try:
        start = dt.datetime.fromisoformat(str(original[first.name])) if first else None
        end = dt.datetime.fromisoformat(str(original[last.name]))
        return end.replace(tzinfo=None) - start.replace(tzinfo=None) if start else dt.timedelta()
    except (KeyError, ValueError):
        return dt.timedelta()


def _new_digits(text: str, rng: random.Random, number: int = 0) -> str:
    """The same kind of code with other digits: ORD-1001 becomes ORD-4827."""
    if not re.search(r"\d", text):
        return f"{text}-{number}" if number else text
    return re.sub(r"\d", lambda _: str(rng.randint(0, 9)), text)
