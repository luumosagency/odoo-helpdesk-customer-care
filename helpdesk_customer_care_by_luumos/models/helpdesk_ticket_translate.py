# -*- coding: utf-8 -*-
"""Translate what an agent writes into the customer's language.

The button sits in the reply box: the agent sees the translation and can undo
it before sending. Nothing is translated on send, because a wrong translation
of an amount or a date has to be in front of a person first.

The customer's language is the one their latest mail is written in, as
Google detects it, so any language Google knows works. When an agent already
translated that mail with Odoo's Translate, the detected language is reused
and no call is made. With no mail to read, the ticket's Customer Language
decides.

Each paragraph is translated on its own, so a reply that mixes a draft in the
customer's language with lines in the agent's own keeps the first and
translates the second. Quoted history and the signature are left alone.

Uses Odoo's own Google Translate key (Settings > Discuss).
"""
import babel
import requests
from lxml import html as lxml_html
from markupsafe import escape

from odoo import _, models

GOOGLE_URL = 'https://translation.googleapis.com/language/translate/v2/'
# Odoo allows 3 seconds for a chat message. A reply is longer, and Google
# takes longer over it.
TRANSLATE_TIMEOUT = 15
# Google takes up to 128 texts per request.
TRANSLATE_BATCH = 100
# Enough of a customer mail to tell its language, without paying for the
# quoted thread underneath it.
DETECT_CHARS = 600
# A paragraph shorter than this ("Ciao,", "Hello") does not say which
# language the customer writes in.
OWN_WORDS_CHARS = 20
TEXT_BLOCKS = {
    'p', 'div', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
    'blockquote', 'td', 'th', 'pre', 'dd', 'dt',
}


class TranslateError(Exception):
    """Something to show the agent instead of a translation."""


def google_post(env, endpoint, data):
    # sudo: ir.config_parameter - reading the key Odoo's own translation uses
    api_key = env['ir.config_parameter'].sudo().get_param(
        'mail.google_translate_api_key')
    if not api_key:
        raise TranslateError(env._("Translation is not set up: add a Google "
                                   "Translate key in Settings > Discuss."))
    try:
        response = requests.post(f'{GOOGLE_URL}{endpoint}?key={api_key}',
                                 data=data, timeout=TRANSLATE_TIMEOUT)
        response.raise_for_status()
        return response.json()['data']
    except requests.exceptions.HTTPError as err:
        try:
            message = err.response.json()['error']['message']
        except ValueError:
            message = str(err)
        raise TranslateError(message) from err
    except requests.exceptions.RequestException as err:
        raise TranslateError(str(err)) from err


def lang_display_name(env, code):
    try:
        return babel.Locale.parse(code, sep='-').get_display_name(env.user.lang)
    except (babel.UnknownLocaleError, ValueError):
        return code


def _skipped(el):
    """Quoted history and the signature are not the agent's words."""
    for node in [el, *el.iterancestors()]:
        if node.get('data-o-mail-quote') is not None:
            return True
        if {'o_signature', 'o_mail_signature'} & set(node.get('class', '').split()):
            return True
    return False


def _is_block(el):
    return isinstance(el.tag, str) and (
        el.tag in TEXT_BLOCKS
        or any(True for _d in el.iterdescendants(*TEXT_BLOCKS)))


def _wrap_loose_runs(el):
    """Put each run of loose text and inline tags between blocks in a <span>.

    Some mail clients write the customer's own lines straight into the outer
    <div>, with the quoted mail as a <div> after them. Wrapping them makes
    those lines a unit of their own.
    """
    text, el.text = el.text, None
    children = list(el)
    for child in children:
        el.remove(child)
    run = None

    def add_text(value):
        nonlocal run
        if not value:
            return
        if run is None:
            if not value.strip():
                if len(el):
                    el[-1].tail = (el[-1].tail or '') + value
                else:
                    el.text = (el.text or '') + value
                return
            run = lxml_html.Element('span')
            el.append(run)
        if len(run):
            run[-1].tail = (run[-1].tail or '') + value
        else:
            run.text = (run.text or '') + value

    add_text(text)
    for child in children:
        tail, child.tail = child.tail, None
        if _is_block(child):
            run = None
            el.append(child)
        else:
            if run is None:
                run = lxml_html.Element('span')
                el.append(run)
            run.append(child)
        add_text(tail)


