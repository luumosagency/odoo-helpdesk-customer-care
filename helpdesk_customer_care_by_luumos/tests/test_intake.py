# -*- coding: utf-8 -*-
from unittest.mock import patch

from odoo.tests import tagged

from odoo.addons.helpdesk_customer_care_by_luumos.models.helpdesk_ticket import (
    HelpdeskTicket, base_inbound_signal)

from .common import CustomerCareCase


@tagged('post_install', '-at_install')
class TestIntake(CustomerCareCase):

    def test_sender_is_customer(self):
        ticket = self.receive('Anna Muster <anna@example.org>', 'Delivery', 'Where is my parcel please?')
        self.assertEqual(ticket.partner_id, self.customer)
        self.assertEqual(ticket.luumos_cc_reply_email, 'anna@example.org')
        self.assertEqual(ticket.luumos_cc_identity, 'matched')
        self.assertIn(self.order, ticket.luumos_cc_order_ids)
        # One order on file: preselected.
        self.assertEqual(ticket.sale_order_id, self.order)
        self.assertEqual(ticket.luumos_cc_delivery_ids, self.delivery)
        self.assertFalse(ticket.luumos_cc_return_ids)

    def test_order_name_quoted_by_stranger(self):
        ticket = self.receive(
            'friend@example.com', 'About %s' % self.order.name, 'My friend asked me to write.')
        self.assertEqual(ticket.partner_id, self.customer)
        self.assertEqual(ticket.sale_order_id, self.order)
        self.assertEqual(ticket.luumos_cc_identity, 'unverified')
        self.assertEqual(ticket.luumos_cc_reply_email, 'friend@example.com')

    def test_hash_number_matches_customer_reference(self):
        ticket = self.receive('anna.other@example.com', 'Order #1042', 'Can I change the size?')
        self.assertEqual(ticket.sale_order_id, self.order)
        self.assertEqual(ticket.luumos_cc_identity, 'unverified')

    def test_order_word_number(self):
        ticket = self.receive('anna@example.org', 'Hi', 'My order 1042 has not arrived.')
        self.assertEqual(ticket.sale_order_id, self.order)
        self.assertEqual(ticket.luumos_cc_identity, 'matched')

    def test_delivery_and_tracking_reference(self):
        self.delivery.carrier_tracking_ref = 'TRK99887766CH'
        ticket = self.receive('someone@example.com', 'Parcel', 'Tracking trk99887766ch shows nothing.')
        self.assertEqual(ticket.sale_order_id, self.order)
        ticket2 = self.receive('someone@example.com', 'Return', 'Return of %s' % self.delivery.name)
        self.assertEqual(ticket2.sale_order_id, self.order)

    def test_unknown_reference_links_nothing(self):
        ticket = self.receive('new@example.com', 'Order ZZ999999', 'Nothing to find here at all.')
        self.assertFalse(ticket.sale_order_id)
        self.assertFalse(ticket.luumos_cc_order_ids)
        self.assertEqual(ticket.luumos_cc_identity, 'matched')

    def test_two_owners_fall_back_to_sender(self):
        ticket = self.receive(
            'anna@example.org', 'Two orders',
            'About %s and %s.' % (self.order.name, self.order_other.name))
        self.assertEqual(ticket.partner_id, self.customer)
        self.assertEqual(ticket.luumos_cc_identity, 'matched')
        self.assertFalse(ticket.sale_order_id, "Two quoted orders: the agent picks.")
        self.assertIn(self.order_other, ticket.luumos_cc_order_ids)

    def test_existing_contact_with_orders_preferred(self):
        duplicate = self.env['res.partner'].create({'name': 'anna', 'email': 'ANNA@example.org'})
        ticket = self.env['helpdesk.ticket'].create({
            'name': 'x', 'team_id': self.team.id, 'partner_id': duplicate.id})
        ticket._luumos_cc_match_partner('anna@example.org')
        self.assertEqual(ticket.partner_id, self.customer)

    def test_language_detection(self):
        self.env['res.lang']._activate_lang('de_DE')
        self.env['res.lang']._activate_lang('fr_FR')
        de = self.receive('k1@example.com', 'Frage',
                          'Hallo, ich habe meine Bestellung noch nicht erhalten. Danke und Grüsse')
        self.assertEqual(de.luumos_cc_lang_id.code, 'de_DE')
        fr = self.receive('k2@example.com', 'Question',
                          'Bonjour, je n\'ai pas reçu ma commande. Merci pour votre aide, cordialement')
        self.assertEqual(fr.luumos_cc_lang_id.code, 'fr_FR')
        Ticket = self.env['helpdesk.ticket']
        self.assertFalse(Ticket._luumos_cc_detect_language('ok thanks'))
        self.customer.lang = 'fr_FR'
        short = self.receive('anna@example.org', 'Hi', 'ok')
        self.assertEqual(short.luumos_cc_lang_id.code, 'fr_FR', "Too short: the contact's language.")

    def test_customers_never_follow(self):
        ticket = self.receive('anna@example.org', 'Hi', 'Where is my parcel please?')
        self.assertNotIn(self.customer, ticket.message_partner_ids)
        ticket.message_subscribe(partner_ids=[self.customer.id, self.agent.partner_id.id])
        self.assertNotIn(self.customer, ticket.message_partner_ids)
        self.assertIn(self.agent.partner_id, ticket.message_partner_ids)
        portal = self.env['res.users'].create({
            'name': 'Portal Paula', 'login': 'cc_portal', 'email': 'paula@example.org',
            'groups_id': [(6, 0, [self.env.ref('base.group_portal').id])]})
        ticket.message_subscribe(partner_ids=portal.partner_id.ids)
        self.assertNotIn(portal.partner_id, ticket.message_partner_ids)

    def test_relayed_contact_and_channel_numbers(self):
        """A sales-channel module unwraps a relay: the writer becomes the
        sender, gets a contact of their own, and their order number counts."""
        def signal(ticket_self, msg_dict):
            values = base_inbound_signal(msg_dict)
            values.update({
                'email_from': 'carla@example.org',
                'body': 'Hallo, wo ist meine Bestellung? Danke und Grüsse, ich warte noch',
                'contact': {'email': 'carla@example.org', 'name': 'Carla Form', 'phone': '+41 78 555 55 55'},
                'lang_hint': 'de',
            })
            return values
        with patch.object(HelpdeskTicket, '_luumos_cc_inbound_signal', signal):
            ticket = self.receive('forms@relay.example', 'New form submission', 'form')
        self.assertEqual(ticket.partner_id.name, 'Carla Form')
        self.assertEqual(ticket.partner_id.email, 'carla@example.org')
        self.assertEqual(ticket.luumos_cc_reply_email, 'carla@example.org')
        first = ticket.message_ids.filtered(lambda m: m.message_type == 'email')[:1]
        self.assertEqual(first.author_id, ticket.partner_id)

        def numbered(ticket_self, msg_dict):
            values = base_inbound_signal(msg_dict)
            values.update({'email_from': 'anna@example.org', 'numbers': ['1042'],
                           'contact': {'email': 'anna@example.org', 'name': 'Anna'}})
            return values
        with patch.object(HelpdeskTicket, '_luumos_cc_inbound_signal', numbered):
            ticket = self.receive('forms@relay.example', 'New form submission', 'form')
        self.assertEqual(ticket.sale_order_id, self.order)
        self.assertEqual(ticket.partner_id, self.customer)
        self.assertEqual(ticket.luumos_cc_identity, 'matched')

    def test_intake_never_loses_the_ticket(self):
        with patch.object(HelpdeskTicket, '_luumos_cc_orders_by_reference',
                          side_effect=ValueError('boom')), \
                self.assertLogs('odoo.addons.helpdesk_customer_care_by_luumos', level='ERROR'):
            ticket = self.receive('anna@example.org', 'Hi', 'Where is my parcel please?')
        self.assertTrue(ticket.exists())
        self.assertEqual(ticket.partner_id, self.customer)
