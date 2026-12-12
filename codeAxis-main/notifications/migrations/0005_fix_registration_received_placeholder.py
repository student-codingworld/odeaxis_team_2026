from django.db import migrations


def fix_registration_received_placeholder(apps, schema_editor):
    EmailTemplate = apps.get_model("notifications", "EmailTemplate")
    template = EmailTemplate.objects.filter(
        event="REGISTRATION_RECEIVED", is_active=True
    ).first()
    if template and "Hello {student_name}," in template.html_body:
        template.html_body = template.html_body.replace(
            "Hello {student_name},", "Hello {{student_name}},"
        )
        template.save(update_fields=["html_body", "updated_at"])


class Migration(migrations.Migration):

    dependencies = [
        ("notifications", "0004_registration_received_email_template"),
    ]

    operations = [
        migrations.RunPython(
            fix_registration_received_placeholder,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
