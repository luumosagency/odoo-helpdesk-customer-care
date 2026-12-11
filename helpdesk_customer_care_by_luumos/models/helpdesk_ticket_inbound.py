# -*- coding: utf-8 -*-
"""What a customer's message does to a ticket, and what silence does.

A message from the customer moves a ticket waiting on them back into
progress, and reopens a closed ticket unless it is only a thank-you. A ticket
left waiting on the customer for too long is solved with a note.
"""
import logging
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.tools import html2plaintext

from .helpdesk_stage import CLOSED_ROLES
from .helpdesk_ticket import HASH_NUMBER_RE, ORDER_WORD_RE

_logger = logging.getLogger(__name__)

THANKS_MAX_CHARS_PARAM = 'helpdesk_customer_care_by_luumos.thanks_max_chars'
THANKS_MAX_CHARS = 240
WAITING_CLOSE_PARAM = 'helpdesk_customer_care_by_luumos.waiting_close_days'
WAITING_CLOSE_DAYS = 7


class HelpdeskTicket(models.Model):
    _inherit = 'helpdesk.ticket'

    def _message_post_after_hook(self, message, msg_vals):
        res = super()._message_post_after_hook(message, msg_vals)
        if self.env.context.get('luumos_cc_skip_inbound'):
            return res
        for ticket in self:
            try:
                ticket._luumos_cc_handle_inbound(message)
            except Exception:
                # The customer's message landing on the thread matters more
                # than anything this does with it.
                _logger.exception(
                    'Customer Care: handling message %s on ticket %s failed',
                    message.id, ticket.id)
        return res

    @api.model
    def _luumos_cc_is_inbound(self, message):
        """Written by the customer, as opposed to by us.

        Decided by transport first: only the mail gateway posts messages of
        type 'email'. Portal messages are comments, so for those the author
        decides.
        """
        if not message or message.is_internal or message.subtype_id.internal:
            return False
        if message.message_type == 'email':
            return True
        author = message.author_id
        return message.message_type == 'comment' and bool(author) and author.partner_share \
            and not any(not user.share for user in author.user_ids)

    def _luumos_cc_handle_inbound(self, message):
        self.ensure_one()
        if not self._luumos_cc_is_inbound(message):
            return
        # Older than the last reply handled: a late or re-imported copy.
        if self.luumos_cc_last_reply_date and message.date \
                and message.date < self.luumos_cc_last_reply_date:
            return
        self.luumos_cc_last_reply_date = message.date or fields.Datetime.now()
        if self.luumos_cc_kind != 'support':
            return
        self._luumos_cc_resume_clock()
        self._luumos_cc_reopen_after_reply(message)
        if self.luumos_cc_identity in ('pending', 'unverified'):
            self._luumos_cc_try_verify(message)
        if self.luumos_cc_auto_check_pending:
            self.luumos_cc_auto_check_pending = False
            self._luumos_cc_maybe_auto_send_identity_check()

    def _luumos_cc_resume_clock(self):
        """They answered: the ticket is ours again."""
        if self.stage_id.luumos_cc_role == 'waiting_customer':
            stage = self._luumos_cc_team_stage('in_progress')
            if stage:
                self.stage_id = stage

    def _luumos_cc_message_is_thanks(self, message):
        """May this message leave the ticket closed?

        Every test must pass: short, no question mark, no order number, no
        'Reopens' rule, and a 'Keeps closed' rule matches.
        """
        self.ensure_one()
        text = html2plaintext(message.body or '').strip() if message else ''
        if not text:
            return False
        limit = THANKS_MAX_CHARS
        try:
            limit = int(self.env['ir.config_parameter'].sudo().get_param(
                THANKS_MAX_CHARS_PARAM, THANKS_MAX_CHARS))
        except ValueError:
            pass
        if len(text) > limit or '?' in text:
            return False
        if HASH_NUMBER_RE.search(text) or ORDER_WORD_RE.search(text):
            return False
        # sudo: the message may be processed by the mail gateway or a portal
        # user, neither of whom can read the configuration.
        rule = self.env['luumos.cc.thanks.rule'].sudo()._luumos_cc_thanks_rule(text)
        if not rule:
            return False
        rule.hit_count += 1
        return True

    def _luumos_cc_reopen_after_reply(self, message):
        """Reopen a closed ticket the customer wrote back to."""
        self.ensure_one()
        if self.stage_id.luumos_cc_role not in CLOSED_ROLES:
            return False
        if self._luumos_cc_message_is_thanks(message):
            self._luumos_cc_note(_("The customer replied with a thank-you; the ticket stays closed."))
            return False
        stage = self._luumos_cc_team_stage(('reopened', 'in_progress', 'new'))
        if not stage:
            return False
        self.stage_id = stage
        return True

    @api.model
    def _luumos_cc_cron_close_waiting(self, limit=500):
        """Solve tickets left waiting on the customer for too long."""
        try:
            days = int(self.env['ir.config_parameter'].sudo().get_param(
                WAITING_CLOSE_PARAM, WAITING_CLOSE_DAYS))
        except ValueError:
            days = WAITING_CLOSE_DAYS
        if days <= 0:
            return True
        cutoff = fields.Datetime.now() - timedelta(days=days)
        tickets = self.search([
            ('stage_id.luumos_cc_role', '=', 'waiting_customer'),
            ('date_last_stage_update', '<=', cutoff),
        ], limit=limit)
        for ticket in tickets:
            stage = ticket._luumos_cc_team_stage('solved')
            if not stage:
                continue
            ticket.stage_id = stage
            ticket._luumos_cc_note(_(
                "Solved automatically: waiting on the customer for %s days "
                "without an answer. A reply from them reopens it.", days))
        return True
