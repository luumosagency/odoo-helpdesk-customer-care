# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import CustomerCareCase

AUTO = 'helpdesk_customer_care_by_luumos.auto_identity_check'


@tagged('post_install', '-at_install')
class TestIdentity(CustomerCareCase):

    def _stranger_ticket(self, sender='friend@example.com'):
        ticket = self.receive(sender, 'About %s' % self.order.name, 'Please change the size.')
        self.assertEqual(ticket.luumos_cc_identity, 'unverified')
        return ticket

    def test_check_names_nothing_from_the_order(self):
        ticket = self._stranger_ticket()
        ticket.with_user(self.agent).action_luumos_cc_send_identity_check()
        self.assertEqual(ticket.luumos_cc_identity, 'pending')
        self.assertEqual(ticket.luumos_cc_identity_attempts, 1)
        mail = self.mails_to('friend@example.com')
        self.assertEqual(len(mail), 1)
        self.assertNotIn('anna@example.org', mail.email_to)
        for secret in ('Bahnhofstrasse', '8001', 'Anna', '79 123', '89.00'):
            self.assertNotIn(secret, mail.body_html)
        self.assertNotIn('Auto-Submitted', mail.headers or '')

    def test_reply_with_two_details_verifies(self):
        ticket = self._stranger_ticket()
        ticket.action_luumos_cc_send_identity_check()
        self.receive('friend@example.com', 'Re: check',
                     'It goes to Bahnhofstr. 12, 8001 Zurich and my number is 079 123 45 67.',
                     reply_to_ticket=ticket)
        self.assertEqual(ticket.luumos_cc_identity, 'verified')
        self.assertIn('Identity verified automatically',
                      ' '.join(ticket.message_ids.mapped('body')))

    def test_order_total_and_date_count_once(self):
        cand = self.env['helpdesk.ticket']._luumos_cc_extract_candidates(
            'Total CHF 89.00 on %s' % self.order.date_order.strftime('%d.%m.%Y'))
        ticket = self._stranger_ticket()
        self.assertEqual(ticket._luumos_cc_match_candidates(cand, self.order),
                         {'order date or total'})

    def test_address_needs_number_and_street(self):
        Ticket = self.env['helpdesk.ticket']
        def matches(text):
            return Ticket._luumos_cc_address_matches(
                Ticket._luumos_cc_extract_candidates(text), self.customer)
        self.assertTrue(matches('Bahnhofstrasse 12, 8001 Zürich'))
        self.assertFalse(matches('Bahnhofstrasse, 8001 Zürich'), "No house number.")
        self.assertFalse(matches('Seeweg 12, 8001 Zürich'), "Wrong street.")
        self.assertFalse(matches('Bahnhofstrasse 12, Zürich'), "No postcode.")

    def test_near_miss_goes_to_a_person_and_tells_once(self):
        ticket = self._stranger_ticket()
        ticket.action_luumos_cc_send_identity_check()
        self.team.write({'member_ids': [(6, 0, self.agent.ids)], 'auto_assignment': False})
        ticket.user_id = False
        self.receive('friend@example.com', 'Re: check', 'My email is anna@example.org.',
                     reply_to_ticket=ticket)
        self.assertEqual(ticket.luumos_cc_identity, 'pending')
        self.assertTrue(ticket.luumos_cc_verify_failed_sent)
        self.assertEqual(len(self.mails_to('friend@example.com')), 2)
        activity = ticket.activity_ids
        self.assertEqual(len(activity), 1)
        self.assertEqual(activity.user_id, self.agent, "Unassigned: a team member takes it.")
        self.assertEqual(ticket.user_id, self.agent)
        self.receive('friend@example.com', 'Re: check', 'Still the same.',
                     reply_to_ticket=ticket)
        self.assertEqual(len(self.mails_to('friend@example.com')), 2, "Told once only.")

    def test_agent_confirms(self):
        ticket = self._stranger_ticket()
        ticket.with_user(self.agent).action_luumos_cc_verify_identity()
        self.assertEqual(ticket.luumos_cc_identity, 'verified')

    def test_volunteered_phone_saved_only_when_missing(self):
        self.customer.phone = False
        ticket = self._stranger_ticket()
        ticket.action_luumos_cc_send_identity_check()
        self.receive('friend@example.com', 'Re', 'anna@example.org, Bahnhofstrasse 12 8001, '
                     'call me on 078 999 88 77', reply_to_ticket=ticket)
        self.assertEqual(ticket.luumos_cc_identity, 'verified')
        self.assertEqual(self.customer.phone, '078 999 88 77')

    def test_automatic_check_off_by_default(self):
        self._stranger_ticket()
        self.assertFalse(self.mails_to('friend@example.com'))

    def test_automatic_check_and_loop_guard(self):
        self.env['ir.config_parameter'].set_param(AUTO, 'True')
        def stranger():
            return self.receive('loop@example.com', 'About %s' % self.order.name, 'Again.')
        first = stranger()
        self.assertEqual(first.luumos_cc_identity, 'pending')
        mail = self.mails_to('loop@example.com')
        self.assertEqual(len(mail), 1)
        self.assertIn('Auto-Submitted', mail.headers)
        self.assertEqual(stranger().luumos_cc_identity, 'pending')
        third = stranger()
        self.assertEqual(len(self.mails_to('loop@example.com')), 2)
        self.assertEqual(third.luumos_cc_identity, 'unverified')
        self.assertIn('looks like a mail loop', ' '.join(third.message_ids.mapped('body')))

    def test_customer_writing_from_own_address_is_not_asked(self):
        self.env['ir.config_parameter'].set_param(AUTO, 'True')
        ticket = self.receive('anna@example.org', 'About %s' % self.order.name, 'Change size.')
        self.assertEqual(ticket.luumos_cc_identity, 'matched')
        self.assertFalse(self.mails_to('anna@example.org'))

    def test_no_address_to_write_to(self):
        ticket = self.env['helpdesk.ticket'].create({
            'name': 'Phone call', 'team_id': self.team.id, 'luumos_cc_identity': 'unverified'})
        with self.assertRaises(UserError):
            ticket.action_luumos_cc_send_identity_check()

    def test_owner_never_mailed_about_a_strangers_request(self):
        self.stage_new.template_id = self.env.ref('helpdesk.new_ticket_request_email_template')
        ticket = self._stranger_ticket()
        self.assertFalse(self.mails_to('anna@example.org'), "No stage mail to the order's owner.")
        self.assertFalse(self.notified(self.customer))
        suggested = ticket._message_get_suggested_recipients()
        emails = [r.get('email') for r in suggested]
        self.assertIn('friend@example.com', emails)
        self.assertNotIn(self.customer.id, [r.get('partner_id') for r in suggested])
        ticket.action_luumos_cc_verify_identity()
        suggested = ticket._message_get_suggested_recipients()
        self.assertIn(self.customer.id, [r.get('partner_id') for r in suggested])

    def test_customer_gets_the_stage_mail(self):
        self.stage_new.template_id = self.env.ref('helpdesk.new_ticket_request_email_template')
        self.receive('anna@example.org', 'Size', 'Hello, the shoes are too small for me.')
        self.assertTrue(self.notified(self.customer))
