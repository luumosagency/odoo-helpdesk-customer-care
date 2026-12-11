# -*- coding: utf-8 -*-
from odoo.tests import tagged

from .common import CustomerCareCase


@tagged('post_install', '-at_install')
class TestClassification(CustomerCareCase):

    def test_stage_roles_set_on_install(self):
        self.assertEqual(self.stage_waiting.luumos_cc_role, 'waiting_customer')
        self.assertEqual(self.stage_solved.luumos_cc_role, 'solved')
        self.assertEqual(self.stage_cancelled.luumos_cc_role, 'cancelled')
        self.assertTrue(self.sink.luumos_cc_is_sink)
        self.assertEqual(self.env['helpdesk.team']._luumos_cc_sink_team(), self.sink)

    def test_no_reply_sender_goes_to_sink(self):
        rule = self.env.ref('helpdesk_customer_care_by_luumos.noise_no_reply')
        hits = rule.hit_count
        ticket = self.receive('Shop System <no-reply@vendor.example>', 'Your invoice', 'Invoice attached.')
        self.assertEqual(ticket.luumos_cc_kind, 'notification')
        self.assertEqual(ticket.luumos_cc_noise_rule_id, rule)
        self.assertEqual(ticket.team_id, self.sink)
        self.assertEqual(ticket.stage_id.luumos_cc_role, 'cancelled')
        self.assertEqual(rule.hit_count, hits + 1)

    def test_out_of_office_subject(self):
        ticket = self.receive('someone@partner.example', 'Automatic reply: your order', 'I am away.')
        self.assertEqual(ticket.luumos_cc_kind, 'notification')

    def test_review_platform_rule_on_display_name_sender(self):
        ticket = self.receive('Judge.me <support@judge.me>', 'New review', 'Five stars.')
        self.assertEqual(ticket.luumos_cc_kind, 'review')

    def test_customer_mail_stays_support(self):
        ticket = self.receive('anna@example.org', 'Question', 'Hello, when will my parcel arrive?')
        self.assertEqual(ticket.luumos_cc_kind, 'support')
        self.assertEqual(ticket.team_id, self.team)
        self.assertFalse(ticket.luumos_cc_noise_rule_id)

    def test_rule_with_own_team(self):
        reviews = self.env['helpdesk.team'].create({'name': 'Reviews', 'use_alias': False})
        reviews.stage_ids = [(6, 0, [self.stage_new.id, self.stage_solved.id])]
        self.env['luumos.cc.noise.rule'].create({
            'name': 'Partner reviews', 'sequence': 1, 'field_name': 'email_from',
            'match_type': 'endswith', 'pattern': '@reviews.example',
            'classification': 'review', 'team_id': reviews.id,
        })
        ticket = self.receive('notify@reviews.example', 'New review', 'Someone reviewed you.')
        self.assertEqual(ticket.team_id, reviews)
        self.assertEqual(ticket.stage_id, self.stage_new)

    def test_match_types(self):
        Rule = self.env['luumos.cc.noise.rule']
        rules = Rule.create([
            {'name': 'contains', 'sequence': 1, 'field_name': 'subject',
             'match_type': 'contains', 'pattern': 'WEBINAR'},
            {'name': 'equals', 'sequence': 2, 'field_name': 'email_from',
             'match_type': 'equals', 'pattern': 'news@letter.example'},
            {'name': 'broken regex', 'sequence': 3, 'field_name': 'body',
             'match_type': 'regex', 'pattern': '(unclosed'},
        ])
        self.assertEqual(rules._luumos_cc_match({'subject': 'Join our webinar'}), rules[0])
        self.assertEqual(
            rules._luumos_cc_match({'email_from': 'News <NEWS@letter.example>'}), rules[1])
        self.assertFalse(rules._luumos_cc_match({'body': '(unclosed'}))
        # A lookalike domain does not match an "ends with" domain rule.
        domain_rule = Rule.create({'name': 'domain', 'field_name': 'email_from',
                                   'match_type': 'endswith', 'pattern': '@vendor.example'})
        self.assertFalse(domain_rule._luumos_cc_match({'email_from': 'x@evilvendor.example'}))
        self.assertTrue(domain_rule._luumos_cc_match({'email_from': 'x@vendor.example'}))

    def test_archived_rule_is_ignored(self):
        self.env.ref('helpdesk_customer_care_by_luumos.noise_no_reply').active = False
        ticket = self.receive('noreply@shop.example', 'Hello', 'Please help me with my order.')
        self.assertEqual(ticket.luumos_cc_kind, 'support')
