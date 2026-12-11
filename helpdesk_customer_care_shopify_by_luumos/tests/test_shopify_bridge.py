# -*- coding: utf-8 -*-
from odoo.tests import tagged

from odoo.addons.helpdesk_customer_care_by_luumos.tests.common import CustomerCareCase

from ..models.helpdesk_ticket import parse_shopify_contact_form

FORM = (
    '<div><p>Sie haben eine neue Kundennachricht erhalten:</p>'
    '<b>Name:</b> <pre style="white-space: pre-wrap">{name}</pre><br/>'
    '<b>E-Mail:</b> <pre style="white-space: pre-wrap">{email}</pre><br/>'
    '<b>Telefon:</b> <pre>{phone}</pre><br/>'
    '<b>Order number:</b> <pre>{order}</pre><br/>'
    '<b>Language:</b> <pre>{lang}</pre><br/>'
    '<b>Nachricht:</b> <pre>{text}</pre></div>'
)


@tagged('post_install', '-at_install')
class TestShopifyBridge(CustomerCareCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.order.luumos_shopify_order_number = '#5501'

    def form_mail(self, **values):
        fields = dict(name='Carla Form', email='carla@example.org', phone='+41 78 555 55 55',
                      order='', lang='de',
                      text='Hallo, ich habe eine Frage zu meiner Bestellung. Danke und Grüsse')
        fields.update(values)
        return self.receive_html('Shopify <mailer@shopify.com>',
                                 'Neue Kundennachricht', FORM.format(**fields))

    def receive_html(self, email_from, subject, html_body):
        raw = (
            'From: {frm}\nTo: support@example.com\nSubject: {subject}\n'
            'Message-ID: <{mid}@shopify.example>\nMIME-Version: 1.0\n'
            'Content-Type: text/html; charset=utf-8\nContent-Transfer-Encoding: 8bit\n\n{body}\n'
        ).format(frm=email_from, subject=subject, body=html_body,
                 mid=abs(hash(html_body + subject)))
        res_id = self.env['mail.thread'].message_process(
            'helpdesk.ticket', raw.encode(), custom_values={'team_id': self.team.id})
        return self.env['helpdesk.ticket'].browse(res_id)

    def test_parser(self):
        form = parse_shopify_contact_form(
            'mailer@shopify.com',
            FORM.format(name=' Carla  Form ', email='Carla@Example.org', phone='1', order='#5501',
                        lang='de-CH', text='Line one<br/>Line &amp; two'))
        self.assertEqual(form['email'], 'carla@example.org')
        self.assertEqual(form['name'], 'Carla Form')
        self.assertEqual(form['order'], '5501')
        self.assertEqual(form['lang'], 'de')
        self.assertEqual(form['text'], 'Line one\nLine & two')
        self.assertIsNone(parse_shopify_contact_form('someone@example.com', FORM))
        self.assertIsNone(parse_shopify_contact_form(
            'mailer@shopify.com', '<p>Your store has a new order</p>'))

    def test_new_writer_gets_own_contact(self):
        self.env['res.lang']._activate_lang('de_DE')
        ticket = self.form_mail()
        self.assertEqual(ticket.partner_id.email, 'carla@example.org')
        self.assertEqual(ticket.partner_id.name, 'Carla Form')
        self.assertEqual(ticket.partner_id.phone, '+41 78 555 55 55')
        self.assertEqual(ticket.luumos_cc_reply_email, 'carla@example.org')
        self.assertEqual(ticket.luumos_cc_lang_id.code, 'de_DE')
        self.assertEqual(ticket.luumos_cc_kind, 'support')
        self.assertFalse(self.env['res.partner'].search([('email', 'ilike', 'mailer@shopify.com')])
                         .filtered(lambda p: p == ticket.partner_id))
        author = ticket.message_ids.filtered(lambda m: m.message_type == 'email').author_id
        self.assertEqual(author, ticket.partner_id)

    def test_known_customer_and_order_field(self):
        ticket = self.form_mail(email='anna@example.org', order='#5501')
        self.assertEqual(ticket.partner_id, self.customer)
        self.assertEqual(ticket.sale_order_id, self.order)
        self.assertEqual(ticket.luumos_cc_identity, 'matched')

    def test_strangers_order_number_is_flagged(self):
        ticket = self.form_mail(order='5501')
        self.assertEqual(ticket.partner_id, self.customer)
        self.assertEqual(ticket.luumos_cc_identity, 'unverified')
        self.assertEqual(ticket.luumos_cc_reply_email, 'carla@example.org')

    def test_shopify_number_quoted_in_mail(self):
        ticket = self.receive('anna@example.org', 'Order #5501', 'Hello, where is my parcel please?')
        self.assertEqual(ticket.sale_order_id, self.order)

    def test_other_shopify_mail_untouched(self):
        ticket = self.receive_html('Shopify <mailer@shopify.com>', 'Your store',
                                   '<p>Your payout is on its way.</p>')
        self.assertEqual(ticket.luumos_cc_reply_email, 'mailer@shopify.com')
