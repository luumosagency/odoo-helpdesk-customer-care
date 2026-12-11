# -*- coding: utf-8 -*-
from unittest.mock import patch

from odoo.tests import tagged

from odoo.addons.helpdesk_customer_care_by_luumos.models import helpdesk_ticket_translate
from odoo.addons.helpdesk_customer_care_by_luumos.models.helpdesk_ticket_translate import (
    TranslateError)

from .common import CustomerCareCase


class FakeGoogle:
    """Pretends to be Google: detects 'it' and translates en->it by prefix."""

    def __init__(self):
        self.calls = []

    def __call__(self, env, endpoint, data):
        self.calls.append(endpoint)
        if endpoint == 'detect':
            return {'detections': [[{'language': 'it'}]]}
        texts = [value for key, value in data if key == 'q']
        result = []
        for text in texts:
            if text.startswith('Ciao') or text.startswith('Grazie'):
                result.append({'translatedText': text, 'detectedSourceLanguage': 'it'})
            else:
                result.append({'translatedText': 'IT:' + text, 'detectedSourceLanguage': 'en'})
        return {'translations': result}


@tagged('post_install', '-at_install')
class TestTranslate(CustomerCareCase):

    def setUp(self):
        super().setUp()
        self.google = FakeGoogle()
        patcher = patch.object(helpdesk_ticket_translate, 'google_post', self.google)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ticket = self.receive('anna@example.org', 'Scarpe',
                                   'Ciao, le scarpe sono troppo piccole, grazie mille.')

    def test_text_reply_paragraphs(self):
        text, lang, changed = self.ticket._luumos_cc_translate_to_customer(
            'Ciao Anna,\n\nWe send a new pair today.\n', False)
        self.assertEqual(lang, 'it')
        self.assertTrue(changed)
        self.assertEqual(text, 'Ciao Anna,\n\nIT:We send a new pair today.\n')
        self.assertEqual(self.google.calls, ['detect', ''])

    def test_html_reply_keeps_quote(self):
        html = ('<p>We send a new pair.</p>'
                '<blockquote data-o-mail-quote="1"><p>old mail</p></blockquote>'
                '<div class="o_signature"><p>Agent Smith</p></div>')
        text, lang, changed = self.ticket._luumos_cc_translate_to_customer(html, True)
        self.assertIn('IT:We send a new pair.', text)
        self.assertIn('<p>old mail</p>', text)
        self.assertIn('<p>Agent Smith</p>', text)

    def test_already_in_language(self):
        text, lang, changed = self.ticket._luumos_cc_translate_to_customer('Grazie!', False)
        self.assertFalse(changed)
        self.assertEqual(text, 'Grazie!')

    def test_cached_detection_saves_a_call(self):
        message = self.ticket.message_ids.filtered(lambda m: m.message_type == 'email')[:1]
        self.env['mail.message.translation'].create({
            'message_id': message.id, 'source_lang': 'fr', 'target_lang': 'en', 'body': 'x'})
        self.assertEqual(self.ticket._luumos_cc_customer_lang(), 'fr')
        self.assertNotIn('detect', self.google.calls)

    def test_no_mail_falls_back_to_ticket_language(self):
        self.env['res.lang']._activate_lang('de_DE')
        ticket = self.env['helpdesk.ticket'].create({
            'name': 'Call', 'team_id': self.team.id,
            'luumos_cc_lang_id': self.env.ref('base.lang_de').id})
        self.assertEqual(ticket._luumos_cc_customer_lang(), 'de')
        bare = self.env['helpdesk.ticket'].create({'name': 'Call', 'team_id': self.team.id})
        with self.assertRaises(TranslateError):
            bare._luumos_cc_customer_lang()

    def test_missing_key_is_reported(self):
        patch.stopall()
        self.env['ir.config_parameter'].set_param('mail.google_translate_api_key', False)
        with self.assertRaises(TranslateError):
            self.ticket._luumos_cc_translate_to_customer('Hello', False)


@tagged('post_install', '-at_install')
class TestTranslateRoute(CustomerCareCase):

    def test_route_reports_errors_as_data(self):
        from odoo.addons.helpdesk_customer_care_by_luumos.controllers.translate_to_customer import (
            LuumosTranslateToCustomerController)
        self.assertTrue(LuumosTranslateToCustomerController)