def text_units(root):
    """Every piece of `root` with text and no block inside it, in order.

    Changes `root`: loose text next to blocks is wrapped in a <span> so it can
    be translated and put back like any paragraph.
    """
    units = []

    def visit(el):
        if not any(_is_block(child) for child in el):
            if (el.text_content() or '').strip():
                units.append(el)
            return
        _wrap_loose_runs(el)
        for child in el:
            if isinstance(child.tag, str):
                visit(child)

    visit(root)
    return units


def customer_words(units):
    """The unit whose language is the customer's language, or None.

    The first of the customer's own paragraphs (not quoted history) that is
    long enough to tell: a short "Ciao," on its own is too little to guess
    from. Only that one, because a forwarded mail is not always marked as a
    quote, and anything after it may be someone else's words.
    """
    own = [el for el in units if not _skipped(el)] or units
    for el in own:
        if len((el.text_content() or '').strip()) >= OWN_WORDS_CHARS:
            return el
    return own[0] if own else None


def _inner_html(el):
    return str(escape(el.text or '')) + ''.join(
        lxml_html.tostring(child, encoding='unicode') for child in el)


def _set_inner_html(el, content):
    fragment = lxml_html.fragment_fromstring(content, create_parent='div')
    for child in list(el):
        el.remove(child)
    el.text = fragment.text
    for child in list(fragment):
        el.append(child)


class HelpdeskTicket(models.Model):
    _inherit = 'helpdesk.ticket'

    def _luumos_cc_customer_lang(self):
        """The Google language code to answer this customer in."""
        self.ensure_one()
        inbound = self.env['mail.message'].search([
            ('model', '=', 'helpdesk.ticket'),
            ('res_id', '=', self.id),
            ('message_type', '=', 'email'),
        ], order='id desc', limit=10).filtered(
            lambda m: not (m.author_id.user_ids and any(
                not user.share for user in m.author_id.user_ids)))[:1]
        if inbound:
            # sudo: mail.message.translation - the language Odoo detected when
            # an agent translated this message, which they can read.
            cached = self.env['mail.message.translation'].sudo().search(
                [('message_id', '=', inbound.id)], limit=1)
            if cached:
                return cached.source_lang
            # The customer's own lines, not the whole body: a few Italian
            # lines above a long forwarded English mail read as English.
            root = lxml_html.fragment_fromstring(
                str(inbound.body or ''), create_parent='div')
            own = customer_words(text_units(root))
            text = (own.text_content() or '')[:DETECT_CHARS].strip() if own is not None else ''
            if text:
                detection = google_post(self.env, 'detect', {'q': text})
                code = detection['detections'][0][0]['language']
                if code and code != 'und':
                    return code
        if self.luumos_cc_lang_id:
            return self.luumos_cc_lang_id.code.split('_')[0]
        raise TranslateError(_("The customer's language is unknown: the ticket "
                               "has no mail from them and no Customer Language."))

    def _luumos_cc_translate_to_customer(self, content, is_html):
        """`content` in the customer's language.

        Returns (translated, lang_code, changed). `changed` is False when every
        paragraph already was in that language.
        """
        self.ensure_one()
        target = self._luumos_cc_customer_lang()
        if is_html:
            root = lxml_html.fragment_fromstring(content or '', create_parent='div')
            blocks = [
                el for el in root.iter(*TEXT_BLOCKS)
                if el is not root
                and not any(True for _d in el.iterdescendants(*TEXT_BLOCKS))
                and not _skipped(el)
                and (el.text_content() or '').strip()
            ]
            if not blocks and (root.text_content() or '').strip():
                blocks = [root]
            texts = [_inner_html(el) for el in blocks]
        else:
            lines = (content or '').split('\n')
            indexes = [i for i, line in enumerate(lines) if line.strip()]
            texts = [lines[i] for i in indexes]
        if not texts:
            return content, target, False

        translated, changed = [], False
        for start in range(0, len(texts), TRANSLATE_BATCH):
            batch = texts[start:start + TRANSLATE_BATCH]
            data = [('q', text) for text in batch] + [
                ('target', target), ('format', 'html' if is_html else 'text')]
            for original, result in zip(
                    batch, google_post(self.env, '', data)['translations']):
                if result.get('detectedSourceLanguage', '').split('-')[0] == target.split('-')[0]:
                    translated.append(original)
                else:
                    translated.append(result['translatedText'])
                    changed = True

        if is_html:
            for el, text in zip(blocks, translated):
                _set_inner_html(el, text)
            result = _inner_html(root)
        else:
            for i, text in zip(indexes, translated):
                lines[i] = text
            result = '\n'.join(lines)
        return result, target, changed
