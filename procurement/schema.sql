-- Raise this number with every change of the tables; db.py refuses other versions.
PRAGMA user_version = 7;

-- Money columns end in _cents and hold whole cents. Dates are ISO text.

CREATE TABLE suppliers (
    supplier_id   TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    country       TEXT NOT NULL,
    payment_days  INTEGER NOT NULL
);

-- A service (cleaning, repairs) has no goods receipt: its bills are matched
-- with the order alone (two-way match).
CREATE TABLE items (
    item_id           TEXT PRIMARY KEY,
    description       TEXT NOT NULL,
    category          TEXT NOT NULL,
    receipt_required  INTEGER NOT NULL DEFAULT 1
);

-- An agreed price for one item from one supplier between two dates.
CREATE TABLE contracts (
    contract_id       TEXT PRIMARY KEY,
    supplier_id       TEXT NOT NULL REFERENCES suppliers,
    item_id           TEXT NOT NULL REFERENCES items,
    unit_price_cents  INTEGER NOT NULL,
    start_date        TEXT NOT NULL,
    end_date          TEXT NOT NULL
);

-- supplier_name is what the buyer typed. supplier_id stays NULL until
-- names.py links the typed name to the supplier master list.
CREATE TABLE po_lines (
    po_line_id        TEXT PRIMARY KEY,
    po_number         TEXT NOT NULL,
    order_date        TEXT NOT NULL,
    supplier_name     TEXT NOT NULL,
    supplier_id       TEXT REFERENCES suppliers,
    item_id           TEXT NOT NULL REFERENCES items,
    quantity          INTEGER NOT NULL,
    unit_price_cents  INTEGER NOT NULL,
    promised_date     TEXT NOT NULL
);

CREATE TABLE receipts (
    receipt_id    TEXT PRIMARY KEY,
    po_line_id    TEXT NOT NULL REFERENCES po_lines,
    receipt_date  TEXT NOT NULL,
    quantity      INTEGER NOT NULL,
    rejected      INTEGER NOT NULL CHECK (rejected <= quantity)
);

CREATE TABLE invoices (
    invoice_id        TEXT PRIMARY KEY,
    invoice_number    TEXT NOT NULL,
    po_line_id        TEXT NOT NULL REFERENCES po_lines,
    invoice_date      TEXT NOT NULL,
    quantity          INTEGER NOT NULL,
    unit_price_cents  INTEGER NOT NULL
);

-- A request for quotation: "we need this many of this item per year".
CREATE TABLE rfqs (
    rfq_id      TEXT PRIMARY KEY,
    item_id     TEXT NOT NULL REFERENCES items,
    annual_qty  INTEGER NOT NULL
);

-- Amounts in a quote are in the quote's own currency.
CREATE TABLE quotes (
    quote_id                TEXT PRIMARY KEY,
    rfq_id                  TEXT NOT NULL REFERENCES rfqs,
    supplier_id             TEXT NOT NULL REFERENCES suppliers,
    currency                TEXT NOT NULL REFERENCES fx_rates,
    min_order_qty           INTEGER NOT NULL,
    order_multiple          INTEGER NOT NULL,
    freight_order_cents     INTEGER NOT NULL,
    freight_unit_cents      INTEGER NOT NULL,
    duty_rate               TEXT NOT NULL,
    lead_time_days          INTEGER NOT NULL,
    payment_days            INTEGER NOT NULL,
    -- "2/10 net 30": discount 0.02 if paid within 10 days, else 30 days to pay.
    discount_rate           TEXT NOT NULL DEFAULT '0',
    discount_days           INTEGER NOT NULL DEFAULT 0,
    incoterm                TEXT NOT NULL DEFAULT 'FCA',
    -- Most units a year the supplier can deliver; 0 means no limit was given.
    capacity                INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE price_breaks (
    quote_id          TEXT NOT NULL REFERENCES quotes,
    from_qty          INTEGER NOT NULL,
    unit_price_cents  INTEGER NOT NULL,
    PRIMARY KEY (quote_id, from_qty)
);

CREATE TABLE fx_rates (
    currency      TEXT PRIMARY KEY,
    usd_per_unit  TEXT NOT NULL
);

CREATE INDEX po_lines_by_supplier ON po_lines (supplier_id);
CREATE INDEX po_lines_by_typed_name ON po_lines (supplier_name);
CREATE INDEX receipts_by_line ON receipts (po_line_id);
CREATE INDEX invoices_by_line ON invoices (po_line_id);
CREATE INDEX contracts_by_item ON contracts (item_id);

-- What happened during the load, so it can still be read afterwards.
CREATE TABLE load_source (
    description  TEXT NOT NULL
);

CREATE TABLE rejected_rows (
    file    TEXT NOT NULL,
    line    INTEGER NOT NULL,
    reason  TEXT NOT NULL
);

-- What a person decided about a typed name. supplier_id is NULL when the vendor
-- is not in the master list.
CREATE TABLE name_decisions (
    supplier_name  TEXT PRIMARY KEY,
    supplier_id    TEXT REFERENCES suppliers
);

-- Inputs a person saved as defaults on a page (settings.py).
CREATE TABLE settings (
    name   TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
