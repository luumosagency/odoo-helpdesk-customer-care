# -*- coding: utf-8 -*-
import re

from odoo import api, fields, models
from odoo.tools import email_normalize

NON_SUPPORT_KINDS = [
    ('notification', 'System notification'),
    ('vendor', 'Vendor / supplier'),
    ('marketing', 'Marketing / cold outreach'),
    ('phishing', 'Phishing'),
    ('spam', 'Spam'),
    ('review', 'Review notification'),
]


class LuumosCcNoiseRule(models.Model):
    """Rule-based classification of inbound mail that is not support.

    A large share of what reaches a shop's support inbox is not a customer
    asking anything: system notifications, newsletters, vendor pitches,
    phishing. It is highly patterned, so plain rules catch most of it at no
    cost. Anything no rule matches stays support and reaches a person, which
    is the safe direction to fail in.
    """

    _name = 'luumos.cc.noise.rule'
    _description = 'Customer Care Noise Rule'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    field_name = fields.Selection(
        [
            ('email_from', 'Sender'),
            ('subject', 'Subject'),
            ('body', 'Body'),
        ],
        string='Match On',
        required=True,
        default='email_from',
    )
    match_type = fields.Selection(
        [
            ('contains', 'Contains'),
            ('equals', 'Equals'),
            ('endswith', 'Ends with'),
            ('regex', 'Regular expression'),
        ],
        required=True,
        default='contains',
    )
    pattern = fields.Char(
        required=True,
        help="Compared without regard to case. To match a whole sender domain "
             "use 'Ends with' and include the @ (for example @example.com), "
             "so that a lookalike domain does not match.",
    )
    classification = fields.Selection(
        NON_SUPPORT_KINDS,
        required=True,
        default='marketing',
        help="What a matching ticket is classified as. A rule can only take a "
             "ticket out of support, never put one back.",
    )
    team_id = fields.Many2one(
        'helpdesk.team',
        string='Move to Team',
        help="Where matching tickets go. Leave empty to use the team marked "
             "as Non-Support Inbox.",
    )
    note = fields.Char(help="Why this rule exists.")
    hit_count = fields.Integer(
        readonly=True,
        help="How many tickets this rule has classified.",
    )

    def _luumos_cc_match(self, values):
        """The first rule of this set matching `values`, or an empty set.

        `values` holds the raw inbound 'email_from', 'subject' and 'body'.
        """
        for rule in self:
            haystack = (values.get(rule.field_name) or '').lower()
            if rule.field_name == 'email_from' and rule.match_type in ('equals', 'endswith'):
                # Compare the bare address: 'Shop <info@example.com>' neither
                # equals nor ends with info@example.com.
                haystack = email_normalize(haystack) or haystack
            needle = (rule.pattern or '').lower()
            if not haystack or not needle:
                continue
            if rule.match_type == 'contains':
                hit = needle in haystack
            elif rule.match_type == 'equals':
                hit = needle == haystack.strip()
            elif rule.match_type == 'endswith':
                hit = haystack.strip().endswith(needle)
            else:
                try:
                    hit = bool(re.search(needle, haystack, re.IGNORECASE))
                except re.error:
                    # A broken expression must not cost a ticket.
                    hit = False
            if hit:
                return rule
        return self.browse()

    @api.model
    def _luumos_cc_classify(self, values):
        """The rule that classifies one inbound mail, or an empty set."""
        return self.search([])._luumos_cc_match(values)
