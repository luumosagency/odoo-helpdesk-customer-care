# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .helpdesk_stage import CLOSED_ROLES


class HelpdeskTicket(models.Model):
    _inherit = 'helpdesk.ticket'

    luumos_cc_can_solve = fields.Boolean(
        string='Can Be Solved', compute='_compute_luumos_cc_can_solve')

    @api.depends('stage_id', 'team_id', 'luumos_cc_kind')
    def _compute_luumos_cc_can_solve(self):
        for ticket in self:
            ticket.luumos_cc_can_solve = bool(
                ticket.luumos_cc_kind == 'support'
                and ticket.stage_id.luumos_cc_role not in CLOSED_ROLES
                and ticket._luumos_cc_team_stage('solved'))

    def action_luumos_cc_solve(self):
        """Move the ticket to its team's Solved stage in one click."""
        for ticket in self:
            stage = ticket._luumos_cc_team_stage('solved')
            if not stage:
                raise UserError(_(
                    "Team %s has no stage with the Solved role. Set the role "
                    "on its Solved stage under Helpdesk > Configuration > "
                    "Customer Care > Stages and Roles.", ticket.team_id.name or '-'))
            ticket.stage_id = stage
        return True
