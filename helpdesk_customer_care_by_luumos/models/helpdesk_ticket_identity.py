# -*- coding: utf-8 -*-
"""Make sure the person writing is the customer before anything is disclosed.

A ticket matched to an order through a quoted reference, written from an
address that is not the customer's, is flagged Unverified. The writer is
asked to supply two details of the order, and their reply is compared with
what the order holds.

Extraction may be loose, the verdict may not: values are pulled out of the
reply generously, but only an exact comparison with the order counts. Nothing
the writer says can verify them except details they got right.
"""
import logging
import re
from datetime import date, timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import email_normalize, formataddr, html2plaintext

_logger = logging.getLogger(__name__)

AUTO_CHECK_PARAM = 'helpdesk_customer_care_by_luumos.auto_identity_check'
# Two handles: someone who found a parcel has the address but not the order.
REQUIRED_MATCHES = 2
# Two unanswered rounds is where mailing stops helping: call them instead.
MAX_ROUNDS = 2
# An autoresponder that does not thread opens new tickets that each quote the
# order again. At most this many automatic checks go to one address per window.
AUTO_CHECK_WINDOW_HOURS = 24
AUTO_CHECK_MAX_PER_WINDOW = 2

EMAIL_RE = re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+')
PHONE_RE = re.compile(r'(?<![\d.,])(\+?\d[\d\s()./-]{6,}\d)(?!\d)')
DECIMAL_AMOUNT_RE = re.compile(r"(?<![\d.,])(\d{1,3}(?:['\s]?\d{3})*|\d+)[.,](\d{2})(?!\d)")
CURRENCY_AMOUNT_RE = re.compile(
    r"(?:(?:chf|fr\.?|eur|usd|gbp|sek|nok|dkk|kr\.?|€|\$|£)\s*(\d{1,6})(?![\d.,])"
    r"|(?<![\d.,])(\d{1,6})\s*(?:chf|fr\.?|eur|usd|gbp|sek|nok|dkk|kr|€|\$|£))",
    re.IGNORECASE,
)
DATE_DMY_RE = re.compile(r'\b(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})\b')
DATE_ISO_RE = re.compile(r'\b(\d{4})-(\d{1,2})-(\d{1,2})\b')

ACCENTS = {
    'ä': 'ae', 'ö': 'oe', 'ü': 'ue', 'ß': 'ss', 'à': 'a', 'á': 'a', 'â': 'a',
    'å': 'a', 'æ': 'ae', 'è': 'e', 'é': 'e', 'ê': 'e', 'ë': 'e', 'ì': 'i',
    'í': 'i', 'î': 'i', 'ï': 'i', 'ò': 'o', 'ó': 'o', 'ô': 'o', 'ø': 'o',
    'ù': 'u', 'ú': 'u', 'û': 'u', 'ç': 'c', 'ñ': 'n',
}


def norm_text(value):
    """Lowercase, without accents, as space separated words.

    'Zürich', 'Zuerich' and 'ZURICH' compare equal, and so do the usual
    street suffix spellings.
    """
    text = (value or '').lower()
    for char, repl in ACCENTS.items():
        text = text.replace(char, repl)
    text = re.sub(r'[^a-z0-9]+', ' ', text)
    text = re.sub(r'\b(str|strasse|st)\b', 'strasse', text)
    return ' '.join(text.split())


def norm_phone(value):
    """The last nine digits: +41 79 123 45 67, 0041791234567 and
    079 123 45 67 are the same number."""
    digits = re.sub(r'\D', '', value or '')
    return digits[-9:] if len(digits) >= 9 else digits


