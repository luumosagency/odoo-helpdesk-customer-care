# -*- coding: utf-8 -*-
import uuid

from odoo.tests import TransactionCase


class CustomerCareCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, mail_create_nolog=True))
        cls.company = cls.env.company
        cls.company.write({'email': 'shop@example.com', 'phone': '+41 44 000 00 00'})
        cls.team = cls.env.ref('helpdesk.helpdesk_team1')
        cls.stage_new = cls.env.ref('helpdesk.stage_new')
        cls.stage_progress = cls.env.ref('helpdesk.stage_in_progress')
        cls.stage_waiting = cls.env.ref('helpdesk.stage_on_hold')
        cls.stage_solved = cls.env.ref('helpdesk.stage_solved')
        cls.stage_cancelled = cls.env.ref('helpdesk.stage_cancelled')
        cls.sink = cls.env.ref('helpdesk_customer_care_by_luumos.team_non_support')
        cls.agent = cls.env['res.users'].create({
            'name': 'Agent Smith',
            'login': 'cc_agent',
            'email': 'agent@example.com',
            'groups_id': [(6, 0, [
                cls.env.ref('helpdesk.group_helpdesk_user').id,
                cls.env.ref('sales_team.group_sale_salesman').id,
            ])],
        })
        cls.team.member_ids = [(4, cls.agent.id)]
        cls.customer = cls.env['res.partner'].create({
            'name': 'Anna Muster',
            'email': 'anna@example.org',
            'phone': '+41 79 123 45 67',
            'street': 'Bahnhofstrasse 12',
            'zip': '8001',
            'city': 'Zürich',
        })
        cls.other_customer = cls.env['res.partner'].create({
            'name': 'Bruno Beispiel',
            'email': 'bruno@example.net',
            'street': 'Seeweg 3',
            'zip': '3000',
            'city': 'Bern',
        })
        cls.product = cls.env['product.product'].create({
            'name': 'Practice Shoe',
            'type': 'consu',
            'list_price': 89.0,
        })
        cls.order = cls._create_order(cls.customer, client_ref='1042')
        cls.delivery = cls.order.picking_ids.filtered(lambda p: p.picking_type_code == 'outgoing')
        cls.order_other = cls._create_order(cls.other_customer)

    @classmethod
    def _create_order(cls, partner, client_ref=False, confirm=True):
        order = cls.env['sale.order'].create({
            'partner_id': partner.id,
            'client_order_ref': client_ref,
            'order_line': [(0, 0, {
                'product_id': cls.product.id,
                'product_uom_qty': 1,
                'price_unit': 89.0,
                'tax_id': [(6, 0, [])],
            })],
        })
        if confirm:
            order.action_confirm()
        return order

    def receive(self, email_from, subject, body, reply_to_ticket=None, model='helpdesk.ticket'):
        """Run one mail through the mail gateway, as the mail server would.

        A reply threads onto `reply_to_ticket` through In-Reply-To."""
        headers = ''
        if reply_to_ticket:
            first = self.env['mail.message'].search([
                ('model', '=', 'helpdesk.ticket'), ('res_id', '=', reply_to_ticket.id),
                ('message_id', '!=', False),
            ], order='id asc', limit=1)
            headers = 'In-Reply-To: %s\n' % first.message_id
        raw = (
            'Return-Path: <{frm}>\n'
            'To: support@example.com\n'
            'From: {frm}\n'
            'Subject: {subject}\n'
            'Message-ID: <{mid}@example.org>\n'
            '{headers}'
            'MIME-Version: 1.0\n'
            'Content-Type: text/plain; charset=utf-8\n'
            'Content-Transfer-Encoding: 8bit\n'
            '\n'
            '{body}\n'
        ).format(frm=email_from, subject=subject, mid=uuid.uuid4().hex,
                 headers=headers, body=body)
        res_id = self.env['mail.thread'].message_process(
            model, raw.encode(), custom_values={'team_id': self.team.id})
        return self.env['helpdesk.ticket'].browse(res_id)

    def notified(self, partner):
        """Mail notifications to `partner`: force-sent mail is deleted in
        tests, the notification stays."""
        self.env.cr.precommit.run()
        return self.env['mail.notification'].search([
            ('res_partner_id', '=', partner.id), ('notification_type', '=', 'email')])

    def mails_to(self, email):
        # Tracking mail (stage templates) goes out on precommit.
        self.env.cr.precommit.run()
        return self.env['mail.mail'].search([
            '|', ('email_to', 'ilike', email), ('recipient_ids.email', '=ilike', email)])
