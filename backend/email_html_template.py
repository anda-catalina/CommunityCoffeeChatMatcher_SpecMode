"""Default HTML email template for match notifications.

Contains the HTML body template used by the email service when sending
multipart (HTML + plain-text) match notification emails via SES.
Placeholders use the same {variable} syntax as the plain-text template.
"""

DEFAULT_EMAIL_HTML_BODY: str = (
    "<!DOCTYPE html>"
    '<html lang="fr"><head><meta charset="UTF-8">'
    "<title>Coffee Chat Match</title></head>"
    '<body style="margin:0;padding:0;background:#f4f4f4;'
    'font-family:Arial,Helvetica,sans-serif;">'
    '<table width="100%" cellpadding="0" cellspacing="0"'
    ' style="background:#f4f4f4;padding:24px 0;">'
    "<tr><td align=\"center\">"
    '<table width="600" cellpadding="0" cellspacing="0"'
    ' style="background:#ffffff;border-radius:8px;'
    'overflow:hidden;box-shadow:0 2px 8px rgba(0,0,0,0.08);">'
    # Header bar
    "<tr>"
    '<td style="background:#d4842a;padding:20px 32px;'
    "text-align:center;color:#ffffff;font-size:20px;"
    'font-weight:bold;">'
    "&#9749; Anda&#39;s Coffee Chat Matcher @{event_name}"
    "</td>"
    "</tr>"
    # Body content
    "<tr>"
    '<td style="padding:32px;">'
    '<p style="font-size:16px;color:#333;">'
    "Bonjour <strong>{recipient_name}</strong>,</p>"
    '<p style="font-size:15px;color:#555;line-height:1.6;">'
    "Suite &agrave; votre inscription au "
    "<strong>Anda&#39;s Coffee Chat Matcher @{event_name}</strong>"
    ", vous avez &eacute;t&eacute; mis(e) en relation pour un "
    "coffee chat&nbsp;!</p>"
    # Partner card
    '<table width="100%" cellpadding="0" cellspacing="0"'
    ' style="background:#fdf6ee;border-radius:8px;'
    'margin:20px 0;">'
    '<tr><td style="padding:16px;">'
    '<p style="margin:0 0 8px;font-size:15px;'
    'font-weight:bold;color:#d4842a;">Votre partenaire</p>'
    '<p style="margin:4px 0;font-size:14px;color:#333;">'
    "Nom&nbsp;: <strong>{partner_name}</strong></p>"
    '<p style="margin:4px 0;font-size:14px;color:#333;">'
    'Email&nbsp;: <a href="mailto:{partner_email}"'
    ' style="color:#d4842a;">{partner_email}</a></p>'
    '<p style="margin:4px 0;font-size:14px;color:#333;">'
    "Domaines en commun&nbsp;: "
    "<strong>{shared_domains}</strong></p>"
    "</td></tr></table>"
    '<p style="font-size:15px;color:#555;line-height:1.6;">'
    "N&#39;h&eacute;sitez pas &agrave; prendre contact et "
    "profitez de votre coffee chat&nbsp;! &#9749;</p>"
    "</td></tr>"
    # Footer
    "<tr>"
    '<td style="background:#fdf6ee;padding:16px 32px;'
    "text-align:center;font-size:12px;color:#999;\">"
    "Anda&#39;s Coffee Chat Matcher &mdash; Initiative "
    "ind&eacute;pendante, non affili&eacute;e &agrave; AWS."
    "</td></tr>"
    "</table></td></tr></table>"
    "</body></html>"
)
