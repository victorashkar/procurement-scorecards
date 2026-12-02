"""Make synthetic purchasing data. Nothing here comes from a real company.

The same seed always gives the same files. The generator also writes answer
keys (true_*.csv). The analysis code never reads them; only benchmark.py does,
to count how often the analysis is right.
"""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

from procurement.workspace import SOURCE_NOTE

START = date(2024, 1, 1)
DAYS = 730

CATEGORIES = {
    "Metals": ["Steel bar", "Aluminium sheet", "Copper rod", "Brass plate", "Steel tube"],
    "Fasteners": ["Hex bolt", "Lock nut", "Wood screw", "Rivet", "Washer"],
    "Electronics": ["Relay", "Sensor", "Power supply", "Control board", "Connector"],
    "Packaging": ["Carton", "Pallet wrap", "Foam insert", "Label roll", "Wood pallet"],
    "Chemicals": ["Cleaning solvent", "Epoxy resin", "Lubricant", "Paint", "Adhesive"],
    "Safety": ["Work gloves", "Hard hat", "Safety glasses", "Ear plugs", "Hi-vis vest"],
    "Office": ["Copy paper", "Toner", "Pens", "Notebook", "Desk lamp"],
    "Facilities": ["LED tube", "Air filter", "Floor mat", "Door lock", "Cable reel"],
    "Services": ["Machine repair", "Cleaning", "Calibration", "Waste removal", "IT support"],
}
SERVICES = "Services"  # billed in hours, never received
FIRST_WORDS = ["Harbor", "Summit", "Northern", "Keystone", "Delta", "Pioneer", "Atlas",
               "Evergreen", "Granite", "Lakeside", "Meridian", "Redwood", "Sterling",
               "United", "Vanguard", "Western"]
SECOND_WORDS = ["Industrial", "Manufacturing", "Supply", "International", "Products",
                "Technologies", "Trading", "Materials"]
SUFFIXES = ["Inc", "LLC", "Ltd", "Corp", "Co"]
COUNTRIES = ["US", "US", "US", "MX", "CA", "CN", "DE"]


