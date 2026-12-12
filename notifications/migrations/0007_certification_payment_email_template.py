"""Create the active CERTIFICATION_PAYMENT email template.

The certification payment request email is rendered from this managed
template (placeholders are filled per student by the central notification
service). Administrators can edit or deactivate it later from the email
templates admin without code changes.
"""
from django.db import migrations

EVENT = "CERTIFICATION_PAYMENT"
EMAIL_SUBJECT = (
    "Your CodeAxis Certification Eligibility Is Confirmed \u2013 "
    "Complete Your Payment"
)

TEXT_BODY = (
    "Hello {{student_name}},\n\n"
    "Congratulations! Your CodeAxis certification eligibility is "
    "confirmed. Your project has been approved and you have passed the "
    "certification examination.\n\n"
    "Enrollment: {{enrollment_number}}\n"
    "Program: {{program_name}} ({{batch_name}})\n"
    "Project: {{project_title}}\n"
    "Examination: {{exam_title}} - passed\n\n"
    "Certification payment due: {{final_amount}} {{currency}}\n\n"
    "To complete your payment:\n"
    "1. Scan the CodeAxis payment QR code in the attached "
    "codeaxis_payment_qr.png (also shown at {{payment_qr_url}}).\n"
    "2. Upload your payment proof from My payments on your dashboard: "
    "{{payment_page_url}}\n\n"
    "{{payment_instructions}}\n\n"
    "Need help? Reply to this email or raise a query from your CodeAxis "
    "dashboard.\n\n"
    "- The CodeAxis team"
)

