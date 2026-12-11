# -*- coding: utf-8 -*-
{
    'name': 'Customer Care for Helpdesk by Luumos',
    'version': '18.0.1.0.0',
    'category': 'Services/Helpdesk',
    'summary': 'Inbox triage, order matching, identity checks, reopen rules '
               'and reply translation for Odoo Helpdesk',
    'description': """
Turns Odoo Helpdesk into a customer care desk for a shop.

- Noise rules send notifications, newsletters, vendor mail, phishing and
  review notifications to a non-support team, out of the agents' queue and
  out of the reports. A Spam button blocks a sender in one click.
- Order references, delivery references and tracking numbers quoted in a
  mail link the ticket to the right order and customer. The ticket shows the
  customer's orders, deliveries and returns.
- When someone writes about an order from an address that is not the
  customer's, the ticket is flagged until they prove the order is theirs.
  Their reply is checked against the order automatically.
- Customers never become followers, so nothing on a ticket is mailed to
  anyone an agent did not address.
- A reply reopens a solved ticket unless it is only a thank-you. Tickets left
  waiting on the customer close themselves after a number of days.
- Other open tickets from the same customer are shown on the ticket, and
  every linked order shows its tickets.
- Translate to customer turns an agent's reply into the customer's language
  before it is sent.
""",
    'author': 'Luumos',
    'maintainer': 'Luumos',
    'website': 'https://luumos.ch',
    'license': 'LGPL-3',
    'depends': ['helpdesk_sale', 'sale_stock'],
    'data': [
        'security/ir.model.access.csv',
        'data/helpdesk_data.xml',
        'data/luumos_cc_noise_rule_data.xml',
        'data/luumos_cc_thanks_rule_data.xml',
        'data/mail_template_data.xml',
        'data/ir_cron_data.xml',
        'views/luumos_cc_noise_rule_views.xml',
        'views/luumos_cc_thanks_rule_views.xml',
        'views/helpdesk_stage_views.xml',
        'views/helpdesk_team_views.xml',
        'views/helpdesk_ticket_views.xml',
        'views/sale_order_views.xml',
        'views/res_config_settings_views.xml',
        'views/mail_compose_message_views.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'helpdesk_customer_care_by_luumos/static/src/js/*.js',
            'helpdesk_customer_care_by_luumos/static/src/xml/*.xml',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}
