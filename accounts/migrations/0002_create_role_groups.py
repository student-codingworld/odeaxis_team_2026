"""Create one Django group per CodeAxis role.

Groups are the anchor for role-scoped permissions as later phases introduce
model permissions.
"""
from django.db import migrations

ROLE_GROUPS = [
    ("SUPER_ADMINISTRATOR", "Super Administrator"),
    ("ADMINISTRATOR", "Administrator"),
    ("INTERNSHIP_OFFER_MANAGER", "Internship Offer Manager"),
    ("ACADEMIC_CONTENT_MANAGER", "Academic Content Manager"),
    ("REPORTING_AUDIT_VIEWER", "Reporting & Audit Viewer"),
    ("STUDENT", "Student"),
]


def create_role_groups(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    for name, display in ROLE_GROUPS:
        Group.objects.get_or_create(name=name)


def remove_role_groups(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Group.objects.filter(name__in=[name for name, _ in ROLE_GROUPS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0001_initial"),
        ("auth", "0010_alter_group_name_max_length"),
    ]

    operations = [
        migrations.RunPython(create_role_groups, remove_role_groups),
    ]
