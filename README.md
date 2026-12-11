# Customer Care for Odoo Helpdesk, by Luumos

An open-source Odoo module that turns the Helpdesk inbox into a customer care
desk for a shop. Mail that is not a customer question leaves the queue on its
own. Every ticket finds its customer, their orders and the language they wrote
in. Somebody quoting an order that is not theirs is caught before anything
about it is shared.

Need it adapted to your shop, your channels or your team's process? See
[Work with Luumos](#work-with-luumos).

> **Status: pre-release.** The code is being prepared for its first tagged
> release. Until that tag exists, expect breaking changes and do not install it
> on a production database.

## What it does

- **Noise out of the queue:** auto-replies, no-reply senders, review
  platforms, SEO outreach and phishing are recognised on arrival by editable
  rules and moved to a **Non-Support** team, with no SLA and no rating. A
  rule can send its mail to a team of your choice instead.
- **Spam button:** blocks the sender's company domain, or only the address
  for freemail and for companies that ordered from you, and moves their other
  open tickets out too.
- **The right customer:** an order number, order reference, delivery or
  tracking number in the mail finds the order, and the order's customer
  becomes the ticket's customer. Otherwise the sender's address decides,
  preferring the existing contact with orders over a fresh duplicate.
- **Orders on the ticket:** the customer's recent orders, the one the ticket
  is about, and its deliveries and returns, on an Orders tab.
- **Identity check:** when the order was quoted from an address that is not
  the customer's, the ticket is marked **Unverified** and says so in red. One
  click mails the writer a request for two details of the order (delivery
  address, order email, phone, date or total) without naming any of them.
  Their reply is compared with the order and verifies the ticket
  automatically. A near miss goes to an agent with a To-Do. Until the writer
  is verified, replies are addressed to the writer and the order's owner gets
  no mail about it. The check can also be sent automatically, with a guard
  against mail loops.
- **Customers never follow tickets:** only staff are subscribed, so a
  customer receives exactly what an agent sends them.
- **Customer language:** detected from the mail (English, German, French,
  Italian, Spanish), with the contact's language as fallback, and used by the
  mail templates.
- **Translate to Customer:** a button in the reply box translates the agent's
  draft into the language the customer wrote in, paragraph by paragraph,
  leaving quoted history and the signature alone. The agent reads the result
  and can undo it. On tickets, Translate is the first message action. Uses
  Odoo's own Google Translate key.
- **Replies move the ticket:** a customer's answer takes a ticket that waits
  on them back to In Progress, and reopens a closed one, unless it is only a
  thank-you. What counts as a thank-you is a set of editable rules in five
  languages.
- **Waiting tickets close themselves** after a number of days without an
  answer, with a note.
- **Other open tickets** of the same customer from around the same time are
  shown on the ticket, so the follow-up with the forgotten photo is not
  answered on its own.
- **Solve** in one click, to the team's solved stage.
- **The order knows:** an internal note on the sales order when a ticket about
  it is opened, solved, cancelled, reopened or moved to another order, and a
  Tickets button with the open count.
- **Stage roles instead of stage names:** each stage says what it means
  (new, in progress, waiting on the customer, waiting on someone else,
  reopened, solved, cancelled), so the module works with your own stages and
  names.
- **In your language:** English, German (also Swiss German), French and
  Italian.

## Requirements

- Odoo 18.0 **Enterprise** with Helpdesk, Sales and Inventory
  (`helpdesk_sale`, `sale_stock`)
- For Translate to Customer: a Google Translate API key in **Settings →
  Discuss → Message Translation**

Helpdesk is part of Odoo Enterprise, so this module needs an Enterprise
database. Versions for Odoo 19.0 and 20.0 are being prepared.

## Installation

1. Copy `helpdesk_customer_care_by_luumos` into your addons path.
2. Update the Apps list and install **Customer Care for Helpdesk by Luumos**.
3. Open **Helpdesk → Configuration → Customer Care → Stages and Roles** and
   give each of your stages its role. The standard Helpdesk stages get theirs
   on install.
4. Review the noise rules and thank-you rules under **Helpdesk →
   Configuration → Customer Care**, and the settings on the same menu.

From then on, every ticket created from a mail goes through intake: noise
rules, customer, orders, language and identity.

## Settings

| Setting | Default | Meaning |
|---------|---------|---------|
| Send Identity Checks Automatically | off | Mail the identity check as soon as a ticket from an unknown writer quotes an order |
| Waiting on the Customer | 7 days | Solve tickets waiting on the customer after this many days without an answer; 0 switches it off |
| Thank-You Replies | 240 characters | A reply on a closed ticket longer than this always reopens it |
| Related Tickets | 72 hours | Window for showing the customer's other open tickets |

## With Shopify

If [Shopify Connector by Luumos](https://github.com/luumosagency/odoo-shopify-connector)
is installed, the bridge `helpdesk_customer_care_shopify_by_luumos` installs
with it:

- **Contact form:** a message sent through the shop's contact form arrives
  from Shopify's relay address. The bridge reads the form instead: the ticket
  gets the customer who filled it in (an existing contact with that address,
  or a new one with their name and phone), their message, the order number
  they typed and the storefront language. Replies go to them, not to Shopify.
- **Shopify order numbers:** `#1042` in a mail or in the form finds the order
  imported from Shopify.

## Extending

Intake is built from small methods another module can override:

- `helpdesk.ticket._luumos_cc_inbound_signal(msg_dict)` returns what a new
  mail says (sender, subject, body, extra order numbers, a language hint and
  the writer's contact details). Override it to unwrap the relay of another
  channel, as the Shopify bridge does.
- `helpdesk.ticket._luumos_cc_orders_by_number(numbers)` finds orders by a
  bare number. Extend it with the order numbers of your sales channel.
- `helpdesk.stage.luumos_cc_role` and `helpdesk.team._luumos_cc_stage(roles)`
  find the stage for a role on a team.

## Work with Luumos

The module is free and stays free. When you want the people who built it at
your side, talk to us directly.

### Customization

Connecting another sales channel or marketplace, your own triage rules, reply
templates in your voice, AI-drafted answers reviewed by your agents, or a
process only your business has. Support retainers are available.

### Looking for a partner

Need an implementation partner for Odoo Helpdesk and customer care, or are you
an Odoo partner who wants to offer this module to your clients? We work with
you on projects, as a second line behind your support team, or hand in hand on
the whole rollout.

**Contact:** Franco Steiner, [franco@luumos.ch](mailto:franco@luumos.ch),
[luumos.ch](https://luumos.ch)

## Contributing

Issues and pull requests are welcome. Please run the module's test suite before
opening a pull request.

## License

[LGPL-3.0](LICENSE). Copyright Luumos Agency by Franco Steiner.