class HelpdeskTicket(models.Model):
    _inherit = 'helpdesk.ticket'

    luumos_cc_identity = fields.Selection(
        [
            ('matched', 'Matched'),
            ('unverified', 'Unverified'),
            ('pending', 'Check sent'),
            ('verified', 'Verified'),
        ],
        string='Identity',
        default='matched',
        required=True,
        copy=False,
        tracking=True,
        help="Matched: the writer's address is the customer's. Unverified: "
             "the ticket was matched to the customer through an order quoted "
             "in the mail, from another address; share nothing about the "
             "order yet. Check sent: the writer was asked to confirm two "
             "details of the order. Verified: they did, or an agent "
             "confirmed it.",
    )
    luumos_cc_identity_attempts = fields.Integer(
        string='Identity Checks Sent', copy=False, readonly=True)
    luumos_cc_identity_asked_date = fields.Datetime(
        string='Identity Check Sent On', copy=False, readonly=True)
    luumos_cc_auto_check_pending = fields.Boolean(string='Identity Check Due', copy=False)
    luumos_cc_verify_failed_sent = fields.Boolean(string='Mismatch Mail Sent', copy=False)

    # ------------------------------------------------------------------
    # Who a reply goes to while the writer is unverified
    # ------------------------------------------------------------------

    def _luumos_cc_writer_is_stranger(self):
        """The contact is the owner of a quoted order and somebody else wrote.

        Until the writer is verified, the contact must not receive what was
        meant for the writer, and the writer must not receive anything that
        names the contact.
        """
        self.ensure_one()
        writer = email_normalize(self.luumos_cc_reply_email or '')
        return bool(
            writer
            and self.luumos_cc_identity in ('unverified', 'pending')
            and writer != email_normalize(self.partner_id.email or ''))

    def _message_get_suggested_recipients(self):
        """Suggest the writer, not the order's owner, on an unverified ticket.

        Helpdesk suggests the contact, so an agent answering the writer would
        mail the owner of the order instead.
        """
        recipients = super()._message_get_suggested_recipients()
        if not self._luumos_cc_writer_is_stranger():
            return recipients
        recipients = [r for r in recipients if r.get('partner_id') != self.partner_id.id]
        self._message_add_suggested_recipient(
            recipients, email=self.luumos_cc_reply_email, reason=_('Writer (identity not confirmed)'))
        return recipients

    def _track_template(self, changes):
        """No stage mail on an unverified ticket: it would greet the order's
        owner about a request somebody else sent."""
        res = super()._track_template(changes)
        if 'stage_id' in res and self and self[0]._luumos_cc_writer_is_stranger():
            del res['stage_id']
        return res

    # ------------------------------------------------------------------
    # Mail helpers, read by the templates
    # ------------------------------------------------------------------

    def _luumos_cc_sender_email(self):
        """Customer-facing mail comes from the team, not from whoever pressed
        the button or from the system user on the automatic path."""
        self.ensure_one()
        if self.team_id.alias_email:
            return formataddr((self.company_id.name or self.team_id.name,
                               self.team_id.alias_email))
        return self.company_id.email_formatted or self.env.company.email_formatted or ''

    def _luumos_cc_customer_mail(self, template_xmlid, auto=False):
        """Send one of the identity templates to the address that wrote in.

        Not to the customer's address: the person who wrote is the one being
        asked, and mailing the order's customer instead would ask nothing of
        them and tell the customer about somebody else's mail.
        """
        self.ensure_one()
        recipient = self.luumos_cc_reply_email or self.partner_email
        if not recipient:
            raise UserError(_(
                "This ticket has no address to write to. Ask the customer on "
                "the channel the ticket came from."))
        template = self.env.ref(template_xmlid, raise_if_not_found=False)
        if not template:
            raise UserError(_("The identity check mail template is missing."))
        email_values = {'email_to': recipient, 'author_id': False}
        # mail.template does not compute a Reply-To; without it the answer
        # would go to the sender's mailbox rather than back onto the ticket.
        reply_to = self._notify_get_reply_to().get(self.id)
        if reply_to:
            email_values['reply_to'] = reply_to
        if auto:
            # RFC 3834: compliant autoresponders do not answer this.
            email_values['headers'] = repr({'Auto-Submitted': 'auto-generated'})
        template.send_mail(self.id, email_values=email_values)
        return recipient

    # ------------------------------------------------------------------
    # Asking
    # ------------------------------------------------------------------

    def action_luumos_cc_send_identity_check(self, auto=False):
        """Ask the writer for two details of the order, in their language.

        Sent from a template on purpose: the wording asks them to supply the
        details and names none of them.
        """
        self.ensure_one()
        recipient = self._luumos_cc_customer_mail(
            'helpdesk_customer_care_by_luumos.mail_template_identity_check', auto=auto)
        self.write({
            'luumos_cc_identity': 'pending',
            'luumos_cc_identity_attempts': self.luumos_cc_identity_attempts + 1,
            'luumos_cc_identity_asked_date': fields.Datetime.now(),
        })
        self._luumos_cc_note(
            _("Identity check sent to %(email)s %(how)s. Waiting for two of: "
              "delivery address, order email, order phone number, order date "
              "or total.",
              email=recipient,
              how=_("automatically") if auto else _("by %s", self.env.user.name)))
        return True

    def action_luumos_cc_verify_identity(self):
        """An agent checked the writer against the order."""
        for ticket in self:
            ticket.luumos_cc_identity = 'verified'
            ticket._luumos_cc_note(_(
                "Identity confirmed by %s against the order.", self.env.user.name))
        return True

    def _luumos_cc_auto_check_enabled(self):
        value = self.env['ir.config_parameter'].sudo().get_param(AUTO_CHECK_PARAM, 'False')
        return value.strip().lower() not in ('false', '0', 'no', 'off', '')

    def _luumos_cc_checks_recently_sent(self, recipient):
        cutoff = fields.Datetime.now() - timedelta(hours=AUTO_CHECK_WINDOW_HOURS)
        return self.sudo().search_count([
            ('id', '!=', self.id),
            ('luumos_cc_reply_email', '=', recipient),
            ('luumos_cc_identity_asked_date', '>=', cutoff),
        ])

    def _luumos_cc_maybe_auto_send_identity_check(self):
        """Send the check on arrival when it is switched on in Settings.

        Every guard here is a reason not to send: automatic mail to an
        address we know nothing about fails closed.
        """
        self.ensure_one()
        if (self.luumos_cc_kind != 'support'
                or self.luumos_cc_identity != 'unverified'
                or not self.luumos_cc_order_ids
                or not (self.luumos_cc_reply_email or self.partner_email)
                or self.luumos_cc_identity_attempts >= MAX_ROUNDS
                or not self._luumos_cc_auto_check_enabled()):
            return False
        recipient = self.luumos_cc_reply_email or self.partner_email
        if self._luumos_cc_checks_recently_sent(recipient) >= AUTO_CHECK_MAX_PER_WINDOW:
            self._luumos_cc_note(_(
                "Identity check not sent automatically: %(email)s already had "
                "%(count)s in the last %(hours)s hours on other tickets, which "
                "looks like a mail loop. Send it by hand if it is a person.",
                email=recipient, count=AUTO_CHECK_MAX_PER_WINDOW,
                hours=AUTO_CHECK_WINDOW_HOURS))
            return False
        try:
            self.action_luumos_cc_send_identity_check(auto=True)
        except UserError as err:
            _logger.info('Customer Care: no automatic identity check for ticket %s: %s',
                         self.id, err)
            return False
        return True

    # ------------------------------------------------------------------
    # Extraction: loose on purpose
    # ------------------------------------------------------------------

    @api.model
    def _luumos_cc_extract_candidates(self, body):
        plain = html2plaintext(body or '') if '<' in (body or '') else (body or '')
        normalized = norm_text(plain)
        emails = {email_normalize(m) for m in EMAIL_RE.findall(plain)} - {False, None, ''}
        phones_raw = [m.strip() for m in PHONE_RE.findall(plain)]
        amounts = set()
        for whole, cents in DECIMAL_AMOUNT_RE.findall(plain):
            try:
                amounts.add(float(re.sub(r"[\s']", '', whole) + '.' + cents))
            except ValueError:
                continue
        for group in CURRENCY_AMOUNT_RE.findall(plain):
            amounts.update(float(value) for value in group if value)
        dates = {self._luumos_cc_safe_date(y, m, d) for d, m, y in DATE_DMY_RE.findall(plain)}
        dates |= {self._luumos_cc_safe_date(y, m, d) for y, m, d in DATE_ISO_RE.findall(plain)}
        dates.discard(None)
        return {
            'words': set(normalized.split()),
            'emails': emails,
            'phones': {norm_phone(p) for p in phones_raw} - {''},
            'phones_raw': phones_raw,
            'amounts': amounts,
            'dates': dates,
        }

    @api.model
    def _luumos_cc_safe_date(self, year, month, day):
        try:
            year = int(year)
            if year < 100:
                year += 2000
            return date(year, int(month), int(day))
        except ValueError:
            return None

    # ------------------------------------------------------------------
    # Comparison: exact, and the only thing that decides
    # ------------------------------------------------------------------

    def _luumos_cc_match_candidates(self, cand, order):
        """Which details the writer got right on `order`."""
        matched = set()
        customer = order.partner_id
        shipping = order.partner_shipping_id or customer
        invoice = order.partner_invoice_id or customer
        known_emails = {email_normalize(p.email) for p in (customer, shipping, invoice)
                        if p.email} - {False, None}
        if cand['emails'] & known_emails:
            matched.add('email')
        known_phones = {norm_phone(p[f]) for p in (customer, shipping)
                        for f in ('phone', 'mobile') if f in p._fields and p[f]} - {''}
        if cand['phones'] & known_phones:
            matched.add('phone')
        if self._luumos_cc_address_matches(cand, shipping):
            matched.add('address')
        # The date and the total come from the same confirmation mail, so
        # together they count as one detail.
        if (order.amount_total and any(
                abs(amount - order.amount_total) < 0.05 for amount in cand['amounts'])) or (
                order.date_order and any(
                abs((day - order.date_order.date()).days) <= 1 for day in cand['dates'])):
            matched.add('order date or total')
        return matched

    @api.model
    def _luumos_cc_address_matches(self, cand, partner):
        """Postcode, house number and street, all three.

        Town and postcode imply each other, so they prove little. The house
        number follows from nothing else and has to be exact. Street names
        compare on their first six letters so abbreviations still match.
        """
        zip_parts = norm_text(partner.zip).split()
        if not zip_parts or not set(zip_parts) <= cand['words']:
            return False
        street = norm_text('%s %s' % (partner.street or '', partner.street2 or ''))
        numbers = {t for t in street.split() if t.isdigit()}
        words = {t for t in street.split() if len(t) >= 4 and not t.isdigit()}
        if not numbers or not words or not numbers & cand['words']:
            return False
        return any(
            word.startswith(known[:6]) or known.startswith(word[:6])
            for known in words for word in cand['words'] if len(word) >= 4)

    # ------------------------------------------------------------------
    # Verdict
    # ------------------------------------------------------------------

    def _luumos_cc_try_verify(self, message):
        self.ensure_one()
        orders = self.sale_order_id or self.luumos_cc_order_ids
        if not orders:
            return False
        cand = self._luumos_cc_extract_candidates(message.body)
        best, best_order = set(), self.env['sale.order']
        for order in orders:
            matched = self._luumos_cc_match_candidates(cand, order)
            if len(matched) > len(best):
                best, best_order = matched, order
            if len(best) >= REQUIRED_MATCHES:
                break
        if len(best) >= REQUIRED_MATCHES:
            self.luumos_cc_identity = 'verified'
            self._luumos_cc_save_unknown_phone(cand, best_order)
            self._luumos_cc_note(_(
                "Identity verified automatically against %(order)s. The reply "
                "matched: %(details)s.",
                order=best_order.display_name, details=', '.join(sorted(best))))
            return True
        asked = self.luumos_cc_identity_asked_date
        if self.luumos_cc_identity == 'pending' and (
                not asked or (message.date or fields.Datetime.now()) >= asked):
            self._luumos_cc_request_manual_verification(best)
        return False

    def _luumos_cc_request_manual_verification(self, matched):
        """A near miss goes to a person, never to a guess."""
        self.ensure_one()
        note = _(
            "A reply on an unverified ticket could not be matched to the order "
            "automatically (it matched: %(details)s). Compare it with the order "
            "yourself and press Confirm Identity, or ask again. Let them supply "
            "the details: never name any of them first.",
            details=', '.join(sorted(matched)) or _('nothing'))
        if self.luumos_cc_identity_attempts >= MAX_ROUNDS:
            note += ' ' + _(
                "They have been asked %s times: call them or close the ticket "
                "instead of mailing again.", self.luumos_cc_identity_attempts)
        self._luumos_cc_note(note)
        self._luumos_cc_send_verification_failed()
        user = self._luumos_cc_activity_user()
        if user:
            self.activity_schedule(
                'mail.mail_activity_data_todo', user_id=user.id,
                summary=_('Verify identity'), note=note)

    def _luumos_cc_send_verification_failed(self):
        """Tell the writer it did not match, once per ticket, naming nothing:
        which detail failed is exactly what someone probing would want."""
        self.ensure_one()
        if self.luumos_cc_verify_failed_sent:
            return False
        try:
            recipient = self._luumos_cc_customer_mail(
                'helpdesk_customer_care_by_luumos.mail_template_identity_failed', auto=True)
        except UserError as err:
            _logger.info('Customer Care: no verification-failed mail for ticket %s: %s',
                         self.id, err)
            return False
        self.luumos_cc_verify_failed_sent = True
        self._luumos_cc_note(_(
            "Told %s the details did not match. Sent once: a reply to it "
            "will not send another.", recipient))
        return True

    def _luumos_cc_activity_user(self):
        """Somebody real to own the follow-up. An activity left to the system
        user on an inbound mail is one nobody sees."""
        self.ensure_one()
        if self.user_id:
            return self.user_id
        if not self.team_id:
            return self.env['res.users']
        user = self.team_id._determine_user_to_assign().get(self.team_id.id) \
            or self.team_id.member_ids[:1]
        if user:
            self.user_id = user
        return user

    def _luumos_cc_save_unknown_phone(self, cand, order):
        """Keep a number the customer volunteered, only when the contact has
        none. Never overwrite one: an existing number is a detail the next
        check relies on."""
        partner = self.partner_id
        if not partner or partner.phone or ('mobile' in partner._fields and partner.mobile):
            return
        known = {norm_phone(p[f]) for p in (order.partner_id, order.partner_shipping_id)
                 for f in ('phone', 'mobile') if p and f in p._fields and p[f]}
        fresh = [n for n in cand['phones_raw'] if norm_phone(n) and norm_phone(n) not in known]
        if len({norm_phone(n) for n in fresh}) != 1:
            return
        partner.phone = fresh[0]
        self._luumos_cc_note(_(
            "Saved %(phone)s as the phone number of %(name)s: the contact had "
            "none and the identity check passed on other details.",
            phone=fresh[0], name=partner.display_name))
