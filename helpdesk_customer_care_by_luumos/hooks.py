# -*- coding: utf-8 -*-

# Roles for the stages Helpdesk installs with its default team.
DEFAULT_STAGE_ROLES = {
    'helpdesk.stage_new': 'new',
    'helpdesk.stage_in_progress': 'in_progress',
    'helpdesk.stage_on_hold': 'waiting_customer',
    'helpdesk.stage_solved': 'solved',
    'helpdesk.stage_cancelled': 'cancelled',
}


def post_init_hook(env):
    """Give the standard Helpdesk stages their Customer Care role, unless a
    role was set already."""
    for xmlid, role in DEFAULT_STAGE_ROLES.items():
        stage = env.ref(xmlid, raise_if_not_found=False)
        if stage and not stage.luumos_cc_role:
            stage.luumos_cc_role = role
