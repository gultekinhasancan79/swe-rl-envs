from __future__ import annotations

from ferrydesk import Refund, Ticket, TicketRefund, statement


def test_statement_for_one_ticket(cancel):
    result = cancel(Ticket("Ada Holm", "standard", 8800, 450), days=7)
    assert statement(result) == (
        "Refund for booking KX4410\n"
        "\n"
        "Ada Holm, fare                     66.00\n"
        "Ada Holm, harbour dues              4.50\n"
        "Administration charge             -12.00\n"
        "----------------------------------------\n"
        "Total                              58.50\n"
    )


def test_statement_leaves_out_what_is_zero():
    text = statement(Refund("KX4410", (TicketRefund("Jon Berg", 0, 0),), charge=0))
    assert "harbour dues" not in text
    assert "Administration charge" not in text
    assert text.endswith("Total                               0.00\n")
