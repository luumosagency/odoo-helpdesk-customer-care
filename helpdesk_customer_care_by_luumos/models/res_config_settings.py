# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    luumos_cc_auto_identity_check = fields.Boolean(
        string='Send Identity Checks Automatically',
        config_parameter='helpdesk_customer_care_by_luumos.auto_identity_check',
        help="When a ticket is matched to an order quoted by someone writing "
             "from another address, mail them the identity check right away "
             "instead of waiting for an agent to press the button.",
    )
    luumos_cc_waiting_close_days = fields.Integer(
        string='Solve After (Days Waiting on Customer)',
        config_parameter='helpdesk_customer_care_by_luumos.waiting_close_days',
        default=7,
        help="Tickets in a stage with the role 'Waiting on the customer' are "
             "solved with a note after this many days without an answer. "
             "0 switches this off.",
    )
    luumos_cc_thanks_max_chars = fields.Integer(
        string='Longest Thank-You (Characters)',
        config_parameter='helpdesk_customer_care_by_luumos.thanks_max_chars',
        default=240,
        help="A reply on a closed ticket longer than this always reopens it.",
    )
    luumos_cc_related_window_hours = fields.Integer(
        string='Related Tickets Window (Hours)',
        config_parameter='helpdesk_customer_care_by_luumos.related_window_hours',
        default=72,
        help="Open tickets of the same customer created this many hours "
             "before or after a ticket are shown on it.",
    )
