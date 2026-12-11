# -*- coding: utf-8 -*-
import re

from odoo import api, fields, models


class LuumosCcThanksRule(models.Model):
    """Decides whether a reply on a closed ticket is only a thank-you.

    Two kinds. A 'Reopens' rule vetoes: if it matches ("but", "not yet",
    "where is"), the ticket reopens whatever else the message says. Only when
    no veto matches may a 'Keeps closed' rule leave the ticket closed. Anything
    the rules are unsure about reopens, because a real question left in a
    closed stage costs far more than one extra click.
    """

    _name = 'luumos.cc.thanks.rule'
    _description = 'Customer Care Thank-You Rule'
    _order = 'kind desc, sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    language = fields.Char(
        help="Label only. Every rule is tried on every message, because "
             "customers mix languages.",
    )
    kind = fields.Selection(
        [
            ('never', 'Reopens'),
            ('thanks', 'Keeps closed'),
        ],
        required=True,
        default='thanks',
        help="All 'Reopens' rules are checked first and veto. A 'Keeps closed' "
             "rule must then match for the ticket to stay closed.",
    )
    match_type = fields.Selection(
        [
            ('contains', 'Contains'),
            ('equals', 'Equals'),
            ('regex', 'Regular expression'),
        ],
        required=True,
        default='regex',
    )
    pattern = fields.Char(
        required=True,
        help="Compared without regard to case against the plain text of the "
             "message. Use \\b word boundaries for short words.",
    )
    note = fields.Char(help="Why this rule exists.")
    hit_count = fields.Integer(readonly=True)

    def _luumos_cc_match(self, text):
        haystack = (text or '').lower()
        if not haystack:
            return self.browse()
        for rule in self:
            needle = (rule.pattern or '').lower()
            if not needle:
                continue
            if rule.match_type == 'contains':
                hit = needle in haystack
            elif rule.match_type == 'equals':
                hit = needle == haystack.strip()
            else:
                try:
                    hit = bool(re.search(needle, haystack, re.IGNORECASE))
                except re.error:
                    hit = False
            if hit:
                return rule
        return self.browse()

    @api.model
    def _luumos_cc_thanks_rule(self, text):
        """The 'Keeps closed' rule that says `text` is a thank-you, or an
        empty set. A matching 'Reopens' rule returns an empty set outright."""
        rules = self.search([])
        blocker = rules.filtered(lambda r: r.kind == 'never')._luumos_cc_match(text)
        if blocker:
            blocker.hit_count += 1
            return self.browse()
        return rules.filtered(lambda r: r.kind == 'thanks')._luumos_cc_match(text)
