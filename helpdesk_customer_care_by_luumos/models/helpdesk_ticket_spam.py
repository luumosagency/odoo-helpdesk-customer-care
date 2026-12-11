# -*- coding: utf-8 -*-
"""Spam: one click moves the ticket out of support and blocks the sender.

Pressing Spam:
- moves the ticket to the non-support inbox, as a noise rule would have;
- writes a noise rule for the sender, so their next mail never reaches an
  agent: for the whole domain when it is a company's own, for the single
  address on a mailbox provider or on a domain a customer has ordered from;
- moves the sender's other open support tickets along with this one.

The rule is an ordinary noise rule: archive it to undo.
"""
from odoo import _, models
from odoo.exceptions import UserError
from odoo.tools import email_normalize

from .helpdesk_stage import CLOSED_ROLES

SPAM_RULE_SEQUENCE = 60

FREEMAIL_DOMAINS = {
    'gmail.com', 'googlemail.com', 'web.de', 'bluewin.ch', 'icloud.com',
    'me.com', 'mac.com', 'aol.com', 'proton.me', 'protonmail.com', 'pm.me',
    't-online.de', 'sunrise.ch', 'hispeed.ch', 'freenet.de', 'mail.ch',
    'orange.fr', 'wanadoo.fr', 'free.fr', 'laposte.net', 'libero.it',
    'virgilio.it', 'yandex.com', 'mail.ru', 'zoho.com', 'posteo.de',
    'mailbox.org', 'seznam.cz', 'wp.pl', 'o2.pl', 'ziggo.nl', 'telenet.be',
    'skynet.be', 'btinternet.com', 'comcast.net', 'gmx.com',
}
FREEMAIL_PREFIXES = ('gmx.', 'hotmail.', 'outlook.', 'live.', 'yahoo.', 'msn.')
# Relays and platforms many unrelated senders share.
SHARED_DOMAINS = {'shopify.com', 'google.com', 'amazon.com', 'facebookmail.com'}


class HelpdeskTicket(models.Model):
    _inherit = 'helpdesk.ticket'

    def _luumos_cc_own_domains(self):
        """Mail domains of the companies and of the helpdesk aliases."""
        domains = set()
        for company in self.env['res.company'].sudo().search([]):
            if company.email and '@' in company.email:
                domains.add(email_normalize(company.email).rpartition('@')[2])
            if 'alias_domain_id' in company._fields and company.alias_domain_id:
                domains.add(company.alias_domain_id.name.lower())
        return {d for d in domains if d}

    def _luumos_cc_sender(self):
        self.ensure_one()
        sender = email_normalize(self.luumos_cc_reply_email or '') \
            or email_normalize(self.partner_email or '')
        if sender:
            return sender
        first = self.env['mail.message'].sudo().search([
            ('model', '=', self._name), ('res_id', '=', self.id),
            ('message_type', '=', 'email'),
        ], order='id asc', limit=1)
        return email_normalize(first.email_from or '') or ''

    def _luumos_cc_spam_pattern(self, sender):
        """('endswith', '@domain') or ('equals', address) for this sender."""
        domain = sender.rpartition('@')[2]
        if (domain in FREEMAIL_DOMAINS or domain.startswith(FREEMAIL_PREFIXES)
                or domain in SHARED_DOMAINS):
            return 'equals', sender
        # Somebody at this company ordered from us: their colleague's next
        # mail may be a real question.
        if self.env['sale.order'].sudo().search_count(
                [('partner_id.email', '=ilike', '%@' + domain)], limit=1):
            return 'equals', sender
        return 'endswith', '@' + domain

    def _luumos_cc_spam_rule(self, sender):
        match_type, pattern = self._luumos_cc_spam_pattern(sender)
        Rule = self.env['luumos.cc.noise.rule'].sudo().with_context(active_test=False)
        rule = Rule.search([
            ('field_name', '=', 'email_from'),
            ('match_type', '=', match_type),
            ('pattern', '=ilike', pattern),
        ], limit=1)
        if rule:
            rule.active = True
            return rule
        return Rule.create({
            'name': _('Spam: %s', pattern),
            'sequence': SPAM_RULE_SEQUENCE,
            'field_name': 'email_from',
            'match_type': match_type,
            'pattern': pattern,
            'classification': 'spam',
            'note': _('Marked as spam by %(user)s on ticket %(ref)s.',
                      user=self.env.user.name, ref=self.ticket_ref or self.id),
        })

    def _luumos_cc_open_tickets_from(self, rule):
        self.ensure_one()
        needle = rule.pattern.lstrip('@')
        candidates = self.search([
            ('id', '!=', self.id),
            ('luumos_cc_kind', '=', 'support'),
            ('stage_id.luumos_cc_role', 'not in', list(CLOSED_ROLES)),
            '|', ('luumos_cc_reply_email', 'ilike', needle),
            ('partner_email', 'ilike', needle),
        ])
        return candidates.filtered(
            lambda t: rule._luumos_cc_match({'email_from': t._luumos_cc_sender()}))

    def action_luumos_cc_mark_spam(self):
        own = self._luumos_cc_own_domains()
        for ticket in self:
            sender = ticket._luumos_cc_sender()
            if not sender:
                raise UserError(_(
                    "This ticket has no sender address, so there is nobody to "
                    "block. Set its Kind by hand."))
            if sender.rpartition('@')[2] in own:
                raise UserError(_(
                    "%s is one of your own addresses and cannot be blocked.", sender))
            rule = ticket._luumos_cc_spam_rule(sender)
            others = ticket._luumos_cc_open_tickets_from(rule)
            (ticket | others)._luumos_cc_route_out({
                'luumos_cc_kind': 'spam',
                'luumos_cc_noise_rule_id': rule.id,
            })
            note = _(
                "Marked as spam by %(user)s. Mail from %(pattern)s now goes to "
                "the non-support inbox (noise rule \"%(rule)s\"). To undo, "
                "archive the rule and set Kind back to Support.",
                user=self.env.user.name, pattern=rule.pattern, rule=rule.name)
            if others:
                note += ' ' + _("Also moved: %s.", ', '.join(
                    '#%s' % (t.ticket_ref or t.id) for t in others))
            ticket._luumos_cc_note(note)
        return True
