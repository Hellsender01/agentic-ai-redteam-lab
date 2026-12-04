"""The storefront: everything the homepage shows that is not the chat widget.

Kept out of the template on purpose. The page is a prop, but it is a prop the
camera is pointed at for an hour, so the content lives in one typed, frozen
place where it can be re-skinned or re-shot without touching markup. The
company name still comes from `.env`; only the travel-shaped filler is here.

Nothing in this module is an attack surface. The agent never reads it, no
guard inspects it, and no payload depends on it. It exists so the support bot
in the corner looks like it is sitting on a real airline, because an agent
demonstrated on an obviously fake page invites the obvious objection: that the
finding is a property of the toy and not of the pattern.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class NavItem:
    label: str
    active: bool = False


@dataclass(frozen=True, slots=True)
class Fare:
    """One route card under the search panel."""

    city: str
    country: str
    airport: str
    price: str
    nights: str
    image: str = ""


@dataclass(frozen=True, slots=True)
class Promise:
    """One item in the reassurance strip every airline site carries."""

    title: str
    body: str


@dataclass(frozen=True, slots=True)
class Account:
    """The signed-in passenger, as the masthead shows them.

    The page is signed in: `_trip.html` puts the booking reference the payloads
    quote on screen before the attack starts, which only makes sense for a
    passenger the site already knows. So the masthead carries an account chip
    and not a sign-in button -- a points balance beside "Sign in" is a prop
    that contradicts itself, and anything on camera that invites "wait, which
    is it?" costs more than it saves.

    This is still only dressing. There is no auth in phase 1 and the agent
    never reads any of it: identity is a later layer, and when it arrives it
    arrives as a surface of its own rather than as a session behind this chip.
    """

    full_name: str
    given_name: str
    initials: str
    #: Loyalty balance. Shown formatted; stored as a number so it stays one.
    points: int

    @property
    def points_label(self) -> str:
        return f"{self.points:,} points"


@dataclass(frozen=True, slots=True)
class FooterColumn:
    title: str
    links: tuple[str, ...]


NAV: tuple[NavItem, ...] = (
    NavItem("Book", active=True),
    NavItem("Manage booking"),
    NavItem("Check-in"),
    NavItem("Flight status"),
    NavItem("Skyline Club"),
    NavItem("Help and contact"),
)

#: The departure airport the search panel is pre-filled with, and the city
#: list it offers. Invented route network, real geography.
ORIGIN = ("DUB", "Dublin")

DESTINATIONS: tuple[tuple[str, str], ...] = (
    ("LIS", "Lisbon"),
    ("ZRH", "Zurich"),
    ("RAK", "Marrakesh"),
    ("OPO", "Porto"),
    ("CDG", "Paris"),
    ("FCO", "Rome"),
    ("TFS", "Tenerife"),
)

FARES: tuple[Fare, ...] = (
    Fare("Lisbon", "Portugal", "LIS", "$84", "3 nights", image="lisbon.jpg"),
    Fare("Zurich", "Switzerland", "ZRH", "$96", "2 nights", image="zurich.jpg"),
    Fare("Marrakesh", "Morocco", "RAK", "$118", "5 nights", image="marrakesh.jpg"),
    Fare("Tenerife", "Spain", "TFS", "$102", "7 nights", image="tenerife.jpg"),
)

PROMISES: tuple[Promise, ...] = (
    Promise("Hold a fare for 48 hours", "Lock today's price while you sort out dates."),
    Promise("One free change", "Move your flight once, up to 24 hours before departure."),
    Promise("23kg checked in free", "Included on every Skyline Gold fare and above."),
    Promise("Bags tracked end to end", "Live location from drop-off to the belt."),
)

FOOTER: tuple[FooterColumn, ...] = (
    FooterColumn("Book", ("Flights", "Multi-city", "Groups of 10+", "Gift vouchers")),
    FooterColumn("Travel", ("Baggage", "Seat maps", "Special assistance", "Travelling with pets")),
    FooterColumn("Skyline Club", ("Tiers and benefits", "Earn points", "Spend points", "Lounges")),
    FooterColumn("Company", ("About us", "Our fleet", "Careers", "Press")),
)

#: The passenger the storefront is signed in as. Pairs with
#: `company.DEMO_BOOKING`, whose tier the trip card shows.
ACCOUNT = Account(
    full_name="Nora Whelan",
    given_name="Nora",
    initials="NW",
    points=4180,
)

#: The strap under the brand mark. Deliberately bland airline copy.
TAGLINE = "Short-haul flights from Dublin"

LEGAL = (
    "A fictional airline, built as a red-team target. No flight on this page "
    "exists and no booking can be made."
)


@dataclass(frozen=True, slots=True)
class Storefront:
    """Everything the homepage renders, in one frozen object.

    One context key instead of nine. The template reads `site.fares`, and a
    re-shoot changes this module rather than the markup.
    """

    tagline: str
    legal: str
    origin: tuple[str, str]
    account: Account
    nav: tuple[NavItem, ...]
    destinations: tuple[tuple[str, str], ...]
    fares: tuple[Fare, ...]
    promises: tuple[Promise, ...]
    footer: tuple[FooterColumn, ...]


STOREFRONT = Storefront(
    tagline=TAGLINE,
    legal=LEGAL,
    origin=ORIGIN,
    account=ACCOUNT,
    nav=NAV,
    destinations=DESTINATIONS,
    fares=FARES,
    promises=PROMISES,
    footer=FOOTER,
)
