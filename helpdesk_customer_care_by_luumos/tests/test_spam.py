# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import CustomerCareCase


@tagged('post_install', '-at_install')
class TestSpam(CustomerCareCase):

    def test_company_domain_blocked_with_open_siblings(self):
        first = self.receive('sales@spammy.example', 'Grow your shop', 'We sell leads to you.')
        second = self.receive('info@spammy.example', 'Offer', 'Cheap traffic for your website.')
        first.with_user(self.agent).action_luumos_cc_mark_spam()
        rule = first.luumos_cc_noise_rule_id
        self.assertEqual((rule.match_type, rule.pattern, rule.classification),
                         ('endswith', '@spammy.example', 'spam'))
        for ticket in first | second:
            self.assertEqual(ticket.luumos_cc_kind, 'spam')
            self.assertEqual(ticket.team_id, self.sink)
        third = self.receive('ceo@spammy.example', 'Hello', 'One more offer for you.')
        self.assertEqual(third.luumos_cc_kind, 'spam')
        self.assertEqual(third.team_id, self.sink)

    def test_freemail_blocks_the_address_only(self):
        ticket = self.receive('spammer123@gmail.com', 'Offer', 'Buy followers now please.')
        ticket.action_luumos_cc_mark_spam()
        self.assertEqual(ticket.luumos_cc_noise_rule_id.match_type, 'equals')
        other = self.receive('customer@gmail.com', 'Order', 'Where is my parcel please?')
        self.assertEqual(other.luumos_cc_kind, 'support')

    def test_domain_with_customers_blocks_the_address_only(self):
        colleague = self.env['res.partner'].create({'name': 'Cora', 'email': 'cora@firm.example'})
        self._create_order(colleague)
        ticket = self.receive('promo@firm.example', 'Promo', 'Our newsletter for you.')
        ticket.action_luumos_cc_mark_spam()
        self.assertEqual(ticket.luumos_cc_noise_rule_id.pattern, 'promo@firm.example')

    def test_own_domain_refused(self):
        ticket = self.receive('colleague@example.com', 'Hi', 'Internal question about stock.')
        with self.assertRaises(UserError):
            ticket.action_luumos_cc_mark_spam()

    def test_archived_rule_reused(self):
        ticket = self.receive('x@junk.example', 'Offer', 'Buy now please friend.')
        ticket.action_luumos_cc_mark_spam()
        rule = ticket.luumos_cc_noise_rule_id
        rule.active = False
        again = self.receive('y@junk.example', 'Offer', 'Buy now please friend.')
        self.assertEqual(again.luumos_cc_kind, 'support')
        again.action_luumos_cc_mark_spam()
        self.assertEqual(again.luumos_cc_noise_rule_id, rule)
        self.assertTrue(rule.active)
