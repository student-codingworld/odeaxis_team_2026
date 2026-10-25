from django.contrib import admin

from .models import (
    AttemptQuestion,
    ExaminationAssignment,
    ExaminationTemplate,
    ExamAttempt,
    QuestionBank,
    QuestionCategory,
    QuestionOption,
    StudentAnswer,
)


@admin.register(QuestionCategory)
class QuestionCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name",)


class QuestionOptionInline(admin.TabularInline):
    model = QuestionOption
    extra = 2


@admin.register(QuestionBank)
class QuestionBankAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "question_text",
        "program",
        "branch",
        "category",
        "difficulty",
        "content_status",
    )
    list_filter = ("content_status", "difficulty", "program", "branch")
    search_fields = ("question_text",)
    readonly_fields = ("content_status", "created_by", "approved_by")
    inlines = (QuestionOptionInline,)


@admin.register(ExaminationTemplate)
class ExaminationTemplateAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "program",
        "branch",
        "question_category",
        "total_questions",
        "is_active",
    )
    list_filter = ("is_active", "program", "branch")
    search_fields = ("title",)
    readonly_fields = ("total_questions", "created_at", "updated_at")


@admin.register(ExaminationAssignment)
class ExaminationAssignmentAdmin(admin.ModelAdmin):
    list_display = (
        "enrollment",
        "template",
        "selected_difficulty",
        "status",
        "assigned_at",
    )
    list_filter = ("status", "selected_difficulty")
    search_fields = (
        "enrollment__enrollment_number",
        "enrollment__student__full_name",
        "template__title",
    )
    readonly_fields = ("question_snapshot", "assigned_at", "created_at", "updated_at")


class AttemptQuestionInline(admin.TabularInline):
    model = AttemptQuestion
    extra = 0
    readonly_fields = ("question", "question_order", "marks", "negative_marks")
    can_delete = False


@admin.register(ExamAttempt)
class ExamAttemptAdmin(admin.ModelAdmin):
    list_display = (
        "assignment",
        "attempt_number",
        "status",
        "marks_obtained",
        "total_marks",
        "percentage",
        "passed",
        "started_at",
    )
    list_filter = ("status", "passed")
    search_fields = ("assignment__enrollment__enrollment_number",)
    readonly_fields = (
        "attempt_number",
        "started_at",
        "expires_at",
        "submitted_at",
        "total_marks",
        "marks_obtained",
        "percentage",
        "passed",
        "created_at",
        "updated_at",
    )
    inlines = (AttemptQuestionInline,)


@admin.register(StudentAnswer)
class StudentAnswerAdmin(admin.ModelAdmin):
    list_display = ("attempt", "question", "selected_option", "updated_at")
    search_fields = ("attempt__assignment__enrollment__enrollment_number",)
    readonly_fields = ("attempt", "question", "selected_option")
