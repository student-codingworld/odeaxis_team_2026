from django.contrib import admin

from .models import Certificate, CertificateTemplate


@admin.register(CertificateTemplate)
class CertificateTemplateAdmin(admin.ModelAdmin):
    list_display = (
        "template_code",
        "name",
        "certificate_type",
        "content_status",
        "page_orientation",
        "updated_at",
    )
    list_filter = ("content_status", "certificate_type", "page_orientation")
    search_fields = ("template_code", "name")
    readonly_fields = ("approved_by", "approved_at", "created_at", "updated_at")


@admin.register(Certificate)
class CertificateAdmin(admin.ModelAdmin):
    list_display = (
        "certificate_number",
        "student_name_snapshot",
        "program_name_snapshot",
        "status",
        "issue_date",
        "issued_by",
    )
    list_filter = ("status", "program_name_snapshot")
    search_fields = (
        "certificate_number",
        "verification_code",
        "student_name_snapshot",
        "enrollment__enrollment_number",
    )
    readonly_fields = (
        "certificate_number",
        "verification_code",
        "student_name_snapshot",
        "program_name_snapshot",
        "program_code_snapshot",
        "campaign_name_snapshot",
        "batch_name_snapshot",
        "project_name_snapshot",
        "score_snapshot",
        "issue_date",
        "issued_by",
        "issued_at",
        "revoked_at",
        "revoked_by",
        "created_at",
        "updated_at",
    )
    raw_id_fields = ("enrollment", "template", "reissued_by_certificate")
