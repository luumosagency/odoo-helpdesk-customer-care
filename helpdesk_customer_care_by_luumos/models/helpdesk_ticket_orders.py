# -*- coding: utf-8 -*-
"""The order knows about its tickets.

Whoever opens an order (the warehouse checking a return, accounting chasing a
refund) sees that the customer wrote about it and whether that is settled:
- an internal note on the order when a ticket is linked to it, closed,
  reopened, moved to another order or found not to be support;
- a Tickets button on the order with the live count of open tickets.

"Linked" means the ticket's chosen order (Sales Order on the ticket), not the
list of the customer's orders, which would announce one ticket on twenty
orders. Each order is told about a ticket once.
"""
from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.tools import html2plaintext

from .helpdesk_stage import CLOSED_ROLES

ORDER_TICKET_KINDS = ('support', 'review')
SUMMARY_LIMIT = 200


class HelpdeskTicket(models.Model):
    _inherit = 'helpdesk.ticket'

    luumos_cc_noted_order_ids = fields.Many2many(
        'sale.order',
        'helpdesk_ticket_luumos_cc_noted_order_rel',
        'ticket_id',
        'order_id',
        string='Orders Told About This Ticket',
        copy=False,
    )

    def _luumos_cc_order_note_body(self, headline):
        self.ensure_one()
        ticket = self.sudo()
        facts = [
            _("Team: %s", ticket.team_id.name or '-'),
            _("Stage: %s", ticket.stage_id.name or '-'),
        ]
        if ticket.user_id:
            facts.append(_("Assigned to: %s", ticket.user_id.name))
        summary = ' '.join(html2plaintext(ticket.name or '').split())
        if len(summary) > SUMMARY_LIMIT:
            summary = summary[:SUMMARY_LIMIT - 1].rstrip() + '…'
        link = Markup(
            '<a href="/odoo/helpdesk.ticket/%(id)s" class="o-discuss-mention" '
            'data-oe-model="helpdesk.ticket" data-oe-id="%(id)s">#%(ref)s – %(summary)s</a>'
        ) % {'id': ticket.id, 'ref': ticket.ticket_ref or ticket.id, 'summary': summary}
        return Markup('<p><b>%s</b> %s<br/>%s</p>') % (headline, link, escape(' · '.join(facts)))

    def _luumos_cc_order_note(self, orders, headline):
        body = self._luumos_cc_order_note_body(headline)
        for order in orders.sudo():
            # A note, never a message: customers often follow their orders.
            order.message_post(body=body, message_type='comment',
                               subtype_xmlid='mail.mt_note')

    def _luumos_cc_headline(self, event):
        return {
            'opened': _("Ticket opened"),
            'linked': _("Ticket linked"),
            'solved': _("Ticket solved"),
            'cancelled': _("Ticket cancelled"),
            'reopened': _("Ticket reopened"),
            'unlinked': _("Ticket moved to another order"),
            'not_support': _("Ticket closed: not a customer request"),
        }[event]

    def _luumos_cc_announce_on_orders(self, orders):
        self.ensure_one()
        if self.luumos_cc_kind not in ORDER_TICKET_KINDS:
            return
        orders = orders - self.luumos_cc_noted_order_ids
        if not orders:
            return
        self._luumos_cc_order_note(orders, self._luumos_cc_headline(
            'linked' if self._luumos_cc_is_closed() else 'opened'))
        self.luumos_cc_noted_order_ids = [fields.Command.link(o.id) for o in orders]

    def _luumos_cc_report_state_on_orders(self, was_closed, old_kind):
        self.ensure_one()
        orders = self.luumos_cc_noted_order_ids & self.sale_order_id
        if not orders or old_kind not in ORDER_TICKET_KINDS:
            return
        if self.luumos_cc_kind not in ORDER_TICKET_KINDS:
            self._luumos_cc_order_note(orders, self._luumos_cc_headline('not_support'))
            return
        closed = self._luumos_cc_is_closed()
        if closed == was_closed:
            return
        if not closed:
            event = 'reopened'
        elif self.stage_id.luumos_cc_role == 'solved':
            event = 'solved'
        else:
            event = 'cancelled'
        self._luumos_cc_order_note(orders, self._luumos_cc_headline(event))

    @api.model_create_multi
    def create(self, vals_list):
        tickets = super().create(vals_list)
        for ticket in tickets.filtered('sale_order_id'):
            ticket._luumos_cc_announce_on_orders(ticket.sale_order_id)
        return tickets

    def write(self, vals):
        linked = 'sale_order_id' in vals
        staged = 'stage_id' in vals
        kind = 'luumos_cc_kind' in vals
        if not (linked or staged or kind):
            return super().write(vals)
        before = {
            t.id: (t.sale_order_id, t._luumos_cc_is_closed(), t.luumos_cc_kind)
            for t in self
        }
        res = super().write(vals)
        for ticket in self:
            old_order, was_closed, old_kind = before[ticket.id]
            if staged or kind:
                ticket._luumos_cc_report_state_on_orders(was_closed, old_kind)
            if linked:
                left = (old_order - ticket.sale_order_id) & ticket.luumos_cc_noted_order_ids
                if left and ticket.luumos_cc_kind in ORDER_TICKET_KINDS:
                    ticket._luumos_cc_order_note(left, ticket._luumos_cc_headline('unlinked'))
                ticket._luumos_cc_announce_on_orders(ticket.sale_order_id - old_order)
            elif kind:
                ticket._luumos_cc_announce_on_orders(ticket.sale_order_id)
        return res


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    luumos_cc_ticket_count = fields.Integer(
        string='Tickets', compute='_compute_luumos_cc_tickets')
    luumos_cc_open_ticket_count = fields.Integer(
        string='Open Tickets', compute='_compute_luumos_cc_tickets')

    def _luumos_cc_ticket_domain(self):
        return [('luumos_cc_kind', 'in', ORDER_TICKET_KINDS),
                ('sale_order_id', 'in', self.ids)]

    def _compute_luumos_cc_tickets(self):
        Ticket = self.env['helpdesk.ticket'].sudo()
        counts = {order.id: [0, 0] for order in self}
        if self.ids:
            for ticket in Ticket.search(self._luumos_cc_ticket_domain()):
                counts[ticket.sale_order_id.id][0] += 1
                if ticket.stage_id.luumos_cc_role not in CLOSED_ROLES:
                    counts[ticket.sale_order_id.id][1] += 1
        for order in self:
            order.luumos_cc_ticket_count, order.luumos_cc_open_ticket_count = \
                counts.get(order.id, (0, 0))

    def action_luumos_cc_open_tickets(self):
        self.ensure_one()
        tickets = self.env['helpdesk.ticket'].search(self._luumos_cc_ticket_domain())
        action = {
            'type': 'ir.actions.act_window',
            'res_model': 'helpdesk.ticket',
            'name': _('Tickets'),
            'context': {'create': False},
        }
        if len(tickets) == 1:
            action.update(view_mode='form', res_id=tickets.id)
        else:
            action.update(view_mode='list,form', domain=[('id', 'in', tickets.ids)])
        return action
