from html import escape
from urllib.parse import urljoin

from django.conf import settings
from django.db import migrations


EVENT = "REGISTRATION_RECEIVED"
EMAIL_SUBJECT = "[CodeAxis] Registration received"
TEXT_BODY = (
    "Hello {{student_name}},\n\n"
    "We have received your CodeAxis registration. Your account is pending "
    "administrator activation. You will receive an email once it is reviewed.\n\n"
    "- The CodeAxis team"
)


def registration_received_html(logo_url):
    return f"""\
<style type="text/css">
  @media only screen and (max-width: 600px) {{
    .registration-card {{ padding: 22px 18px !important; }}
    .registration-title {{ font-size: 25px !important; }}
    .registration-status {{ display: block !important; width: 100% !important; }}
    .registration-status-cell {{ display: block !important; width: auto !important; padding: 0 0 12px !important; }}
  }}
</style>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"
       style="width:100%;border-collapse:collapse;font-family:Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#243247;">
  <tr>
    <td class="registration-card" style="padding:8px 4px 24px;">
      <table role="presentation" cellpadding="0" cellspacing="0" style="border-collapse:collapse;">
        <tr>
          <td style="vertical-align:middle;padding-right:12px;">
            <img src="{escape(logo_url, quote=True)}" width="44" height="44" alt="CodeAxis logo"
                 style="display:block;width:44px;height:44px;object-fit:contain;">
          </td>
          <td style="vertical-align:middle;color:#0b2545;font-size:18px;font-weight:700;letter-spacing:.2px;">
            CodeAxis
            <div style="padding-top:3px;color:#64748b;font-size:11px;font-weight:400;letter-spacing:1px;">
              LEARN &middot; BUILD &middot; GROW
            </div>
          </td>
        </tr>
      </table>
    </td>
  </tr>
  <tr>
    <td style="height:3px;background-color:#1d4ed8;font-size:0;line-height:0;">&nbsp;</td>
  </tr>
  <tr>
    <td class="registration-card" style="padding:30px 4px 12px;">
      <p style="margin:0 0 9px;color:#1d4ed8;font-size:12px;font-weight:700;letter-spacing:1.2px;text-transform:uppercase;">
        Registration confirmation
      </p>
      <h1 class="registration-title" style="margin:0 0 20px;color:#0b2545;font-size:29px;line-height:1.25;font-weight:700;">
        Registration received
      </h1>
      <p style="margin:0 0 14px;color:#243247;font-size:16px;line-height:1.65;">
        Hello {{{{student_name}}}},
      </p>
      <p style="margin:0 0 22px;color:#526174;font-size:15px;line-height:1.7;">
        Thank you for registering with CodeAxis. We have received your registration.
        An administrator will review your application and activate your account.
        We will notify you by email once the review is complete.
      </p>
      <table role="presentation" class="registration-status" width="100%" cellpadding="0" cellspacing="0"
             style="width:100%;border-collapse:separate;border-spacing:0;background-color:#f5f8fc;border:1px solid #e1e8f0;border-radius:8px;">
        <tr>
          <td class="registration-status-cell" width="50%" style="width:50%;padding:16px 18px;vertical-align:top;">
            <div style="margin-bottom:8px;color:#64748b;font-size:11px;font-weight:700;letter-spacing:.8px;text-transform:uppercase;">
              Application
            </div>
            <span style="display:inline-block;padding:6px 10px;background-color:#e8f1ff;border-radius:16px;color:#1746a2;font-size:13px;font-weight:700;">
              Received
            </span>
          </td>
          <td class="registration-status-cell" width="50%" style="width:50%;padding:16px 18px;vertical-align:top;">
            <div style="margin-bottom:8px;color:#64748b;font-size:11px;font-weight:700;letter-spacing:.8px;text-transform:uppercase;">
              Account Status
            </div>
            <span style="display:inline-block;padding:6px 10px;background-color:#fff4db;border-radius:16px;color:#805400;font-size:13px;font-weight:700;">
              Pending Administrator Review
            </span>
          </td>
        </tr>
      </table>
      <p style="margin:24px 0 0;color:#526174;font-size:14px;line-height:1.65;">
        Thank you for your interest in CodeAxis. We appreciate your patience while
        your registration is being reviewed.
      </p>
      <p style="margin:22px 0 0;color:#243247;font-size:14px;line-height:1.7;">
        Regards,<br>
        <strong style="color:#0b2545;">Team CodeAxis</strong>
      </p>
    </td>
  </tr>
</table>
"""


def add_registration_received_template(apps, schema_editor):
    EmailTemplate = apps.get_model("notifications", "EmailTemplate")
    logo_url = urljoin(
        settings.SITE_BASE_URL.rstrip("/") + "/",
        settings.STATIC_URL + "images/branding/image.png",
    )
    html_body = registration_received_html(logo_url)

    template = EmailTemplate.objects.filter(event=EVENT, is_active=True).first()
    if template:
        template.html_body = html_body
        template.save(update_fields=["html_body", "updated_at"])
        return

    EmailTemplate.objects.create(
        event=EVENT,
        name="Registration received",
        subject=EMAIL_SUBJECT,
        html_body=html_body,
        text_body=TEXT_BODY,
        is_active=True,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("notifications", "0003_alter_emailtemplate_event"),
    ]

    operations = [
        migrations.RunPython(
            add_registration_received_template,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
