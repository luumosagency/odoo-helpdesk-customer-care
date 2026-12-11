# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import CustomerCareCase


@tagged('post_install', '-at_install')
class TestLifecycle(CustomerCareCase):

    def _closed_ticket(self):
        ticket = self.receive('anna@example.org', 'Size', 'Hello, the shoes are too small, please help me.')
        ticket.stage_id = self.stage_solved
        return ticket

    def test_reply_reopens(self):
        ticket = self._closed_ticket()
        self.receive('anna@example.org', 'Re: Size', 'They still do not fit at all, sorry.',
                     reply_to_ticket=ticket)
        self.assertEqual(ticket.stage_id.luumos_cc_role, 'in_progress')

    def test_thanks_keeps_closed(self):
        ticket = self._closed_ticket()
        rule = self.env.ref('helpdesk_customer_care_by_luumos.thanks_en')
        hits = rule.hit_count
        self.receive('anna@example.org', 'Re: Size', 'Thank you so much!', reply_to_ticket=ticket)
        self.assertEqual(ticket.stage_id, self.stage_solved)
        self.assertEqual(rule.hit_count, hits + 1)

    def test_thanks_with_open_point_reopens(self):
        for text in ('Thanks, but the parcel is missing', 'Thanks! When will it arrive?',
                     'Thanks, order 1042 too', 'Thanks ' + 'a' * 300):
            ticket = self._closed_ticket()
            self.receive('anna@example.org', 'Re: Size', text, reply_to_ticket=ticket)
            self.assertNotEqual(ticket.stage_id, self.stage_solved, text)

    def test_answer_resumes_waiting_ticket(self):
        ticket = self.receive('anna@example.org', 'Size', 'Hello, the shoes are too small.')
        ticket.stage_id = self.stage_waiting
        self.receive('anna@example.org', 'Re: Size', 'Here is the photo you asked for.',
                     reply_to_ticket=ticket)
        self.assertEqual(ticket.stage_id, self.stage_progress)

    def test_agent_note_changes_nothing(self):
        ticket = self._closed_ticket()
        ticket.with_user(self.agent).message_post(
            body='Internal remark', message_type='comment', subtype_xmlid='mail.mt_note')
        ticket.with_user(self.agent).message_post(
            body='Our answer', message_type='comment', subtype_xmlid='mail.mt_comment')
        self.assertEqual(ticket.stage_id, self.stage_solved)

    def test_cron_solves_stale_waiting(self):
        stale = self.receive('anna@example.org', 'A', 'Hello, a question about delivery.')
        fresh = self.receive('bruno@example.net', 'B', 'Hello, a question about delivery.')
        (stale | fresh).stage_id = self.stage_waiting
        old = fields.Datetime.now() - timedelta(days=8)
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE helpdesk_ticket SET date_last_stage_update = %s WHERE id = %s",
            (old, stale.id))
        stale.invalidate_recordset(['date_last_stage_update'])
        self.env['helpdesk.ticket']._luumos_cc_cron_close_waiting()
        self.assertEqual(stale.stage_id, self.stage_solved)
        self.assertEqual(fresh.stage_id, self.stage_waiting)
        self.env['ir.config_parameter'].set_param(
            'helpdesk_customer_care_by_luumos.waiting_close_days', '0')
        fresh.stage_id = self.stage_waiting
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE helpdesk_ticket SET date_last_stage_update = %s WHERE id = %s",
            (old, fresh.id))
        fresh.invalidate_recordset(['date_last_stage_update'])
        self.env['helpdesk.ticket']._luumos_cc_cron_close_waiting()
        self.assertEqual(fresh.stage_id, self.stage_waiting, "0 switches it off.")

    def test_solve_button(self):
        ticket = self.receive('anna@example.org', 'Size', 'Hello, the shoes are too small.')
        self.assertTrue(ticket.luumos_cc_can_solve)
        ticket.with_user(self.agent).action_luumos_cc_solve()
        self.assertEqual(ticket.stage_id, self.stage_solved)
        self.assertFalse(ticket.luumos_cc_can_solve)
        bare = self.env['helpdesk.team'].create({'name': 'Bare', 'use_alias': False})
        bare.stage_ids = [(6, 0, [self.stage_new.id])]
        other = self.env['helpdesk.ticket'].create({'name': 'x', 'team_id': bare.id})
        self.assertFalse(other.luumos_cc_can_solve)
        with self.assertRaises(UserError):
            other.action_luumos_cc_solve()
