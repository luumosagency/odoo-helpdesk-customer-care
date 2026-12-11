# -*- coding: utf-8 -*-
"""The same customer writing again before we answered.

Each mail opens its own ticket, so the follow-up with the forgotten photo or
order number is easily answered as if it were the whole story. Merging cannot
tell "more about my first question" from "a second question", so the ticket
shows the others and the agent decides.
"""
from datetime import timedelta

from odoo import _, api, fields, models

from .helpdesk_stage import CLOSED_ROLES

RELATED_WINDOW_PARAM = 'helpdesk_customer_care_by_luumos.related_window_hours'
RELATED_WINDOW_HOURS = 72


class HelpdeskTicket(models.Model):
    _inherit = 'helpdesk.ticket'

    luumos_cc_related_ticket_ids = fields.Many2many(
        'helpdesk.ticket',
        compute='_compute_luumos_cc_related_tickets',
        string='Other Open Tickets',
        help="Open support tickets of the same customer created around the "
             "same time as this one.",
    )
    luumos_cc_related_ticket_count = fields.Integer(
        string='Number of Other Open Tickets', compute='_compute_luumos_cc_related_tickets')

    @api.depends('partner_id', 'partner_email', 'create_date', 'stage_id')
    def _compute_luumos_cc_related_tickets(self):
        for ticket in self:
            others = ticket._luumos_cc_related_open_tickets()
            ticket.luumos_cc_related_ticket_ids = others
            ticket.luumos_cc_related_ticket_count = len(others)

    def _luumos_cc_related_open_tickets(self):
        self.ensure_one()
        if self.partner_id:
            who = [('partner_id', 'child_of', self.partner_id.commercial_partner_id.id)]
        elif self.partner_email:
            who = [('partner_email', '=ilike', self.partner_email)]
        else:
            return self.browse()
        try:
            hours = int(self.env['ir.config_parameter'].sudo().get_param(
                RELATED_WINDOW_PARAM, RELATED_WINDOW_HOURS))
        except ValueError:
            hours = RELATED_WINDOW_HOURS
        anchor = self.create_date or fields.Datetime.now()
        window = timedelta(hours=hours)
        return self.search(who + [
            ('id', '!=', self._origin.id or 0),
            ('luumos_cc_kind', '=', 'support'),
            ('stage_id.luumos_cc_role', 'not in', list(CLOSED_ROLES)),
            ('create_date', '>=', anchor - window),
            ('create_date', '<=', anchor + window),
        ], order='create_date asc')

    def action_luumos_cc_open_related_tickets(self):
        self.ensure_one()
        tickets = self.luumos_cc_related_ticket_ids
        action = {
            'type': 'ir.actions.act_window',
            'res_model': 'helpdesk.ticket',
            'name': _('Other Open Tickets'),
        }
        if len(tickets) == 1:
            action.update(view_mode='form', res_id=tickets.id)
        else:
            action.update(view_mode='list,form', domain=[('id', 'in', tickets.ids)])
        return action
