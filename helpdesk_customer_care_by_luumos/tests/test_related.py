# -*- coding: utf-8 -*-
from odoo.tests import tagged

from .common import CustomerCareCase


@tagged('post_install', '-at_install')
class TestRelated(CustomerCareCase):

    def test_other_open_tickets_of_customer(self):
        first = self.receive('anna@example.org', 'Size', 'The shoes are too small for me.')
        second = self.receive('anna@example.org', 'Photo', 'Here is the photo I forgot.')
        third = self.receive('bruno@example.net', 'Other', 'A question from someone else.')
        self.assertEqual(first.luumos_cc_related_ticket_ids, second)
        self.assertEqual(second.luumos_cc_related_ticket_count, 1)
        self.assertFalse(third.luumos_cc_related_ticket_ids)
        self.assertEqual(first.action_luumos_cc_open_related_tickets()['res_id'], second.id)
        second.stage_id = self.stage_solved
        first.invalidate_recordset(['luumos_cc_related_ticket_ids', 'luumos_cc_related_ticket_count'])
        self.assertFalse(first.luumos_cc_related_ticket_ids)