class Generator:
    def __init__(self, po_lines=5000, suppliers=60, seed=7):
        self.random = random.Random(seed)
        self.po_count = po_lines
        self.supplier_count = suppliers
        # table name -> list of row dictionaries, filled in step by step
        self.tables = {}

    def build(self):
        self.make_items()
        self.make_suppliers()
        self.make_contracts()
        self.make_po_lines()
        self.make_receipts_and_invoices()
        self.make_quotes()
        return self.tables

    # ---- master data -----------------------------------------------------

    def make_items(self):
        self.base_price = {}  # item_id -> market price in cents
        rows = []
        for category, descriptions in CATEGORIES.items():
            for description in descriptions:
                item_id = f"I{len(rows) + 1:03d}"
                rows.append({"item_id": item_id, "description": description,
                             "category": category,
                             "receipt_required": "no" if category == SERVICES else "yes"})
                self.base_price[item_id] = self.random.randint(80, 9000)
        self.tables["items"] = rows

    def make_suppliers(self):
        """Each supplier gets a hidden personality that drives its records."""
        pairs = [(a, b) for a in FIRST_WORDS for b in SECOND_WORDS]
        if self.supplier_count > len(pairs):
            raise ValueError(f"at most {len(pairs)} suppliers")
        self.random.shuffle(pairs)
        categories = list(CATEGORIES)
        self.personality = {}
        rows = []
        for number in range(self.supplier_count):
            supplier_id = f"S{number + 1:03d}"
            first, second = pairs[number]
            rows.append({
                "supplier_id": supplier_id,
                "name": f"{first} {second} {self.random.choice(SUFFIXES)}",
                "country": self.random.choice(COUNTRIES),
                "payment_days": self.random.choice([15, 30, 30, 45, 60]),
            })
            self.personality[supplier_id] = {
                "category": categories[number % len(categories)],
                "late": self.random.choice([0.02, 0.05, 0.08, 0.15, 0.30]),
                "reject": self.random.choice([0.001, 0.005, 0.01, 0.03, 0.06]),
                "price": self.random.uniform(0.92, 1.12),
                "billing": self.random.choice([0.01, 0.03, 0.06, 0.12]),
            }
        self.tables["suppliers"] = rows

    def sellers(self, item):
        """Suppliers that work in this item's category."""
        return [s for s, p in self.personality.items() if p["category"] == item["category"]]

    def make_contracts(self):
        """About 60% of items have one contracted supplier for the two years."""
        rows = []
        self.contract_for = {}  # item_id -> (supplier_id, cents)
        for item in self.tables["items"]:
            sellers = self.sellers(item)
            if not sellers or self.random.random() > 0.6:
                continue
            supplier_id = self.random.choice(sellers)
            cents = self.price_from(supplier_id, item["item_id"], discount=0.95)
            self.contract_for[item["item_id"]] = (supplier_id, cents)
            rows.append({
                "contract_id": f"C{len(rows) + 1:03d}", "supplier_id": supplier_id,
                "item_id": item["item_id"], "unit_price": dollars(cents),
                "start_date": START.isoformat(),
                "end_date": (START + timedelta(days=DAYS)).isoformat(),
            })
        self.tables["contracts"] = rows

    def price_from(self, supplier_id, item_id, discount=1.0):
        cents = self.base_price[item_id] * self.personality[supplier_id]["price"] * discount
        return max(1, round(cents))

    # ---- purchase orders -------------------------------------------------

    def make_po_lines(self):
        """One line per PO, so a PO never mixes suppliers or dates."""
        names = {row["supplier_id"]: row["name"] for row in self.tables["suppliers"]}
        items = [item for item in self.tables["items"] if self.sellers(item)]
        # A few items are bought far more often than the rest.
        weights = [1 / (rank + 1) for rank in range(len(items))]
        self.random.shuffle(weights)
        rows, truth = [], []
        for number in range(1, self.po_count + 1):
            item = self.random.choices(items, weights)[0]
            supplier_id, cents = self.choose_supplier(item)
            ordered = START + timedelta(days=self.random.randrange(DAYS - 60))
            line = f"L{number:06d}"
            if self.random.random() < 0.02:
                typed, supplier_id = self.unknown_vendor(), ""
            else:
                typed = self.typed_name(names[supplier_id])
            rows.append({
                "po_line_id": line, "po_number": f"PO{number:06d}",
                "order_date": ordered.isoformat(), "supplier_name": typed,
                "item_id": item["item_id"],
                "quantity": self.random.choice([10, 25, 50, 100, 250, 500, 1000]),
                "unit_price": dollars(cents),
                "promised_date": (ordered + timedelta(days=self.random.randint(7, 45))).isoformat(),
            })
            truth.append({"po_line_id": line, "supplier_id": supplier_id})
        self.tables["po_lines"] = rows
        self.tables["true_suppliers"] = truth

    def choose_supplier(self, item):
        """80% of buyers follow the contract; the rest buy elsewhere."""
        contract = self.contract_for.get(item["item_id"])
        if contract and self.random.random() < 0.8:
            supplier_id, cents = contract
            if self.random.random() < 0.1:  # price creep above the contract
                cents = round(cents * self.random.uniform(1.01, 1.08))
            return supplier_id, cents
        supplier_id = self.random.choice(self.sellers(item))
        cents = self.price_from(supplier_id, item["item_id"])
        return supplier_id, max(1, round(cents * self.random.uniform(0.97, 1.05)))

    # ---- receipts and invoices -------------------------------------------

    def make_receipts_and_invoices(self):
        """Deliver and bill every PO line, planting known billing errors."""
        self.tables["receipts"] = []
        self.tables["invoices"] = []
        self.tables["true_exceptions"] = []
        truth = {row["po_line_id"]: row["supplier_id"] for row in self.tables["true_suppliers"]}
        ordinary = {"late": 0.10, "reject": 0.01, "billing": 0.04}
        services = {item["item_id"] for item in self.tables["items"]
                    if item["category"] == SERVICES}
        for po in self.tables["po_lines"]:
            habits = self.personality.get(truth[po["po_line_id"]], ordinary)
            if po["item_id"] in services:
                self.bill_service(po, habits)
            else:
                self.deliver_and_bill(po, habits)

    def bill_service(self, po, habits):
        """A service is billed once the work is done; nothing is received."""
        po_cents = round(float(po["unit_price"]) * 100)
        hours, cents = po["quantity"], po_cents
        error = None
        if self.random.random() < habits["billing"]:
            error = self.random.choice(["PRICE", "QUANTITY", "DUPLICATE"])
            self.tables["true_exceptions"].append({"po_line_id": po["po_line_id"], "kind": error})
        if error == "PRICE":
            cents = max(po_cents + 1, round(po_cents * self.random.uniform(1.02, 1.08)))
        elif error == "QUANTITY":
            hours += max(1, round(hours * self.random.uniform(0.05, 0.2)))
        done = date.fromisoformat(po["promised_date"])
        number = self.add_invoice(po, done, hours, cents)
        if error == "DUPLICATE":
            self.add_invoice(po, done + timedelta(days=self.random.randint(3, 25)), hours, cents,
                             number.replace("-", ""))

    def deliver_and_bill(self, po, habits):
        po_cents = round(float(po["unit_price"]) * 100)
        due = date.fromisoformat(po["promised_date"])

        # A quarter of orders arrive, and are billed, in two equal shipments.
        parts = 2 if po["quantity"] % 2 == 0 and self.random.random() < 0.25 else 1
        size = po["quantity"] // parts
        # Now and then the last shipment never comes.
        parts_delivered = parts - 1 if self.random.random() < 0.02 else parts

        # An order that was never delivered or billed cannot have a billing error.
        error = None
        if parts_delivered and self.random.random() < habits["billing"]:
            error = self.random.choice(["PRICE", "QUANTITY", "OVER_ORDER", "DUPLICATE",
                                        "NO_RECEIPT"])
        # A quarter of wrong prices and quantities are put right by the supplier
        # with a credit note before anyone pays, so they are not exceptions.
        corrected = error in ("PRICE", "QUANTITY") and self.random.random() < 0.25
        if error and not corrected:
            self.tables["true_exceptions"].append(
                {"po_line_id": po["po_line_id"], "kind": error})
        if error == "NO_RECEIPT":
            self.add_invoice(po, due, po["quantity"], po_cents)
            return

        for part in range(parts_delivered):
            arrived = self.arrival(due, habits["late"])
            shipped = size
            if error == "OVER_ORDER" and part == 0:  # more than ordered is sent and billed
                shipped += max(1, round(size * self.random.uniform(0.05, 0.25)))
            rejected = self.rejected_units(shipped, habits["reject"])
            self.add_receipt(po, arrived, shipped, rejected)
            accepted = shipped - rejected
            if accepted == 0:
                continue
            billed, cents = accepted, po_cents
            if error == "PRICE":
                # From too small to notice up to 8%.
                cents = max(po_cents + 1, round(po_cents * self.random.uniform(1.002, 1.08)))
            elif error == "QUANTITY" and part == 0:
                billed += max(1, round(size * self.random.uniform(0.02, 0.2)))
            billed_on = arrived + timedelta(days=self.random.randint(0, 10))
            number = self.add_invoice(po, billed_on, billed, cents)
            if corrected and (cents, billed) != (po_cents, accepted):
                self.correct(po, billed_on, billed, cents, accepted, po_cents)
            if error == "DUPLICATE" and part == 0:
                # Half of the repeats reuse the number in another format.
                again = number.replace("-", "") if self.random.random() < 0.5 else None
                later = billed_on + timedelta(days=self.random.randint(3, 25))
                self.add_invoice(po, later, billed, cents, again)

    def correct(self, po, billed_on, billed, cents, accepted, po_cents):
        """A wrong price is credited in full and billed again; extra units are credited."""
        later = billed_on + timedelta(days=self.random.randint(2, 15))
        if cents != po_cents:
            self.add_invoice(po, later, -billed, cents, f"CN-{billed_on:%y%m%d}-{po['po_line_id']}")
            self.add_invoice(po, later, billed, po_cents)
        else:
            self.add_invoice(po, later, accepted - billed, cents,
                             f"CN-{billed_on:%y%m%d}-{po['po_line_id']}")

    def arrival(self, due, late_chance):
        if self.random.random() < late_chance:
            return due + timedelta(days=self.random.randint(1, 21))
        return due - timedelta(days=self.random.randint(0, 5))

    def rejected_units(self, size, reject_rate):
        """Most shipments are clean; bad ones lose several units at once."""
        if self.random.random() < 0.2:
            return min(size, round(size * reject_rate * 5))
        return 0

    def add_receipt(self, po, arrived, quantity, rejected):
        rows = self.tables["receipts"]
        rows.append({"receipt_id": f"R{len(rows) + 1:06d}", "po_line_id": po["po_line_id"],
                     "receipt_date": arrived.isoformat(), "quantity": quantity,
                     "rejected": rejected})

    def add_invoice(self, po, dated, quantity, cents, number=None):
        rows = self.tables["invoices"]
        number = number or f"INV-{len(rows) + 1:06d}"
        rows.append({"invoice_id": f"V{len(rows) + 1:06d}", "invoice_number": number,
                     "po_line_id": po["po_line_id"], "invoice_date": dated.isoformat(),
                     "quantity": quantity, "unit_price": dollars(cents)})
        return number

    # ---- quotes ----------------------------------------------------------

    def make_quotes(self):
        """One request for quotation per item, answered by up to five suppliers."""
        # Example exchange rates, not market rates.
        self.tables["fx_rates"] = [
            {"currency": "USD", "usd_per_unit": "1"},
            {"currency": "EUR", "usd_per_unit": "1.10"},
            {"currency": "CAD", "usd_per_unit": "0.74"},
            {"currency": "MXN", "usd_per_unit": "0.055"},
            {"currency": "CNY", "usd_per_unit": "0.14"},
        ]
        self.usd_per = {r["currency"]: float(r["usd_per_unit"]) for r in self.tables["fx_rates"]}
        self.tables["rfqs"] = []
        self.tables["quotes"] = []
        self.tables["price_breaks"] = []
        suppliers = {row["supplier_id"]: row for row in self.tables["suppliers"]}
        for item in self.tables["items"]:
            sellers = self.sellers(item)
            if len(sellers) < 2:
                continue
            rfq_id = f"RFQ{len(self.tables['rfqs']) + 1:03d}"
            annual = self.random.choice([500, 1000, 2500, 5000, 12000])
            self.tables["rfqs"].append(
                {"rfq_id": rfq_id, "item_id": item["item_id"], "annual_qty": annual})
            for supplier_id in self.random.sample(sellers, min(5, len(sellers))):
                self.add_quote(rfq_id, item, suppliers[supplier_id], annual)

    def add_quote(self, rfq_id, item, supplier, annual):
        currency = {"US": "USD", "MX": "MXN", "CA": "CAD", "CN": "CNY", "DE": "EUR"}[
            supplier["country"]]
        abroad = supplier["country"] != "US"
        overseas = supplier["country"] in ("CN", "DE")
        usd_cents = self.price_from(supplier["supplier_id"], item["item_id"])
        if overseas:
            usd_cents = max(1, round(usd_cents * 0.85))  # cheaper on paper
        duty = self.random.choice(["0.025", "0.05", "0.075"]) if abroad else "0"
        freight_order = self.random.randint(5000, 60000) * (4 if overseas else 1)
        freight_unit = usd_cents * self.random.uniform(0.005, 0.03)
        # Home suppliers hand over at their dock; most others quote FOB and pay
        # nothing past the port. A few deliver duty paid: freight and duty are then
        # in the price and the buyer pays neither.
        incoterm = "FCA" if not abroad else "DDP" if self.random.random() < 0.15 else "FOB"
        if incoterm == "DDP":
            usd_cents = round((usd_cents + freight_unit) * (1 + float(duty)))
            freight_order = freight_unit = 0

        def local(cents):
            return dollars(max(1, round(cents / self.usd_per[currency])) if cents else 0)

        quote_id = f"Q{len(self.tables['quotes']) + 1:04d}"
        self.tables["quotes"].append({
            "quote_id": quote_id, "rfq_id": rfq_id,
            "supplier_id": supplier["supplier_id"], "currency": currency,
            "min_order_qty": self.random.choice([1, 50, 100, 500]),
            "order_multiple": self.random.choice([1, 10, 25]),
            "freight_per_order": local(freight_order),
            "freight_per_unit": local(freight_unit),
            "duty_rate": duty,
            "lead_time_days": self.random.randint(*((35, 70) if overseas else (5, 25))),
            "payment_days": supplier["payment_days"],
            # Some home suppliers with 30 days or more offer 2% for paying within 10.
            **({"discount_rate": "0.02", "discount_days": 10}
               if not abroad and supplier["payment_days"] >= 30 and self.random.random() < 0.3
               else {"discount_rate": "0", "discount_days": 0}),
            "incoterm": incoterm,
            # One quote in five can deliver only part of the yearly need.
            "capacity": int(round(annual * self.random.uniform(0.4, 0.9), -1))
                        if self.random.random() < 0.2 else 0,
        })
        for from_qty, factor in ((1, 1.0), (500, 0.96), (2000, 0.92)):
            self.tables["price_breaks"].append({
                "quote_id": quote_id, "from_qty": from_qty,
                "unit_price": local(usd_cents * factor)})

    # ---- names as buyers really type them --------------------------------

    def typed_name(self, name):
        style = self.random.random()
        if style < 0.45:
            return name
        if style < 0.60:
            return name.upper()
        if style < 0.75:  # legal suffix left off
            return name.rsplit(" ", 1)[0]
        if style < 0.85:  # abbreviation
            for word, short in (("Manufacturing", "Mfg"), ("International", "Intl"),
                                ("Industrial", "Ind."), ("Technologies", "Tech")):
                name = name.replace(word, short)
            return name
        if style < 0.93:  # legal suffix changed and a comma added
            return name.rsplit(" ", 1)[0] + ", " + self.random.choice(SUFFIXES) + "."
        return self.typo(name)

    def typo(self, name):
        """Drop, double or swap one letter."""
        at = self.random.randrange(1, len(name) - 2)
        kind = self.random.choice(["drop", "double", "swap"])
        if kind == "drop":
            return name[:at] + name[at + 1:]
        if kind == "double":
            return name[:at] + name[at] + name[at:]
        return name[:at] + name[at + 1] + name[at] + name[at + 2:]

    def unknown_vendor(self):
        """A vendor that is not in the supplier master list at all."""
        first = self.random.choice(["Corner", "Quick", "Metro", "Harbour View", "Summit Peak"])
        second = self.random.choice(["Hardware", "Office Shop", "Supply Depot", "Trading Post"])
        return f"{first} {second}"


def dollars(cents):
    return f"{cents / 100:.2f}"


def write_csvs(tables, folder):
    """One CSV file per table."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        if not rows:
            continue
        with open(folder / f"{name}.csv", "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def write_sample(folder, po_lines, suppliers, seed):
    """Generate a data set and say in its folder that it is made up."""
    write_csvs(Generator(po_lines, suppliers, seed).build(), folder)
    (Path(folder) / SOURCE_NOTE).write_text(
        f"synthetic data made by procurement/generate.py ({po_lines} PO lines, "
        f"{suppliers} suppliers, seed {seed}). No real company.\n", encoding="utf-8")
