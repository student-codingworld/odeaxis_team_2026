"""Add the student's registered email to the certification payment email.

payment-notification.md requires the payment request to show the student's
registered email in both the plain-text and HTML bodies. The placeholder
(``student_email``) was already supplied by the payment context; this
data migration inserts it into the managed template (surgical insert so any
administrator edits made after 0007 are preserved).
"""
from django.db import migrations

EVENT = "CERTIFICATION_PAYMENT"

TEXT_ANCHOR = "Enrollment: {{enrollment_number}}\n"
TEXT_INSERT = "Registered email: {{student_email}}\n"

HTML_ANCHOR = (
    '      <p style="margin:0 0 12px;color:#0b2545;'
    'font-size:15px;font-weight:700;">\n'
    "        Hello {{student_name}},\n"
    "      </p>"
)
HTML_INSERT = (
    '      <p style="margin:0 0 10px;color:#526174;'
    'font-size:14px;line-height:1.6;">\n'
    "        Registered email: "
    '<strong style="color:#0b2545;">{{student_email}}</strong>\n'
    "      </p>"
)


def add_registered_email(apps, schema_editor):
    EmailTemplate = apps.get_model("notifications", "EmailTemplate")
    for template in EmailTemplate.objects.filter(event=EVENT, is_active=True):
        changed = False
        if "Registered email" not in template.text_body:
            if TEXT_ANCHOR in template.text_body:
                template.text_body = template.text_body.replace(
                    TEXT_ANCHOR,
                    TEXT_ANCHOR + TEXT_INSERT,
                    1,
                )
                changed = True
        if "Registered email" not in template.html_body:
            if HTML_ANCHOR in template.html_body:
                template.html_body = template.html_body.replace(
                    HTML_ANCHOR,
                    HTML_ANCHOR + HTML_INSERT,
                    1,
                )
                changed = True
        if changed:
            template.save(update_fields=["text_body", "html_body", "updated_at"])


class Migration(migrations.Migration):

    dependencies = [
        ("notifications", "0007_certification_payment_email_template"),
    ]

    operations = [
        migrations.RunPython(
            add_registered_email,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
