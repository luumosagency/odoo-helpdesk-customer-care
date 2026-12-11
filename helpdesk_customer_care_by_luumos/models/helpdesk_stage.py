# -*- coding: utf-8 -*-
from odoo import fields, models

STAGE_ROLES = [
    ('new', 'New'),
    ('in_progress', 'In progress'),
    ('waiting_customer', 'Waiting on the customer'),
    ('waiting_other', 'Waiting on a third party'),
    ('reopened', 'Reopened'),
    ('solved', 'Solved'),
    ('cancelled', 'Cancelled'),
]

# A ticket in one of these is settled. Deliberately not `fold`: waiting
# stages are usually folded too, and a ticket waiting on the customer's answer
# is not done.
CLOSED_ROLES = ('solved', 'cancelled')


class HelpdeskStage(models.Model):
    _inherit = 'helpdesk.stage'

    luumos_cc_role = fields.Selection(
        STAGE_ROLES,
        string='Customer Care Role',
        help="What this stage means to Customer Care. Solved and Cancelled "
             "count as closed. A customer reply moves a ticket out of "
             "'Waiting on the customer' into 'In progress', and out of a "
             "closed stage into 'Reopened' (or 'In progress' when the team "
             "has no Reopened stage). Tickets left in 'Waiting on the "
             "customer' are solved automatically after the number of days "
             "set in the Helpdesk settings.",
    )
