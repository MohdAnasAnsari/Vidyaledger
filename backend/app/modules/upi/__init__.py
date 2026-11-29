"""'Pay via UPI' link and payment claims (brief §8.6, flag `upi_pay_link`). No gateway: a claim
is only a family's 'I have paid'. The HM checks the bank/UPI statement and either converts it
into a normal payment or rejects it."""
