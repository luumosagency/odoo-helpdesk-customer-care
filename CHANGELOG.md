# Changelog

## 18.0.1.0.0 (unreleased)

First public version of Customer Care for Helpdesk by Luumos.

- Noise rules (contains, equals, ends with, regular expression on sender,
  subject or body) that classify inbound mail as notification, vendor,
  marketing, phishing, spam or review and move it to a Non-Support team, or
  to a team set on the rule. Seeded with rules for auto-replies, no-reply
  senders, review platforms, SEO outreach and phishing.
- Spam button: blocks the sender's domain, or only the address for freemail
  and for domains with customers, and moves their other open tickets.
- Intake for tickets created from mail: order numbers, order references,
  transfers and tracking numbers find the order, whose customer becomes the
  ticket's customer; otherwise the existing contact with the sender's address,
  preferring one with orders.
- Orders tab with the customer's orders, the ticket's order, and its
  deliveries and returns.
- Identity check for writers who quote an order from another address:
  Unverified flag, a request mail that names no detail, automatic verification
  against two details of the order, a To-Do and one "did not match" mail on a
  near miss. Optional automatic sending with a mail-loop guard. Replies are
  suggested to the writer, and stage mails are held back, until the writer is
  verified.
- Customers are never subscribed as followers of tickets.
- Customer language detected from the mail (English, German, French, Italian,
  Spanish), used by the module's mail templates.
- Translate to Customer in the reply box and the full composer, with undo;
  Translate as the first message action on tickets.
- A customer's reply resumes a waiting ticket and reopens a closed one, unless
  thank-you rules (five languages) keep it closed.
- Waiting tickets solved after a configurable number of days.
- Other open tickets of the same customer shown on the ticket.
- Solve button.
- Internal notes on the sales order about its tickets, and a Tickets button
  with the open count.
- Stage roles on Helpdesk stages, set on install for the standard stages.
- Translations: German, French and Italian, plus Swiss German (`ss` instead
  of `ß`).
- Shopify bridge `helpdesk_customer_care_shopify_by_luumos` (installs with
  Shopify Connector by Luumos): contact-form mails become tickets of the
  customer who filled in the form, and Shopify order numbers find their
  orders.