HTML_BODY = """\
<style type="text/css">
  @media only screen and (max-width: 600px) {
    .cp-card { padding: 22px 16px !important; }
    .cp-title { font-size: 24px !important; }
    .cp-status-cell { display: block !important; width: 100% !important; padding: 0 0 12px !important; }
    .cp-amount { font-size: 30px !important; }
    .cp-qr { width: 180px !important; height: auto !important; }
    .cp-btn { display: block !important; width: 100% !important; }
  }
</style>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"
       style="width:100%;border-collapse:collapse;font-family:Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#243247;">
  <tr>
    <td class="cp-card" style="padding:8px 4px 12px;">
      <p style="margin:0 0 9px;color:#1d4ed8;font-size:12px;font-weight:700;letter-spacing:1.2px;text-transform:uppercase;">
        Certification eligibility confirmed
      </p>
      <h1 class="cp-title" style="margin:0 0 18px;color:#0b2545;font-size:28px;line-height:1.25;font-weight:700;">
        You are eligible for certification
      </h1>
      <p style="margin:0 0 12px;color:#243247;font-size:16px;line-height:1.65;">
        Hello {{student_name}},
      </p>
      <p style="margin:0 0 20px;color:#526174;font-size:15px;line-height:1.7;">
        Great news! Your CodeAxis certification eligibility is confirmed.
        Your project has been approved and you have passed the
        certification examination. Complete the certification payment below
        to receive your certificate.
      </p>
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
             style="width:100%;border-collapse:separate;border-spacing:0;background-color:#f5f8fc;border:1px solid #e1e8f0;border-radius:8px;margin:0 0 18px;">
        <tr>
          <td class="cp-status-cell" width="50%" style="width:50%;padding:14px 16px;vertical-align:top;border-right:1px solid #e1e8f0;">
            <div style="margin-bottom:6px;color:#64748b;font-size:11px;font-weight:700;letter-spacing:.8px;text-transform:uppercase;">
              Enrollment
            </div>
            <span style="font-size:14px;font-weight:700;color:#0b2545;">{{enrollment_number}}</span>
          </td>
          <td class="cp-status-cell" width="50%" style="width:50%;padding:14px 16px;vertical-align:top;">
            <div style="margin-bottom:6px;color:#64748b;font-size:11px;font-weight:700;letter-spacing:.8px;text-transform:uppercase;">
              Program
            </div>
            <span style="font-size:14px;font-weight:700;color:#0b2545;">{{program_name}}</span>
            <div style="padding-top:4px;color:#64748b;font-size:12px;">{{batch_name}}</div>
          </td>
        </tr>
        <tr>
          <td class="cp-status-cell" width="50%" style="width:50%;padding:14px 16px;vertical-align:top;border-right:1px solid #e1e8f0;border-top:1px solid #e1e8f0;">
            <div style="margin-bottom:6px;color:#64748b;font-size:11px;font-weight:700;letter-spacing:.8px;text-transform:uppercase;">
              Project
            </div>
            <span style="display:inline-block;padding:5px 10px;background-color:#e5f6ec;border-radius:16px;color:#157347;font-size:12px;font-weight:700;">
              Approved
            </span>
            <div style="padding-top:6px;font-size:13px;color:#243247;">{{project_title}}</div>
          </td>
          <td class="cp-status-cell" width="50%" style="width:50%;padding:14px 16px;vertical-align:top;border-top:1px solid #e1e8f0;">
            <div style="margin-bottom:6px;color:#64748b;font-size:11px;font-weight:700;letter-spacing:.8px;text-transform:uppercase;">
              Examination
            </div>
            <span style="display:inline-block;padding:5px 10px;background-color:#e5f6ec;border-radius:16px;color:#157347;font-size:12px;font-weight:700;">
              Passed
            </span>
            <div style="padding-top:6px;font-size:13px;color:#243247;">{{exam_title}}</div>
          </td>
        </tr>
      </table>
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
             style="width:100%;border-collapse:separate;border-spacing:0;background-color:#0b2545;border-radius:8px;margin:0 0 20px;">
        <tr>
          <td style="padding:20px 18px;text-align:center;">
            <div style="margin-bottom:8px;color:#93c5fd;font-size:11px;font-weight:700;letter-spacing:1.2px;text-transform:uppercase;">
              Certification payment due
            </div>
            <div class="cp-amount" style="color:#ffffff;font-size:36px;font-weight:700;line-height:1.2;">
              {{final_amount}} <span style="font-size:18px;font-weight:600;">{{currency}}</span>
            </div>
          </td>
        </tr>
      </table>
      <p style="margin:0 0 12px;color:#0b2545;font-size:15px;font-weight:700;">
        Pay by scanning the CodeAxis payment QR code
      </p>
      <table role="presentation" cellpadding="0" cellspacing="0" style="border-collapse:collapse;margin:0 0 8px;">
        <tr>
          <td style="padding:14px;background-color:#f5f8fc;border:1px solid #e1e8f0;border-radius:8px;text-align:center;">
            <img src="{{payment_qr_url}}" alt="CodeAxis payment QR code"
                 class="cp-qr"
                 style="display:block;width:210px;height:auto;margin:0 auto;border-radius:6px;">
            <div style="padding-top:10px;color:#64748b;font-size:12px;line-height:1.5;">
              The same QR image is attached to this email as<br>
              <strong>codeaxis_payment_qr.png</strong>.
            </div>
          </td>
        </tr>
      </table>
      <p style="margin:14px 0 8px;color:#243247;font-size:15px;line-height:1.7;font-weight:700;">
        How to complete your payment
      </p>
      <ol style="margin:0 0 16px;padding-left:22px;color:#526174;font-size:14px;line-height:1.8;">
        <li>Scan the QR code above with your payment app and pay {{final_amount}} {{currency}}.</li>
        <li>Upload your payment proof from <strong>My payments</strong> on your CodeAxis dashboard.</li>
        <li>Our team verifies the payment, after which your certificate is generated.</li>
      </ol>
      <p style="margin:0 0 16px;color:#526174;font-size:14px;line-height:1.7;background-color:#f5f8fc;border:1px solid #e1e8f0;border-radius:8px;padding:12px 14px;">
        {{payment_instructions}}
      </p>
      <table role="presentation" cellpadding="0" cellspacing="0" style="border-collapse:collapse;margin:0 0 18px;">
        <tr>
          <td style="background-color:#1d4ed8;border-radius:6px;">
            <a class="cp-btn" href="{{payment_page_url}}"
               style="display:inline-block;padding:12px 22px;color:#ffffff;font-size:14px;font-weight:700;text-decoration:none;">
              Open My payments &rarr;
            </a>
          </td>
        </tr>
      </table>
      <p style="margin:0 0 6px;color:#526174;font-size:13px;line-height:1.65;">
        Need help? Reply to this email or raise a query from your CodeAxis
        dashboard &mdash; our support team is happy to assist.
      </p>
      <p style="margin:16px 0 0;color:#243247;font-size:14px;line-height:1.7;">
        Regards,<br>
        <strong style="color:#0b2545;">Team CodeAxis</strong>
        <span style="color:#94a3b8;"> &middot; Learn &middot; Build &middot; Grow</span>
      </p>
    </td>
  </tr>
</table>
"""


def add_certification_payment_template(apps, schema_editor):
    EmailTemplate = apps.get_model("notifications", "EmailTemplate")
    template = EmailTemplate.objects.filter(event=EVENT, is_active=True).first()
    if template:
        template.subject = EMAIL_SUBJECT
        template.html_body = HTML_BODY
        template.text_body = TEXT_BODY
        template.save(
            update_fields=["subject", "html_body", "text_body", "updated_at"]
        )
        return

    EmailTemplate.objects.create(
        event=EVENT,
        name="Certification payment request",
        subject=EMAIL_SUBJECT,
        html_body=HTML_BODY,
        text_body=TEXT_BODY,
        is_active=True,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("notifications", "0006_emaildeliverylog_enrollment_and_more"),
    ]

    operations = [
        migrations.RunPython(
            add_certification_payment_template,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
