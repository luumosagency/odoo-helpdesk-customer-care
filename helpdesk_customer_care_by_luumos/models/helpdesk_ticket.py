# -*- coding: utf-8 -*-
import logging
import re

from odoo import _, api, fields, models
from odoo.tools import email_normalize, html2plaintext

from .helpdesk_stage import CLOSED_ROLES
from .luumos_cc_noise_rule import NON_SUPPORT_KINDS

_logger = logging.getLogger(__name__)

# "#1042" as customers copy it from an order confirmation.
HASH_NUMBER_RE = re.compile(r'#\s?(\d{3,10})\b')

# The same number without '#', only when the customer named it as an order.
# A bare run of digits is far too common (postcodes, prices, dates) to trust.
ORDER_WORD_RE = re.compile(
    r'\b(?:order|bestell\w*|auftrag\w*|commande|ordine|pedido|nummer|numero|'
    r'número|no|nr|n°)[\s.:#°-]{0,4}(\d{3,10})\b',
    re.IGNORECASE,
)

# A reference-shaped token: an order name (S00042, SO/2026/0042), a transfer
# (WH/OUT/00012) or a tracking number. Every token is confirmed by an exact
# search before it is believed, so a loose one costs a query, never a link.
REFERENCE_TOKEN_RE = re.compile(
    r'(?<![A-Z0-9/])([A-Z0-9][A-Z0-9/_.-]{2,40}[A-Z0-9])(?![A-Z0-9/])')
MAX_REFERENCE_TOKENS = 40
MAX_CUSTOMER_ORDERS = 20

# Words a writer of each language cannot avoid. Deliberately skewed towards
# words the five languages do not share, so the margin check can separate them.
LANG_MARKERS = {
    'de': {
        'der', 'die', 'das', 'und', 'ich', 'nicht', 'ist', 'mit', 'für',
        'bestellung', 'sehr', 'geehrte', 'hallo', 'danke', 'bitte', 'grüsse',
        'grüße', 'wurde', 'habe', 'haben', 'meine', 'meinen', 'noch', 'schon',
        'auch', 'aber', 'wir', 'einen', 'eine', 'zurück', 'lieferung',
        'freundliche', 'paket',
    },
    'en': {
        'the', 'and', 'my', 'order', 'hello', 'thanks', 'thank', 'please',
        'would', 'have', 'been', 'this', 'that', 'your', 'with', 'for', 'not',
        'received', 'shipping', 'delivery', 'return', 'regards', 'could',
        'about', 'when', 'still', 'from', 'parcel', 'package',
    },
    'fr': {
        'bonjour', 'merci', 'commande', 'votre', 'vous', 'mon', 'pas',
        'cordialement', 'avec', 'pour', 'est', 'une', 'des', 'dans', 'que',
        'livraison', 'retour', 'reçu', 'bien', 'nous', 'sur', 'mais', 'colis',
    },
    'it': {
        'buongiorno', 'grazie', 'ordine', 'mio', 'sono', 'cordiali', 'saluti',
        'della', 'questo', 'ciao', 'perché', 'molto', 'consegna', 'reso',
        'ricevuto', 'anche', 'più', 'vorrei', 'volevo', 'pacco',
    },
    'es': {
        'hola', 'gracias', 'pedido', 'saludos', 'estoy', 'muy', 'este', 'pero',
        'tengo', 'quisiera', 'entrega', 'devolución', 'recibido', 'para',
        'una', 'las', 'los', 'como', 'todavía', 'paquete',
    },
}

KINDS = [('support', 'Support')] + NON_SUPPORT_KINDS


def base_inbound_signal(msg_dict):
    return {
        'email_from': msg_dict.get('email_from') or '',
        'subject': msg_dict.get('subject') or '',
        'body': msg_dict.get('body') or '',
        'numbers': [],
        'lang_hint': False,
        'contact': None,
    }


