# -*- coding: utf-8 -*-
from odoo.http import Controller, request, route

from ..models.helpdesk_ticket_translate import TranslateError, lang_display_name


class LuumosTranslateToCustomerController(Controller):

    @route('/helpdesk_customer_care_by_luumos/translate_to_customer', type='json', auth='user')
    def translate_to_customer(self, ticket_id, content, is_html=False):
        ticket = request.env['helpdesk.ticket'].browse(int(ticket_id)).exists()
        if not ticket:
            raise request.not_found()
        ticket.check_access('read')
        try:
            translated, lang, changed = ticket._luumos_cc_translate_to_customer(
                content, bool(is_html))
        except TranslateError as err:
            return {'error': str(err)}
        return {
            'content': translated,
            'changed': changed,
            'lang_name': lang_display_name(request.env, lang),
        }
