"""On-time delivery measured four ways, because each answers another question.

    on time, by line    share of due lines whose last delivery came by the
                        promised date (what the scorecard uses)
    on time, by units   share of the ordered units that arrived by the promised
                        date; a line 90% on time counts as 90%, not as late
    in full             share of due lines where the accepted units reached the
                        ordered quantity by the end of the period
    OTIF                share of due lines where the accepted units reached the
                        ordered quantity by the promised date: on time and in
                        full at once, the strictest

Only goods count; a service has nothing to deliver. A line that never arrived
is late and not in full.
"""

from collections import namedtuple

Delivery = namedtuple("Delivery", "supplier_id name lines on_time_lines on_time_units in_full "
                                  "otif")

DELIVERY_SQL = """
WITH due AS (
    SELECT p.po_line_id, p.supplier_id, p.quantity, p.promised_date
    FROM po_lines p JOIN items i USING (item_id)
    WHERE p.supplier_id IS NOT NULL AND i.receipt_required
      AND p.promised_date BETWEEN :start AND :end
),
received AS (
    SELECT due.po_line_id,
           max(r.receipt_date) AS last_date,
           sum(CASE WHEN r.receipt_date <= due.promised_date THEN r.quantity ELSE 0 END)
               AS units_in_time,
           sum(CASE WHEN r.receipt_date <= due.promised_date THEN r.quantity - r.rejected
                    ELSE 0 END) AS accepted_in_time,
           sum(r.quantity - r.rejected) AS accepted
    FROM due JOIN receipts r ON r.po_line_id = due.po_line_id AND r.receipt_date <= :end
    GROUP BY due.po_line_id
)
SELECT due.supplier_id, s.name, count(*) AS lines,
       avg(coalesce(received.last_date <= due.promised_date, 0)) AS on_time_lines,
       1.0 * sum(min(coalesce(received.units_in_time, 0), due.quantity)) / sum(due.quantity)
           AS on_time_units,
       avg(coalesce(received.accepted >= due.quantity, 0)) AS in_full,
       avg(coalesce(received.accepted_in_time >= due.quantity, 0)) AS otif
FROM due
JOIN suppliers s USING (supplier_id)
LEFT JOIN received USING (po_line_id)
GROUP BY due.supplier_id
ORDER BY s.name, due.supplier_id
"""


def by_supplier(conn, start, end):
    """One Delivery per supplier with goods due in the period."""
    return [Delivery(*row) for row in conn.execute(DELIVERY_SQL, {"start": start, "end": end})]
