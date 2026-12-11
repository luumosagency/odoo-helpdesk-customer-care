# -*- coding: utf-8 -*-
from odoo.tests import tagged

from .common import CustomerCareCase


@tagged('post_install', '-at_install')
class TestOrderNotes(CustomerCareCase):

    def _notes(self, order):
        return order.message_ids.filtered(
            lambda m: m.subtype_id == self.env.ref('mail.mt_note')).mapped('body')

    def test_order_hears_about_its_ticket(self):
        ticket = self.receive('anna@example.org', 'Size', 'My order %s is too small.' % self.order.name)
        notes = self._notes(self.order)
        self.assertEqual(len(notes), 1)
        self.assertIn('Ticket opened', notes[0])
        self.assertEqual(self.order.luumos_cc_ticket_count, 1)
        self.assertEqual(self.order.luumos_cc_open_ticket_count, 1)
        ticket.stage_id = self.stage_solved
        self.assertIn('Ticket solved', self._notes(self.order)[0])
        self.order.invalidate_recordset(['luumos_cc_open_ticket_count'])
        self.assertEqual(self.order.luumos_cc_open_ticket_count, 0)
        ticket.stage_id = self.stage_progress
        self.assertIn('Ticket reopened', self._notes(self.order)[0])
        action = self.order.action_luumos_cc_open_tickets()
        self.assertEqual(action['res_id'], ticket.id)

    def test_moved_to_another_order(self):
        ticket = self.receive('anna@example.org', 'Size', 'My order %s is too small.' % self.order.name)
        second = self._create_order(self.customer)
        ticket.sale_order_id = second
        self.assertIn('moved to another order', self._notes(self.order)[0])
        self.assertIn('Ticket opened', self._notes(second)[0])
        ticket.sale_order_id = self.order
        self.assertEqual(len(self._notes(self.order)), 2, "Told about the ticket once.")

    def test_not_support_is_reported_and_noise_is_silent(self):
        ticket = self.receive('anna@example.org', 'Size', 'My order %s is too small.' % self.order.name)
        ticket.luumos_cc_kind = 'spam'
        self.assertIn('not a customer request', self._notes(self.order)[0])
        before = len(self._notes(self.order_other))
        self.receive('no-reply@vendor.example', 'Invoice', 'About %s' % self.order_other.name)
        self.assertEqual(len(self._notes(self.order_other)), before)

    def test_notes_never_reach_order_followers(self):
        self.order.message_subscribe(partner_ids=self.customer.ids)
        self.receive('anna@example.org', 'Size', 'My order %s is too small.' % self.order.name)
        self.assertFalse(self.env['mail.mail'].search([
            ('model', '=', 'sale.order'), ('res_id', '=', self.order.id)]))