class HelpdeskTicket(models.Model):
    _inherit = 'helpdesk.ticket'

    luumos_cc_kind = fields.Selection(
        KINDS,
        string='Kind',
        default='support',
        required=True,
        index=True,
        copy=False,
        tracking=True,
        help="Support is a customer asking something. Every other kind is "
             "mail that is not support, moved out of the agents' queue by a "
             "noise rule or the Spam button.",
    )
    luumos_cc_noise_rule_id = fields.Many2one(
        'luumos.cc.noise.rule',
        string='Classified By',
        readonly=True,
        copy=False,
        help="The rule that classified this ticket, so a wrong "
             "classification can be fixed at its source.",
    )
    luumos_cc_lang_id = fields.Many2one(
        'res.lang',
        string='Customer Language',
        copy=False,
        help="The language the customer wrote in, or their contact's "
             "language when the message was too short to tell.",
    )
    luumos_cc_reply_email = fields.Char(
        string='Written From',
        copy=False,
        help="The address this ticket arrived from. It can differ from the "
             "customer's address when the ticket was matched to an order "
             "quoted in the mail.",
    )
    # Redeclared from helpdesk_sale to track changes: the matcher writes it.
    sale_order_id = fields.Many2one('sale.order', tracking=True)
    luumos_cc_order_ids = fields.Many2many(
        'sale.order',
        'helpdesk_ticket_luumos_cc_order_rel',
        'ticket_id',
        'order_id',
        string='Customer Orders',
        copy=False,
        help="The customer's latest orders and every order quoted in the "
             "mail.",
    )
    luumos_cc_delivery_ids = fields.Many2many(
        'stock.picking',
        compute='_compute_luumos_cc_pickings',
        string='Order Deliveries',
    )
    luumos_cc_return_ids = fields.Many2many(
        'stock.picking',
        compute='_compute_luumos_cc_pickings',
        string='Order Returns',
    )
    luumos_cc_last_reply_date = fields.Datetime(
        string='Last Customer Message',
        copy=False,
        readonly=True,
    )

    @api.depends('sale_order_id')
    def _compute_luumos_cc_pickings(self):
        for ticket in self:
            pickings = ticket.sale_order_id.picking_ids
            ticket.luumos_cc_delivery_ids = pickings.filtered(
                lambda p: p.picking_type_code == 'outgoing')
            ticket.luumos_cc_return_ids = pickings.filtered(
                lambda p: p.picking_type_code == 'incoming')

    # ------------------------------------------------------------------
    # Stages
    # ------------------------------------------------------------------

    def _luumos_cc_is_closed(self):
        self.ensure_one()
        return self.stage_id.luumos_cc_role in CLOSED_ROLES

    def _luumos_cc_team_stage(self, roles):
        self.ensure_one()
        if not self.team_id:
            return self.env['helpdesk.stage']
        return self.team_id._luumos_cc_stage(roles)

    # ------------------------------------------------------------------
    # Classification
    # ------------------------------------------------------------------

    def _luumos_cc_apply_classification(self, values):
        """Classify one inbound mail and move it out of support if a rule
        matches. Returns the rule, or an empty set."""
        self.ensure_one()
        rule = self.env['luumos.cc.noise.rule'].sudo()._luumos_cc_classify(values)
        if not rule:
            return rule
        self._luumos_cc_route_out({
            'luumos_cc_kind': rule.classification,
            'luumos_cc_noise_rule_id': rule.id,
        }, team=rule.team_id)
        rule.hit_count += 1
        return rule

    def _luumos_cc_route_out(self, vals, team=None):
        """Write `vals` and move the ticket to `team`, or to the non-support
        inbox, into that team's closed stage when it has one."""
        vals = dict(vals)
        team = team or self.env['helpdesk.team']._luumos_cc_sink_team()
        for ticket in self:
            ticket_vals = dict(vals)
            if team:
                ticket_vals['team_id'] = team.id
                stage = team._luumos_cc_stage(('cancelled', 'solved')) \
                    if team.luumos_cc_is_sink else team._luumos_cc_stage('new')
                stage = stage or team.stage_ids.sorted('sequence')[:1]
                if stage:
                    ticket_vals['stage_id'] = stage.id
            ticket.write(ticket_vals)

    # ------------------------------------------------------------------
    # References: whose order is this about
    # ------------------------------------------------------------------

    @api.model
    def _luumos_cc_reference_numbers(self, text):
        """Order numbers the customer quoted: '#1042', 'order 1042'."""
        return set(HASH_NUMBER_RE.findall(text)) | set(ORDER_WORD_RE.findall(text))

    @api.model
    def _luumos_cc_reference_tokens(self, text):
        tokens = []
        for token in REFERENCE_TOKEN_RE.findall(text.upper()):
            if any(char.isdigit() for char in token) and token not in tokens:
                tokens.append(token)
        return tokens[:MAX_REFERENCE_TOKENS]

    def _luumos_cc_orders_by_number(self, numbers):
        """Orders identified by a bare order number the customer quoted.

        The core reads the customer reference of the order. Sales-channel
        modules extend this with their own order numbers.
        """
        if not numbers:
            return self.env['sale.order']
        variants = [v for n in numbers for v in (n, '#%s' % n)]
        return self.env['sale.order'].search(
            [('client_order_ref', 'in', variants)], limit=MAX_CUSTOMER_ORDERS)

    def _luumos_cc_orders_by_reference(self, subject='', body='', numbers=()):
        """Every order the customer's own words point at, whoever owns it.

        Order names, customer references, transfer names and tracking numbers
        are all confirmed by an exact search.
        """
        self.ensure_one()
        text = '%s %s' % (subject or '', body or '')
        if '<' in text:
            text = html2plaintext(text)
        Order = self.env['sale.order']
        Picking = self.env['stock.picking']

        numbers = set(numbers or ()) | self._luumos_cc_reference_numbers(text)
        orders = self._luumos_cc_orders_by_number(numbers)

        tokens = self._luumos_cc_reference_tokens(text)
        if tokens:
            orders |= Order.search(
                ['|', ('name', 'in', tokens), ('client_order_ref', 'in', tokens)],
                limit=MAX_CUSTOMER_ORDERS)
            picking_domain = [('name', 'in', tokens)]
            if 'carrier_tracking_ref' in Picking._fields:
                picking_domain = ['|', ('carrier_tracking_ref', 'in', tokens)] + picking_domain
            orders |= Picking.search(picking_domain, limit=MAX_CUSTOMER_ORDERS).sale_id
        if orders:
            _logger.info('Customer Care: ticket %s quotes order(s) %s', self.id, orders.ids)
        return orders

    def _luumos_cc_match_partner(self, email_from=None, ref_orders=None):
        """Point the ticket at the customer it is about.

        A quoted order outranks the From address: the address only shows who
        typed the mail, the order shows whose order it is. Otherwise an
        existing contact with the sender's address is preferred over the
        duplicate the mail gateway may have just created: one with orders
        first, then the oldest.
        """
        self.ensure_one()
        if ref_orders:
            owners = ref_orders.mapped('partner_id')
            if len(owners) == 1:
                if owners != self.partner_id:
                    self.partner_id = owners
                return owners
            # Several owners: whose ticket this is cannot be told from the
            # references, so the sender's own address decides.

        normalized = email_normalize(
            email_from or self.partner_email or self.partner_id.email or '')
        if not normalized:
            return self.partner_id
        candidates = self.env['res.partner'].search(
            [('email_normalized', '=', normalized)])
        if not candidates or candidates == self.partner_id:
            return self.partner_id
        Order = self.env['sale.order'].sudo()

        def rank(partner):
            has_orders = Order.search_count(
                [('partner_id', 'child_of', partner.commercial_partner_id.id)], limit=1)
            return (-has_orders, -partner.customer_rank, partner.id)

        best = sorted(candidates, key=rank)[0]
        if best != self.partner_id:
            self.partner_id = best
        return best

    def _luumos_cc_match_orders(self, ref_orders=None):
        """Fill the customer's orders and preselect the order when there is
        nothing to choose between."""
        self.ensure_one()
        Order = self.env['sale.order']
        orders = Order.browse()
        if self.partner_id:
            orders = Order.search(
                [('partner_id', 'child_of', self.partner_id.commercial_partner_id.id)],
                order='date_order desc', limit=MAX_CUSTOMER_ORDERS)
        ref_orders = ref_orders or Order.browse()
        orders |= ref_orders
        if orders:
            self.luumos_cc_order_ids = [fields.Command.set(orders.ids)]
            chosen = Order.browse()
            if len(ref_orders) == 1:
                chosen = ref_orders
            elif len(orders) == 1:
                chosen = orders
            if chosen and not self.sale_order_id:
                self.sale_order_id = chosen
        return orders

    # ------------------------------------------------------------------
    # Language
    # ------------------------------------------------------------------

    @api.model
    def _luumos_cc_detect_language(self, *texts):
        """The language family ('de', 'en', ...) a message is written in, or
        False when the message is too short or too mixed to tell."""
        blob = ' '.join(html2plaintext(t) if '<' in t else t for t in texts if t)
        words = set(re.findall(r'\w+', blob[:2000].lower(), re.UNICODE))
        if len(words) < 4:
            return False
        ranked = sorted(
            ((len(words & markers), code) for code, markers in LANG_MARKERS.items()),
            reverse=True)
        best_score, best = ranked[0]
        runner_up = ranked[1][0]
        if best_score < 3 or best_score - runner_up < 2:
            return False
        return best

    @api.model
    def _luumos_cc_resolve_lang(self, family):
        """The active language of a family, the company's variant first."""
        if not family:
            return self.env['res.lang']
        langs = self.env['res.lang'].search([('code', '=like', family + '%')])
        company_lang = self.env.company.partner_id.lang or ''
        for lang in langs:
            if lang.code == company_lang:
                return lang
        for lang in langs:
            if lang.code.split('_')[0] == family:
                return lang
        return self.env['res.lang']

    def _luumos_cc_set_language(self, subject='', body='', hint=False):
        self.ensure_one()
        if self.luumos_cc_lang_id:
            return
        lang = self._luumos_cc_resolve_lang(self._luumos_cc_detect_language(subject, body))
        if not lang and hint:
            lang = self._luumos_cc_resolve_lang(hint)
        if not lang and self.partner_id.lang:
            lang = self.env['res.lang']._lang_get(self.partner_id.lang)
        if lang:
            self.luumos_cc_lang_id = lang

    # ------------------------------------------------------------------
    # Addresses and identity
    # ------------------------------------------------------------------

    def _luumos_cc_set_reply_email(self, email_from):
        self.ensure_one()
        inbound = email_normalize(email_from or '')
        if inbound and inbound != self.luumos_cc_reply_email:
            self.luumos_cc_reply_email = inbound

    def _luumos_cc_flag_identity(self, adopted):
        """Flag a ticket whose customer was found through a quoted reference
        while the writer's address is not the customer's. Order numbers are
        short and sequential: knowing one proves nothing."""
        self.ensure_one()
        if adopted and self.partner_id.email_normalized != self.luumos_cc_reply_email:
            self.luumos_cc_identity = 'unverified'
            _logger.info(
                'Customer Care: ticket %s unverified, written by %s about the '
                'orders of contact %s', self.id, self.luumos_cc_reply_email,
                self.partner_id.id)

    # ------------------------------------------------------------------
    # Followers: staff only
    # ------------------------------------------------------------------

    def _message_subscribe(self, partner_ids=None, subtype_ids=None, customer_ids=None):
        """Never let a customer follow a ticket.

        Followers receive every message posted on the thread. Once a ticket
        can be matched to an order's customer from a quoted reference, a
        customer follower would receive the mail of whoever quoted it. Replies
        still reach the customer: an agent's reply names its recipients, and
        the portal works from the ticket's customer and access token.
        This overrides the private method because `_message_auto_subscribe`
        calls it directly.
        """
        if partner_ids:
            partners = self.env['res.partner'].sudo().browse(partner_ids).exists()
            partner_ids = partners.filtered(
                lambda p: any(not user.share for user in p.user_ids)).ids
        return super()._message_subscribe(
            partner_ids, subtype_ids, customer_ids=customer_ids)

    # ------------------------------------------------------------------
    # Inbound mail
    # ------------------------------------------------------------------

    @api.model
    def _luumos_cc_inbound_signal(self, msg_dict):
        """What a new mail says, for every step of intake.

        Keys: email_from, subject, body, numbers (order numbers given outside
        the body), lang_hint (a language family the channel declared) and
        contact (name, email and phone of the writer when the mail was relayed
        for them, for example by a web form). Sales-channel modules override
        this to unwrap their relays.
        """
        return base_inbound_signal(msg_dict)

    def _luumos_cc_create_contact(self, contact):
        """A contact for a relayed writer nobody on file has the address of."""
        self.ensure_one()
        vals = {'name': contact.get('name') or contact['email'], 'email': contact['email']}
        if contact.get('phone'):
            vals['phone'] = contact['phone']
        if self.luumos_cc_lang_id:
            vals['lang'] = self.luumos_cc_lang_id.code
        self.partner_id = self.env['res.partner'].create(vals)
        return self.partner_id

    @api.model
    def message_new(self, msg_dict, custom_values=None):
        ticket = super().message_new(msg_dict, custom_values=custom_values)
        try:
            signal = ticket._luumos_cc_inbound_signal(msg_dict)
        except Exception:
            _logger.exception('Customer Care: reading the mail of ticket %s failed', ticket.id)
            signal = base_inbound_signal(msg_dict)
        ticket._luumos_cc_intake(signal)
        if signal.get('contact') and ticket.partner_id.email_normalized == \
                email_normalize(signal['email_from']):
            # The relay's mail is posted after this returns, from the same
            # dict: show the writer as its author rather than the relay.
            msg_dict['author_id'] = ticket.partner_id.id
        return ticket

    def _luumos_cc_intake(self, signal):
        """Everything done to a ticket created from a mail.

        The order matters, each step reads what the previous one settled:
        classification, quoted references, the customer, the reply address,
        the language, the customer's orders, then the identity flag.
        No step may cost the ticket, so each one logs and carries on.
        """
        self.ensure_one()
        try:
            self._luumos_cc_apply_classification(signal)
        except Exception:
            _logger.exception('Customer Care: classifying ticket %s failed', self.id)
        try:
            self._luumos_cc_set_reply_email(signal['email_from'])
        except Exception:
            _logger.exception('Customer Care: reading the sender of ticket %s failed', self.id)
        if self.luumos_cc_kind != 'support':
            return

        ref_orders = self.env['sale.order']
        adopted = False
        try:
            ref_orders = self._luumos_cc_orders_by_reference(
                signal['subject'], signal['body'], signal.get('numbers'))
        except Exception:
            _logger.exception('Customer Care: reference lookup failed for ticket %s', self.id)
        try:
            before = self.partner_id
            self._luumos_cc_match_partner(signal['email_from'], ref_orders=ref_orders)
            adopted = bool(ref_orders) and self.partner_id != before \
                and self.partner_id in ref_orders.mapped('partner_id')
        except Exception:
            _logger.exception('Customer Care: matching the customer of ticket %s failed', self.id)

        contact = signal.get('contact')
        try:
            self._luumos_cc_set_language(
                '' if contact else signal['subject'], signal['body'],
                hint=signal.get('lang_hint'))
        except Exception:
            _logger.exception('Customer Care: language detection failed for ticket %s', self.id)
        if contact and not adopted \
                and self.partner_id.email_normalized != email_normalize(contact['email']):
            try:
                self._luumos_cc_create_contact(contact)
            except Exception:
                _logger.exception('Customer Care: creating the contact of ticket %s failed', self.id)
        try:
            self._luumos_cc_match_orders(ref_orders)
        except Exception:
            _logger.exception('Customer Care: order matching failed for ticket %s', self.id)
        try:
            self._luumos_cc_flag_identity(adopted)
        except Exception:
            _logger.exception('Customer Care: identity flag failed for ticket %s', self.id)
        # The automatic identity check is sent once the customer's own mail
        # is on the thread, so that the question follows it.
        self.luumos_cc_auto_check_pending = True

    def _luumos_cc_note(self, body):
        """An internal note that does not count as a customer message."""
        self.with_context(luumos_cc_skip_inbound=True).message_post(
            body=body, subtype_xmlid='mail.mt_note')

    def action_luumos_cc_open_order(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'sale.order',
            'res_id': self.sale_order_id.id,
            'view_mode': 'form',
            'name': _('Order'),
        }
