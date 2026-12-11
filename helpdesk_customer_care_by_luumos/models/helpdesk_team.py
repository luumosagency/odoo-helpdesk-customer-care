# -*- coding: utf-8 -*-
from odoo import api, fields, models


class HelpdeskTeam(models.Model):
    _inherit = 'helpdesk.team'

    luumos_cc_is_sink = fields.Boolean(
        string='Non-Support Inbox',
        help="Mail classified as non-support by a noise rule (notifications, "
             "newsletters, vendor mail, phishing, spam) is moved to this team "
             "unless the rule names a team of its own. Give it no SLA and no "
             "rating, so none of that mail counts in the reports.",
    )

    @api.model
    def _luumos_cc_sink_team(self):
        return self.sudo().search([('luumos_cc_is_sink', '=', True)], limit=1)

    def _luumos_cc_stage(self, roles):
        """The first stage of this team with one of `roles`, in role order."""
        self.ensure_one()
        if isinstance(roles, str):
            roles = (roles,)
        stages = self.stage_ids.sorted('sequence')
        for role in roles:
            stage = stages.filtered(lambda s: s.luumos_cc_role == role)[:1]
            if stage:
                return stage
        return self.env['helpdesk.stage']
