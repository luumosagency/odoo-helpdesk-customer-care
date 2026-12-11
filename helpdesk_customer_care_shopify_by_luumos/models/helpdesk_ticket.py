# -*- coding: utf-8 -*-
"""Shopify for Customer Care.

Contact form. A message sent through the shop's contact form does not come
from the customer: Shopify mails it to the store address from
mailer@shopify.com, and the customer is a field in the body. Read as is, every
form ticket would belong to one contact called "mailer@shopify.com", replies
would go to Shopify's relay and nothing about the writer would be known.

Shopify renders each form field as a bold label and a <pre> value, in the
order the theme declares them:

    <b>Email:</b> <pre>anna@example.org</pre>

Standard labels are translated into the store admin's language ("E-Mail",
"Nachricht"), custom ones are left as the theme names them ("Order number").
So labels are matched from a set of spellings.

Trusting the typed address is the same bet the mail gateway makes on a From
header, and safe for the same reason: the answer goes to that address.

Order numbers. Customers quote the Shopify order name (#1042), not the Odoo
order reference.
"""
import html
import re

from odoo import api, models
from odoo.tools import email_normalize

from odoo.addons.helpdesk_customer_care_by_luumos.models.helpdesk_ticket import (
    MAX_CUSTOMER_ORDERS)

FORM_FIELD_RE = re.compile(
    r'<b[^>]*>\s*([^<]+?)\s*:?\s*</b>\s*:?\s*<pre[^>]*>(.*?)</pre>',
    re.IGNORECASE | re.DOTALL,
)

# Lowercased labels without the colon, across the admin languages Shopify
# renders in and the keys a theme is likely to use.
FORM_LABELS = {
    'email': {
        'e-mail', 'email', 'e-mail-adresse', 'e-mail adresse', 'email address',
        'e-mail address', 'adresse e-mail', 'adresse email', 'indirizzo email',
        'indirizzo e-mail', 'correo electrónico', 'correo electronico', 'mail',
    },
    'name': {
        'name', 'vollständiger name', 'full name', 'nom', 'nom complet', 'nome',
        'nombre',
    },
    'phone': {
        'telefon', 'telefonnummer', 'phone', 'phone number', 'téléphone',
        'numéro de téléphone', 'telefono', 'numero di telefono', 'teléfono',
    },
    'text': {
        'text', 'nachricht', 'message', 'body', 'kommentar', 'comment',
        'mitteilung', 'commentaire', 'messaggio', 'commento', 'mensaje',
        'comentario',
    },
    'lang': {'language', 'sprache', 'langue', 'lingua', 'idioma', 'locale'},
    'order': {
        'order number', 'order', 'order no', 'order nr', 'order id',
        'ordernumber', 'bestellnummer', 'bestellung', 'auftragsnummer',
        'numéro de commande', 'commande', 'numero di ordine',
        "numero d'ordine", 'ordine', 'número de pedido', 'numero de pedido',
        'pedido',
    },
}

# The order field is free text ("1042", "#1042", "Order 1042"): the first run
# of 3 to 10 digits counts and nothing else is guessed at.
FORM_ORDER_RE = re.compile(r'(?<!\d)(\d{3,10})(?!\d)')

SHOPIFY_RELAY_DOMAIN = '@shopify.com'


def _clean_value(raw):
    """A <pre> value as plain text: line breaks kept, markup and entities not."""
    text = re.sub(r'<br\s*/?>', '\n', raw or '', flags=re.IGNORECASE)
    text = re.sub(r'<[^>]+>', '', text)
    return html.unescape(text).strip()


def parse_shopify_contact_form(email_from, body):
    """The writer's fields from a contact-form mail, or None.

    None unless the mail came from Shopify's relay and carries an address:
    Shopify's other mails share the sender, not the shape, and go through
    the ordinary path.
    """
    sender = email_normalize(email_from or '') or ''
    if not sender.endswith(SHOPIFY_RELAY_DOMAIN) or not body:
        return None
    fields = {}
    for label, value in FORM_FIELD_RE.findall(body):
        key = ' '.join(html.unescape(label).replace('_', ' ').lower().split())
        # First occurrence wins: a form field cannot repeat.
        fields.setdefault(key, _clean_value(value))

    def pick(kind):
        for key, value in fields.items():
            if key in FORM_LABELS[kind] and value:
                return value
        return ''

    email = email_normalize(pick('email'))
    if not email:
        return None
    lang = pick('lang').lower().replace('_', '-').split('-')[0]
    order = FORM_ORDER_RE.search(pick('order'))
    return {
        'email': email,
        'name': ' '.join(pick('name').split()),
        'phone': pick('phone'),
        'text': pick('text'),
        'lang': lang if re.fullmatch(r'[a-z]{2,3}', lang) else False,
        'order': order.group(1) if order else '',
        'fields': fields,
    }


class HelpdeskTicket(models.Model):
    _inherit = 'helpdesk.ticket'

    def _luumos_cc_inbound_signal(self, msg_dict):
        signal = super()._luumos_cc_inbound_signal(msg_dict)
        form = parse_shopify_contact_form(signal['email_from'], signal['body'])
        if not form:
            return signal
        numbers = list(signal.get('numbers') or [])
        if form['order']:
            numbers.append(form['order'])
        signal.update({
            'email_from': form['email'],
            # What the customer wrote: language detection and reference
            # matching read this, not the form's labels.
            'body': form['text'],
            'numbers': numbers,
            'lang_hint': form['lang'] or signal.get('lang_hint'),
            'contact': {'email': form['email'], 'name': form['name'], 'phone': form['phone']},
        })
        return signal

    @api.model
    def _luumos_cc_orders_by_number(self, numbers):
        orders = super()._luumos_cc_orders_by_number(numbers)
        if not numbers:
            return orders
        variants = [v for n in numbers for v in (str(n), '#%s' % n)]
        return orders | self.env['sale.order'].search(
            [('luumos_shopify_order_number', 'in', variants)], limit=MAX_CUSTOMER_ORDERS)
