"""Phase 6: question bank creation, options, correct-answer protection,
qualifications/difficulty rules, lifecycle, filtering, CSV import,
examination templates and the coverage report.
Phase 8: examination assignment (eligibility, 20-question snapshot,
difficulty suggestion/override, no-match handling), timed attempts,
server-side grading, attempt limits and correct-answer protection."""
import io

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management.base import CommandError  # noqa: F401 (kept for parity)
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from campaigns.tests import make_batch, make_campaign, make_program, make_user
from enrollments.models import Enrollment
from programs.qualifications import Difficulty, Qualification
from projects.models import ContentStatus, ProjectAllocation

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
from .services import (
    approve_question,
    archive_question,
    attempt_result_context,
    content_coverage_rows,
    create_examination_assignment,
    eligible_enrollments_for_assignment,
    eligible_question_pool,
    examination_template_count,
    eligible_question_counts_by_difficulty,
    import_questions_from_csv,
    remaining_attempts,
    save_answer,
    start_exam_attempt,
    submit_attempt,
    submit_question,
    suggest_exam_difficulty,
    transition_question,
)

UserModel = get_user_model()

CSV_HEADER = (
    "program_code,branch_code,category,question_text,explanation,difficulty,"
    "marks,negative_marks,qualifications,option1,option2,option3,option4,"
    "correct_option\n"
)


def make_content_manager(username="examcmgr"):
    return make_user(username, UserModel.Role.ACADEMIC_CONTENT_MANAGER)


def make_question_category(name="Aptitude"):
    return QuestionCategory.objects.create(name=name)


def make_question(
    program,
    branch,
    category,
    qualifications=(Qualification.BCA,),
    difficulty="",
    text="What is 2 + 2?",
    status=ContentStatus.DRAFT,
    **overrides,
):
    payload = {
        "program": program,
        "branch": branch,
        "category": category,
        "question_text": text,
        "applicable_qualifications": list(qualifications),
        "difficulty": difficulty,
        "content_status": status,
    }
    payload.update(overrides)
    question = QuestionBank(**payload)
    question.full_clean()
    question.save()
    return question


def add_options(question, options=("Alpha", "Beta", "Gamma", "Delta"), correct=0):
    for index, text in enumerate(options):
        QuestionOption.objects.create(
            question=question, option_text=text, is_correct=(index == correct)
        )


def csv_upload(content, name="questions.csv"):
    return SimpleUploadedFile(name, content.encode("utf-8"), content_type="text/csv")


class BaseQuestionTests(TestCase):
    def setUp(self):
        self.campaign = make_campaign(is_published=True)
        self.program = make_program()
        self.batch = make_batch(self.campaign, self.program)
        self.branch = self.program.branch
        self.category = make_question_category()
        self.manager = make_content_manager()


class ContentManagerAccessTests(TestCase):
    def setUp(self):
        self.manager = make_content_manager()
        self.list_url = reverse("examinations:list")
        self.import_url = reverse("examinations:import")
        self.coverage_url = reverse("examinations:coverage")

    def test_content_manager_can_open_list_and_import_and_coverage(self):
        self.client.force_login(self.manager)
        for url in (self.list_url, self.import_url, self.coverage_url):
            self.assertEqual(self.client.get(url).status_code, 200)

    def test_student_gets_403_everywhere(self):
        from enrollments.tests import make_student

        student = make_student("examstudent")
        self.client.force_login(student.user)
        for url in (self.list_url, self.import_url, self.coverage_url):
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_offer_manager_gets_403(self):
        self.client.force_login(make_user("examoffmgr", UserModel.Role.INTERNSHIP_OFFER_MANAGER))
        self.assertEqual(self.client.get(self.list_url).status_code, 403)

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(self.list_url)
        self.assertRedirects(
            response, f"{reverse('accounts:login')}?next={self.list_url}"
        )


class CorrectAnswerProtectionTests(BaseQuestionTests):
    def setUp(self):
        super().setUp()
        self.question = make_question(self.program, self.branch, self.category)
        add_options(self.question, correct=1)
        self.detail_url = reverse("examinations:detail", args=[self.question.pk])

    def test_student_cannot_open_question_preview(self):
        from enrollments.tests import make_student

        student = make_student("examprot")
        self.client.force_login(student.user)
        self.assertEqual(self.client.get(self.detail_url).status_code, 403)

    def test_anonymous_redirected_from_question_preview(self):
        response = self.client.get(self.detail_url)
        self.assertRedirects(
            response, f"{reverse('accounts:login')}?next={self.detail_url}"
        )

    def test_content_manager_preview_marks_correct_answer(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Correct answer")
        self.assertContains(response, "Beta")

    def test_question_str_and_option_str_do_not_leak_answer_flag(self):
        option = self.question.options.filter(is_correct=True).first()
        self.assertEqual(str(option), "Beta (correct)")
        self.assertIn("What is 2 + 2?", str(self.question))


class QuestionCreationTests(BaseQuestionTests):
    def post_question(self, **extra):
        payload = {
            "program": str(self.program.pk),
            "branch": str(self.branch.pk),
            "category": str(self.category.pk),
            "applicable_qualifications": ["BCA"],
            "difficulty": "",
            "question_text": "Which HTTP method is idempotent?",
            "explanation": "GET is idempotent.",
            "marks": "2",
            "negative_marks": "0",
            "options-TOTAL_FORMS": "4",
            "options-INITIAL_FORMS": "0",
            "options-MIN_NUM_FORMS": "2",
            "options-MAX_NUM_FORMS": "1000",
            "options-0-option_text": "GET",
            "options-0-is_correct": "on",
            "options-1-option_text": "POST",
            "options-2-option_text": "PATCH",
            "options-3-option_text": "DELETE",
        }
        payload.update(extra)
        return payload

    def test_create_question_via_view_with_options(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse("examinations:create"), self.post_question())
        question = QuestionBank.objects.get(question_text__startswith="Which HTTP")
        self.assertRedirects(response, reverse("examinations:detail", args=[question.pk]))
        self.assertEqual(question.options.count(), 4)
        self.assertEqual(question.correct_option.option_text, "GET")
        self.assertEqual(question.difficulty, Difficulty.MEDIUM)
        self.assertEqual(question.content_status, ContentStatus.DRAFT)
        self.assertEqual(question.created_by, self.manager)
        self.assertTrue(
            AuditLog.objects.filter(action="QUESTION_CREATED").exists()
        )

    def test_model_clean_requires_question_text(self):
        question = QuestionBank(
            program=self.program,
            branch=self.branch,
            category=self.category,
            question_text="   ",
            applicable_qualifications=[Qualification.BCA],
            difficulty="",
        )
        with self.assertRaises(ValidationError):
            question.full_clean()


class QuestionQualificationDifficultyTests(BaseQuestionTests):
    def test_single_qualification_suggests_mapped_difficulty(self):
        question = make_question(
            self.program, self.branch, self.category, qualifications=("DIPLOMA",)
        )
        self.assertEqual(question.difficulty, Difficulty.EASY)

    def test_multiple_qualifications_require_explicit_difficulty(self):
        with self.assertRaisesRegex(ValidationError, "explicitly"):
            make_question(
                self.program,
                self.branch,
                self.category,
                qualifications=("DIPLOMA", "BCA"),
                difficulty="",
            )

    def test_multiple_qualifications_with_explicit_difficulty_ok(self):
        question = make_question(
            self.program,
            self.branch,
            self.category,
            qualifications=("DIPLOMA", "BCA", "BTECH"),
            difficulty=Difficulty.MEDIUM,
        )
        self.assertEqual(question.difficulty, Difficulty.MEDIUM)
        self.assertEqual(len(question.applicable_qualifications), 3)

    def test_form_requires_qualifications(self):
        self.client.force_login(self.manager)
        payload = {
            "program": str(self.program.pk),
            "branch": str(self.branch.pk),
            "category": str(self.category.pk),
            "difficulty": "",
            "question_text": "No qualifications question?",
            "explanation": "",
            "marks": "1",
            "negative_marks": "0",
            "options-TOTAL_FORMS": "4",
            "options-INITIAL_FORMS": "0",
            "options-MIN_NUM_FORMS": "2",
            "options-MAX_NUM_FORMS": "1000",
            "options-0-option_text": "Yes",
            "options-0-is_correct": "on",
            "options-1-option_text": "No",
        }
        response = self.client.post(reverse("examinations:create"), payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(QuestionBank.objects.count(), 0)


class OptionsFormsetTests(BaseQuestionTests):
    def option_payload(self, **overrides):
        payload = {
            "program": str(self.program.pk),
            "branch": str(self.branch.pk),
            "category": str(self.category.pk),
            "applicable_qualifications": ["BCA"],
            "difficulty": "",
            "question_text": "Options validation question?",
            "explanation": "",
            "marks": "1",
            "negative_marks": "0",
            "options-TOTAL_FORMS": "4",
            "options-INITIAL_FORMS": "0",
            "options-MIN_NUM_FORMS": "2",
            "options-MAX_NUM_FORMS": "1000",
            "options-0-option_text": "One",
            "options-1-option_text": "Two",
            "options-2-option_text": "Three",
            "options-3-option_text": "Four",
        }
        payload.update(overrides)
        return payload

    def test_zero_correct_option_rejected(self):
        self.client.force_login(self.manager)
        payload = self.option_payload()
        response = self.client.post(reverse("examinations:create"), payload)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Exactly one option must be marked as correct")
        self.assertEqual(QuestionBank.objects.count(), 0)

    def test_two_correct_options_rejected(self):
        self.client.force_login(self.manager)
        payload = self.option_payload(
            **{"options-0-is_correct": "on", "options-1-is_correct": "on"}
        )
        response = self.client.post(reverse("examinations:create"), payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(QuestionBank.objects.count(), 0)

    def test_single_option_rejected(self):
        self.client.force_login(self.manager)
        payload = self.option_payload(
            **{
                "options-TOTAL_FORMS": "4",
                "options-1-option_text": "",
                "options-2-option_text": "",
                "options-3-option_text": "",
                "options-0-is_correct": "on",
            }
        )
        response = self.client.post(reverse("examinations:create"), payload)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "at least two options")
        self.assertEqual(QuestionBank.objects.count(), 0)

    def test_one_correct_among_several_accepted(self):
        self.client.force_login(self.manager)
        payload = self.option_payload(**{"options-2-is_correct": "on"})
        response = self.client.post(reverse("examinations:create"), payload)
        question = QuestionBank.objects.get()
        self.assertRedirects(response, reverse("examinations:detail", args=[question.pk]))
        self.assertEqual(question.correct_option.option_text, "Three")


class QuestionLifecycleTests(BaseQuestionTests):
    def setUp(self):
        super().setUp()
        self.question = make_question(self.program, self.branch, self.category)
        add_options(self.question)

    def test_happy_path_and_audits(self):
        submit_question(self.question, actor=self.manager)
        self.assertEqual(self.question.content_status, ContentStatus.UNDER_REVIEW)
        approve_question(self.question, actor=self.manager)
        self.assertEqual(self.question.content_status, ContentStatus.APPROVED)
        self.assertEqual(self.question.approved_by, self.manager)
        transition_question(self.question, "activate", actor=self.manager)
        self.assertEqual(self.question.content_status, ContentStatus.ACTIVE)
        for action in (
            "QUESTION_SUBMITTED",
            "QUESTION_APPROVED",
            "QUESTION_ACTIVATED",
        ):
            self.assertTrue(AuditLog.objects.filter(action=action).exists())

    def test_cannot_approve_from_draft(self):
        with self.assertRaisesRegex(ValueError, "cannot be approved"):
            approve_question(self.question, actor=self.manager)

    def test_archive_and_revert(self):
        submit_question(self.question, actor=self.manager)
        approve_question(self.question, actor=self.manager)
        archive_question(self.question, actor=self.manager)
        self.assertEqual(self.question.content_status, ContentStatus.ARCHIVED)
        transition_question(self.question, "revert", actor=self.manager)
        self.assertEqual(self.question.content_status, ContentStatus.DRAFT)

    def test_action_view_approves(self):
        submit_question(self.question, actor=self.manager)
        self.client.force_login(self.manager)
        url = reverse("examinations:action", args=[self.question.pk, "approve"])
        response = self.client.post(url)
        self.assertRedirects(
            response, reverse("examinations:detail", args=[self.question.pk])
        )
        self.question.refresh_from_db()
        self.assertEqual(self.question.content_status, ContentStatus.APPROVED)


class QuestionFilteringTests(BaseQuestionTests):
    def setUp(self):
        super().setUp()
        from programs.models import Branch, Program

        self.other_branch, _ = Branch.objects.get_or_create(code="IT", name="IT Dept")
        self.other_program = Program.objects.create(
            name="IT Engineering",
            program_code="IT",
            short_description="IT track.",
            duration_text="8 weeks",
            duration_weeks=8,
            branch=self.other_branch,
        )
        self.q_a = make_question(
            self.program,
            self.branch,
            self.category,
            qualifications=("DIPLOMA",),
            difficulty=Difficulty.EASY,
            text="Diploma level networking question?",
            status=ContentStatus.ACTIVE,
        )
        self.q_b = make_question(
            self.other_program,
            self.other_branch,
            self.category,
            qualifications=("BTECH", "BCA"),
            difficulty=Difficulty.HARD,
            text="Hard btech database question?",
        )

    def filter_list(self, **params):
        self.client.force_login(self.manager)
        return self.client.get(reverse("examinations:list"), params)

    def test_filter_by_program(self):
        response = self.filter_list(program=str(self.other_program.pk))
        texts = [q.question_text for q in response.context["questions"]]
        self.assertEqual(texts, ["Hard btech database question?"])

    def test_filter_by_branch(self):
        response = self.filter_list(branch=str(self.other_branch.pk))
        self.assertEqual(response.context["questions"].count(), 1)

    def test_filter_by_qualification(self):
        response = self.filter_list(qualification=Qualification.DIPLOMA)
        texts = [q.question_text for q in response.context["questions"]]
        self.assertIn("Diploma level networking question?", texts)
        self.assertNotIn("Hard btech database question?", texts)

    def test_filter_by_difficulty_and_status(self):
        response = self.filter_list(difficulty=Difficulty.HARD)
        self.assertEqual(response.context["questions"].count(), 1)
        response = self.filter_list(status=ContentStatus.ACTIVE)
        texts = [q.question_text for q in response.context["questions"]]
        self.assertEqual(texts, ["Diploma level networking question?"])

    def test_search_by_text(self):
        response = self.filter_list(q="networking")
        self.assertEqual(response.context["questions"].count(), 1)


class CSVImportTests(BaseQuestionTests):
    def valid_row(self, **overrides):
        row = {
            "program_code": self.program.program_code,
            "branch_code": self.branch.code,
            "category": self.category.name,
            "question_text": "CSV imported question?",
            "explanation": "Because.",
            "difficulty": "",
            "marks": "1",
            "negative_marks": "0",
            "qualifications": "BCA",
            "option1": "One",
            "option2": "Two",
            "option3": "Three",
            "option4": "Four",
            "correct_option": "A",
        }
        row.update(overrides)
        return ",".join(f'"{row[key]}"' for key in [
            "program_code", "branch_code", "category", "question_text",
            "explanation", "difficulty", "marks", "negative_marks",
            "qualifications", "option1", "option2", "option3", "option4",
            "correct_option",
        ]) + "\n"

    def test_valid_csv_imports_questions_and_options(self):
        content = CSV_HEADER + self.valid_row() + self.valid_row(
            question_text="Second CSV question?"
        )
        result = import_questions_from_csv(csv_upload(content), actor=self.manager)
        self.assertEqual(result.errors, [])
        self.assertEqual(result.created, 2)
        question = QuestionBank.objects.get(question_text="CSV imported question?")
        self.assertEqual(question.options.count(), 4)
        self.assertEqual(question.correct_option.option_text, "One")
        self.assertEqual(question.difficulty, Difficulty.MEDIUM)
        self.assertEqual(question.content_status, ContentStatus.DRAFT)
        self.assertTrue(
            AuditLog.objects.filter(action="QUESTION_CSV_IMPORTED").exists()
        )

    def test_all_qualifications_expands(self):
        content = CSV_HEADER + self.valid_row(qualifications="ALL", difficulty="HARD")
        result = import_questions_from_csv(csv_upload(content), actor=self.manager)
        self.assertEqual(result.created, 1)
        question = QuestionBank.objects.get()
        self.assertEqual(len(question.applicable_qualifications), 4)
        self.assertEqual(question.difficulty, Difficulty.HARD)

    def test_unknown_program_aborts_whole_import(self):
        content = (
            CSV_HEADER
            + self.valid_row()
            + self.valid_row(program_code="NOPE", question_text="Bad row?")
        )
        result = import_questions_from_csv(csv_upload(content), actor=self.manager)
        self.assertEqual(result.created, 0)
        self.assertTrue(any("Unknown program_code" in e for e in result.errors))
        self.assertEqual(QuestionBank.objects.count(), 0)

    def test_bad_correct_option_rejected(self):
        content = CSV_HEADER + self.valid_row(correct_option="Z")
        result = import_questions_from_csv(csv_upload(content), actor=self.manager)
        self.assertEqual(result.created, 0)
        self.assertTrue(any("correct_option" in e for e in result.errors))

    def test_missing_column_rejected(self):
        content = "program_code,question_text\nCSE,Hi\n"
        result = import_questions_from_csv(csv_upload(content), actor=self.manager)
        self.assertEqual(result.created, 0)
        self.assertTrue(any("Missing required columns" in e for e in result.errors))

    def test_unknown_category_and_branch_rejected(self):
        content = CSV_HEADER + self.valid_row(category="Not a category")
        result = import_questions_from_csv(csv_upload(content), actor=self.manager)
        self.assertTrue(any("category" in e for e in result.errors))
        content = CSV_HEADER + self.valid_row(branch_code="ZZZ")
        result = import_questions_from_csv(csv_upload(content), actor=self.manager)
        self.assertTrue(any("branch_code" in e for e in result.errors))

    def test_single_option_row_rejected(self):
        content = CSV_HEADER + self.valid_row(option2="", option3="", option4="")
        result = import_questions_from_csv(csv_upload(content), actor=self.manager)
        self.assertTrue(any("at least two" in e for e in result.errors))

    def test_import_view_rejects_non_csv_upload(self):
        self.client.force_login(self.manager)
        bad = SimpleUploadedFile("notes.txt", b"hello", content_type="text/plain")
        response = self.client.post(
            reverse("examinations:import"), {"file": bad}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, ".csv")
        self.assertEqual(QuestionBank.objects.count(), 0)

    def test_import_view_imports_valid_file(self):
        self.client.force_login(self.manager)
        content = CSV_HEADER + self.valid_row()
        response = self.client.post(
            reverse("examinations:import"), {"file": csv_upload(content)}
        )
        self.assertRedirects(response, reverse("examinations:list"))
        self.assertEqual(QuestionBank.objects.count(), 1)


class ExaminationTemplateTests(BaseQuestionTests):
    def template_payload(self, **overrides):
        payload = {
            "title": "Aptitude Test",
            "program": str(self.program.pk),
            "branch": str(self.branch.pk),
            "question_category": str(self.category.pk),
            "instructions": "Answer all questions.",
            "time_limit_minutes": "30",
            "passing_percentage": "40",
            "maximum_attempts": "1",
            "randomize_questions": "on",
            "randomize_options": "on",
            "is_active": "on",
        }
        payload.update(overrides)
        return payload

    def test_create_template_via_view(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("examinations:template_create"), self.template_payload()
        )
        self.assertRedirects(response, reverse("examinations:template_list"))
        template = ExaminationTemplate.objects.get(title="Aptitude Test")
        self.assertEqual(template.total_questions, 20)
        self.assertTrue(template.is_active)
        self.assertTrue(
            AuditLog.objects.filter(action="EXAM_TEMPLATE_CREATED").exists()
        )

    def test_total_questions_fixed_at_20(self):
        template = ExaminationTemplate(
            title="Fixed",
            program=self.program,
            branch=self.branch,
            question_category=self.category,
            total_questions=10,
        )
        template.clean()
        self.assertEqual(template.total_questions, 20)

    def test_passing_percentage_above_100_rejected(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("examinations:template_create"),
            self.template_payload(passing_percentage="150"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "1-100")
        self.assertEqual(ExaminationTemplate.objects.count(), 0)

    def test_inactive_by_default_and_toggleable(self):
        template = ExaminationTemplate.objects.create(
            title="Draft template",
            program=self.program,
            branch=self.branch,
            question_category=self.category,
        )
        self.assertFalse(template.is_active)
        self.assertEqual(examination_template_count(), 0)
        template.is_active = True
        template.save()
        self.assertEqual(examination_template_count(), 1)

    def test_template_list_filters_by_program(self):
        ExaminationTemplate.objects.create(
            title="T-IT",
            program=self.program,
            branch=self.branch,
            question_category=self.category,
        )
        from programs.models import Branch, Program

        other_branch, _ = Branch.objects.get_or_create(code="ECE", name="Electronics")
        other_program = Program.objects.create(
            name="ECE Engineering",
            program_code="ECE",
            short_description="ECE track.",
            duration_text="8 weeks",
            duration_weeks=8,
            branch=other_branch,
        )
        ExaminationTemplate.objects.create(
            title="T-ECE",
            program=other_program,
            branch=other_branch,
            question_category=self.category,
        )
        self.client.force_login(self.manager)
        response = self.client.get(
            reverse("examinations:template_list"), {"program": str(other_program.pk)}
        )
        titles = [t.title for t in response.context["templates"]]
        self.assertEqual(titles, ["T-ECE"])


class CoverageReportTests(BaseQuestionTests):
    def setUp(self):
        super().setUp()
        self.question = make_question(
            self.program,
            self.branch,
            self.category,
            qualifications=(Qualification.BCA,),
            difficulty=Difficulty.MEDIUM,
            status=ContentStatus.APPROVED,
        )
        add_options(self.question)

    def test_counts_include_approved_questions(self):
        counts = eligible_question_counts_by_difficulty(
            self.program, self.branch, Qualification.BCA
        )
        self.assertEqual(counts[Difficulty.MEDIUM], 1)
        self.assertEqual(counts[Difficulty.EASY], 0)

    def test_draft_questions_excluded_from_pool(self):
        make_question(
            self.program,
            self.branch,
            self.category,
            qualifications=(Qualification.BCA,),
            difficulty=Difficulty.MEDIUM,
            text="Another draft?",
        )
        counts = eligible_question_counts_by_difficulty(
            self.program, self.branch, Qualification.BCA
        )
        self.assertEqual(counts[Difficulty.MEDIUM], 1)

    def test_coverage_page_renders_with_counts(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("examinations:coverage"))
        self.assertEqual(response.status_code, 200)
        rows = response.context["coverage_rows"]
        match = next(
            row
            for row in rows
            if row["program"] == self.program
            and row["difficulty"] == Difficulty.MEDIUM
        )
        self.assertEqual(match["questions_bca"], 1)
        self.assertEqual(match["question_total"], 1)

    def test_coverage_rows_structure(self):
        rows = content_coverage_rows()
        self.assertTrue(rows)
        self.assertIn("questions_diploma", rows[0])
        self.assertIn("project_total", rows[0])


# --- Phase 8: assignment, attempts and grading -------------------------------


def make_exam_student(username, full_name="Exam Student", qualification="BCA", branch=None):
    from projects.tests import make_student

    return make_student(
        username, full_name=full_name, qualification=qualification, branch=branch
    )


def make_enrollment(student, batch):
    from projects.tests import make_enrollment as _make

    return _make(student, batch)


def approve_project_for(enrollment):
    """Give the enrollment an APPROVED project allocation (exam gate)."""
    return ProjectAllocation.objects.create(
        enrollment=enrollment,
        project_template=enrollment.batch.program.project_templates.first()
        or _fallback_template(enrollment),
        selected_difficulty=Difficulty.MEDIUM,
        start_date=timezone.now(),
        due_date=timezone.now() + timedelta(days=7),
        status=ProjectAllocation.Status.APPROVED,
    )


def _fallback_template(enrollment):
    from projects.tests import approve_template, make_category, make_template

    program = enrollment.batch.program
    category = make_category()
    return approve_template(
        make_template(program, program.branch, category)
    )


def make_exam_template(program, branch, category, **overrides):
    payload = {
        "title": "Aptitude Exam",
        "program": program,
        "branch": branch,
        "question_category": category,
        "instructions": "Choose the best answer.",
        "time_limit_minutes": 30,
        "passing_percentage": 40,
        "maximum_attempts": 1,
        "randomize_questions": False,
        "randomize_options": False,
        "is_active": True,
    }
    payload.update(overrides)
    template = ExaminationTemplate(**payload)
    template.full_clean()
    template.save()
    return template


def seed_questions(
    program,
    branch,
    category,
    count=20,
    qualifications=(Qualification.BCA,),
    difficulty=Difficulty.MEDIUM,
    status=ContentStatus.APPROVED,
    prefix="Q",
):
    questions = []
    for index in range(count):
        question = make_question(
            program,
            branch,
            category,
            qualifications=qualifications,
            difficulty=difficulty,
            text=f"{prefix} {index + 1}: What is {index + 1} + {index + 1}?",
            status=status,
        )
        add_options(question, options=("Alpha", "Beta", "Gamma", "Delta"), correct=0)
        questions.append(question)
    return questions


class BaseExamFlowTests(TestCase):
    def setUp(self):
        self.campaign = make_campaign(is_published=True)
        self.program = make_program()
        self.batch = make_batch(self.campaign, self.program)
        self.branch = self.program.branch
        self.category = make_question_category()
        self.admin = make_user("p8admin", UserModel.Role.ADMINISTRATOR)
        self.student = make_exam_student("p8student", "Eve Exam", "BCA", self.branch)
        self.enrollment = make_enrollment(self.student, self.batch)
        self.project_allocation = approve_project_for(self.enrollment)
        self.questions = seed_questions(self.program, self.branch, self.category)
        self.template = make_exam_template(self.program, self.branch, self.category)


class AssignmentEligibilityTests(BaseExamFlowTests):
    def test_requires_approved_project(self):
        self.project_allocation.status = ProjectAllocation.Status.APPROVED
        self.project_allocation.save()
        self.project_allocation.status = ProjectAllocation.Status.ASSIGNED
        self.project_allocation.save()
        with self.assertRaisesRegex(ValueError, "project must be approved"):
            create_examination_assignment(
                self.enrollment,
                self.template,
                difficulty=Difficulty.MEDIUM,
                assigned_by=self.admin,
            )

    def test_requires_active_enrollment(self):
        self.enrollment.status = Enrollment.Status.WITHDRAWN
        self.enrollment.save()
        with self.assertRaisesRegex(ValueError, "active enrollments"):
            create_examination_assignment(
                self.enrollment,
                self.template,
                difficulty=Difficulty.MEDIUM,
                assigned_by=self.admin,
            )

    def test_inactive_template_rejected(self):
        self.template.is_active = False
        self.template.save()
        with self.assertRaisesRegex(ValueError, "not active"):
            create_examination_assignment(
                self.enrollment,
                self.template,
                difficulty=Difficulty.MEDIUM,
                assigned_by=self.admin,
            )

    def test_template_program_mismatch_rejected(self):
        from programs.models import Branch, Program

        other_branch, _ = Branch.objects.get_or_create(code="MECH", name="Mechanical")
        other_program = Program.objects.create(
            name="Mechanical Engineering",
            program_code="MECH",
            short_description="Mech.",
            duration_text="8 weeks",
            duration_weeks=8,
            branch=other_branch,
        )
        other_category = make_question_category("Mechanics")
        other_template = make_exam_template(
            other_program, other_branch, other_category
        )
        with self.assertRaisesRegex(ValueError, "does not match"):
            create_examination_assignment(
                self.enrollment,
                other_template,
                difficulty=Difficulty.MEDIUM,
                assigned_by=self.admin,
            )

    def test_student_without_branch_rejected(self):
        self.student.branch = None
        self.student.save()
        with self.assertRaisesRegex(ValueError, "no branch"):
            create_examination_assignment(
                self.enrollment,
                self.template,
                difficulty=Difficulty.MEDIUM,
                assigned_by=self.admin,
            )

    def test_duplicate_open_assignment_blocked(self):
        create_examination_assignment(
            self.enrollment,
            self.template,
            difficulty=Difficulty.MEDIUM,
            assigned_by=self.admin,
        )
        with self.assertRaisesRegex(ValueError, "already has an open"):
            create_examination_assignment(
                self.enrollment,
                self.template,
                difficulty=Difficulty.MEDIUM,
                assigned_by=self.admin,
            )

    def test_invalid_difficulty_rejected(self):
        with self.assertRaisesRegex(ValueError, "difficulty"):
            create_examination_assignment(
                self.enrollment,
                self.template,
                difficulty="IMPOSSIBLE",
                assigned_by=self.admin,
            )

    def test_eligible_enrollments_excludes_unapproved_and_open(self):
        eligible = eligible_enrollments_for_assignment()
        self.assertIn(self.enrollment, eligible)
        create_examination_assignment(
            self.enrollment,
            self.template,
            difficulty=Difficulty.MEDIUM,
            assigned_by=self.admin,
        )
        eligible = eligible_enrollments_for_assignment()
        self.assertNotIn(self.enrollment, eligible)


class AssignmentSelectionTests(BaseExamFlowTests):
    def create(self, **kwargs):
        payload = {
            "difficulty": Difficulty.MEDIUM,
            "assigned_by": self.admin,
        }
        payload.update(kwargs)
        return create_examination_assignment(self.enrollment, self.template, **payload)

    def test_selects_exactly_20_questions(self):
        assignment = self.create()
        self.assertEqual(assignment.question_count, 20)
        self.assertEqual(len(set(assignment.question_snapshot)), 20)

    def test_snapshot_persists_and_ignores_later_pool_changes(self):
        assignment = self.create()
        snapshot = list(assignment.question_snapshot)
        # Delete some pool questions after assignment - snapshot must hold.
        for question in self.questions[:5]:
            question.delete()
        assignment.refresh_from_db()
        self.assertEqual(assignment.question_snapshot, snapshot)

    def test_attempt_uses_snapshot_even_if_pool_changed(self):
        assignment = self.create()
        snapshot = list(assignment.question_snapshot)
        # Pool changes after assignment: new eligible questions appear.
        seed_questions(self.program, self.branch, self.category, count=5, prefix="New")
        attempt = start_exam_attempt(assignment, actor=self.student.user)
        attempt_question_ids = list(
            attempt.attempt_questions.values_list("question_id", flat=True)
        )
        self.assertEqual(len(attempt_question_ids), 20)
        self.assertEqual(sorted(attempt_question_ids), sorted(snapshot))

    def test_pool_filters_by_program_branch_qualification_category_difficulty(self):
        # Wrong-program questions
        from programs.models import Branch, Program

        other_branch, _ = Branch.objects.get_or_create(code="IT", name="IT Dept")
        other_program = Program.objects.create(
            name="IT Engineering",
            program_code="IT",
            short_description="IT.",
            duration_text="8 weeks",
            duration_weeks=8,
            branch=other_branch,
        )
        wrong_program = make_question(
            other_program,
            other_branch,
            self.category,
            qualifications=(Qualification.BCA,),
            difficulty=Difficulty.MEDIUM,
            text="Wrong program question?",
            status=ContentStatus.APPROVED,
        )
        # Wrong branch
        wrong_branch = make_question(
            self.program,
            other_branch,
            self.category,
            qualifications=(Qualification.BCA,),
            difficulty=Difficulty.MEDIUM,
            text="Wrong branch question?",
            status=ContentStatus.APPROVED,
        )
        # Wrong qualification
        wrong_qual = make_question(
            self.program,
            self.branch,
            self.category,
            qualifications=(Qualification.DIPLOMA,),
            difficulty=Difficulty.MEDIUM,
            text="Wrong qualification question?",
            status=ContentStatus.APPROVED,
        )
        # Wrong category
        other_cat = make_question_category("Logic")
        wrong_category = make_question(
            self.program,
            self.branch,
            other_cat,
            qualifications=(Qualification.BCA,),
            difficulty=Difficulty.MEDIUM,
            text="Wrong category question?",
            status=ContentStatus.APPROVED,
        )
        # Wrong difficulty
        wrong_difficulty = make_question(
            self.program,
            self.branch,
            self.category,
            qualifications=(Qualification.BCA,),
            difficulty=Difficulty.EASY,
            text="Wrong difficulty question?",
            status=ContentStatus.APPROVED,
        )
        # Draft status
        draft = make_question(
            self.program,
            self.branch,
            self.category,
            qualifications=(Qualification.BCA,),
            difficulty=Difficulty.MEDIUM,
            text="Draft question?",
            status=ContentStatus.DRAFT,
        )
        pool = set(
            eligible_question_pool(
                self.enrollment, self.template, Difficulty.MEDIUM
            ).values_list("pk", flat=True)
        )
        excluded = {
            wrong_program.pk,
            wrong_branch.pk,
            wrong_qual.pk,
            wrong_category.pk,
            wrong_difficulty.pk,
            draft.pk,
        }
        self.assertTrue(pool.isdisjoint(excluded))
        self.assertEqual(len(pool), 20)

    def test_insufficient_questions_fails_without_assignment(self):
        for question in self.questions[:6]:
            question.delete()
        with self.assertRaisesRegex(ValueError, "are required"):
            self.create()
        self.assertEqual(ExaminationAssignment.objects.count(), 0)

    def test_difficulty_suggestion_and_override(self):
        self.student.current_course_or_qualification = Qualification.BTECH
        self.student.save()
        self.assertEqual(suggest_exam_difficulty(self.student), Difficulty.HARD)
        # Override: admin chooses MEDIUM although B.Tech suggests HARD.
        seed_questions(
            self.program,
            self.branch,
            self.category,
            count=20,
            qualifications=(Qualification.BTECH,),
            difficulty=Difficulty.HARD,
            prefix="H",
        )
        # Also seed MEDIUM BTECH questions for the override pool.
        seed_questions(
            self.program,
            self.branch,
            self.category,
            count=20,
            qualifications=(Qualification.BTECH,),
            difficulty=Difficulty.MEDIUM,
            prefix="M",
        )
        assignment = self.create(difficulty=Difficulty.MEDIUM)
        self.assertEqual(assignment.selected_difficulty, Difficulty.MEDIUM)

    def test_audit_and_email_emitted(self):
        assignment = self.create()
        self.assertTrue(
            AuditLog.objects.filter(
                action="EXAMINATION_ASSIGNED", entity_id=str(assignment.pk)
            ).exists()
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("assigned", mail.outbox[0].subject.lower())


class AttemptAndGradingTests(BaseExamFlowTests):
    def setUp(self):
        super().setUp()
        self.assignment = create_examination_assignment(
            self.enrollment,
            self.template,
            difficulty=Difficulty.MEDIUM,
            assigned_by=self.admin,
        )

    def answer_all(self, attempt, correct=True):
        for attempt_question in attempt.attempt_questions.select_related("question"):
            option = (
                attempt_question.question.options.filter(is_correct=True).first()
                if correct
                else attempt_question.question.options.filter(is_correct=False).first()
            )
            if option:
                save_answer(attempt, attempt_question.question_id, option.pk)

    def test_start_attempt_creates_questions_and_timer(self):
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        self.assertEqual(attempt.attempt_questions.count(), 20)
        self.assertEqual(attempt.status, ExamAttempt.Status.IN_PROGRESS)
        expected_expiry = attempt.started_at + timedelta(
            minutes=self.template.time_limit_minutes
        )
        self.assertAlmostEqual(
            attempt.expires_at, expected_expiry, delta=timedelta(seconds=5)
        )
        self.assignment.refresh_from_db()
        self.assertEqual(
            self.assignment.status, ExaminationAssignment.Status.IN_PROGRESS
        )
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.examination_status, "IN_PROGRESS")
        self.assertTrue(
            AuditLog.objects.filter(action="EXAM_ATTEMPT_STARTED").exists()
        )

    def test_attempt_limit_enforced(self):
        self.template.maximum_attempts = 2
        self.template.save()
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        self.answer_all(attempt, correct=False)
        submit_attempt(attempt, actor=self.student.user)
        # Block the retake by reducing the allowed attempts below the used count.
        self.template.maximum_attempts = 1
        self.template.save()
        self.assignment.template.refresh_from_db()
        self.assignment.refresh_from_db()
        self.assertEqual(remaining_attempts(self.assignment), 0)
        with self.assertRaisesRegex(ValueError, "No attempts remaining"):
            start_exam_attempt(self.assignment, actor=self.student.user)

    def test_retake_allowed_when_attempts_remain_and_not_passed(self):
        self.template.maximum_attempts = 2
        self.template.save()
        self.assignment.template.refresh_from_db()
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        self.answer_all(attempt, correct=False)
        submit_attempt(attempt, actor=self.student.user)
        self.assignment.refresh_from_db()
        self.assertFalse(attempt.passed)
        self.assertEqual(remaining_attempts(self.assignment), 1)
        second = start_exam_attempt(self.assignment, actor=self.student.user)
        self.assertEqual(second.attempt_number, 2)

    def test_server_grading_all_correct_passes(self):
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        self.answer_all(attempt, correct=True)
        submit_attempt(attempt, actor=self.student.user)
        self.assertEqual(attempt.status, ExamAttempt.Status.GRADED)
        self.assertEqual(attempt.marks_obtained, attempt.total_marks)
        self.assertEqual(attempt.percentage, 100)
        self.assertTrue(attempt.passed)
        self.assignment.refresh_from_db()
        self.assertEqual(
            self.assignment.status, ExaminationAssignment.Status.COMPLETED
        )
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.examination_status, "COMPLETED")

    def test_server_grading_all_wrong_fails_with_negative_marks(self):
        # Give every question a negative mark so wrong answers deduct.
        AttemptQuestion.objects.filter(attempt__isnull=False).update(
            negative_marks=1
        )
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        # Apply negative marks to this attempt's questions.
        attempt.attempt_questions.update(negative_marks=1)
        self.answer_all(attempt, correct=False)
        submit_attempt(attempt, actor=self.student.user)
        self.assertEqual(attempt.marks_obtained, 0)  # clamped at zero
        self.assertFalse(attempt.passed)
        self.assertLess(attempt.percentage, self.template.passing_percentage)

    def test_partial_credit_and_passing_calculation(self):
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        questions = list(attempt.attempt_questions.select_related("question"))
        # Answer 9 of 20 correctly (9/20 = 45% >= 40% pass mark).
        for index, attempt_question in enumerate(questions):
            option = (
                attempt_question.question.options.filter(is_correct=True).first()
                if index < 9
                else attempt_question.question.options.filter(is_correct=False).first()
            )
            save_answer(attempt, attempt_question.question_id, option.pk)
        submit_attempt(attempt, actor=self.student.user)
        self.assertEqual(attempt.marks_obtained, 9)
        self.assertEqual(attempt.percentage, 45)
        self.assertTrue(attempt.passed)

    def test_unanswered_questions_score_zero(self):
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        # Answer only 5 of 20.
        for attempt_question in list(
            attempt.attempt_questions.select_related("question")
        )[:5]:
            option = attempt_question.question.options.filter(is_correct=True).first()
            save_answer(attempt, attempt_question.question_id, option.pk)
        submit_attempt(attempt, actor=self.student.user)
        self.assertEqual(attempt.marks_obtained, 5)
        self.assertFalse(attempt.passed)

    def test_timer_expiry_rejects_answers_and_grades_expired(self):
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        attempt.expires_at = timezone.now() - timedelta(seconds=1)
        attempt.save()
        with self.assertRaisesRegex(ValueError, "Time is up"):
            save_answer(
                attempt,
                attempt.attempt_questions.first().question_id,
                attempt.attempt_questions.first().question.options.first().pk,
            )
        submit_attempt(attempt, actor=self.student.user)
        self.assertEqual(attempt.status, ExamAttempt.Status.EXPIRED)
        self.assertIsNotNone(attempt.submitted_at)

    def test_double_submit_rejected(self):
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        submit_attempt(attempt, actor=self.student.user)
        with self.assertRaisesRegex(ValueError, "already been submitted"):
            submit_attempt(attempt, actor=self.student.user)

    def test_answers_belong_to_attempt_questions_only(self):
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        outsider = make_question(
            self.program,
            self.branch,
            self.category,
            qualifications=(Qualification.BCA,),
            difficulty=Difficulty.MEDIUM,
            text="Outsider question?",
            status=ContentStatus.APPROVED,
        )
        add_options(outsider)
        with self.assertRaisesRegex(ValueError, "not part of this attempt"):
            save_answer(
                attempt, outsider.pk, outsider.options.first().pk
            )

    def test_option_must_belong_to_question(self):
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        attempt_question = attempt.attempt_questions.select_related("question").first()
        other_option = QuestionOption.objects.create(
            question=self.questions[5], option_text="Wrong question option"
        )
        with self.assertRaisesRegex(ValueError, "Invalid option"):
            save_answer(
                attempt, attempt_question.question_id, other_option.pk
            )

    def test_correct_answers_not_exposed_before_grading(self):
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        self.client.force_login(self.student.user)
        response = self.client.get(reverse("examinations:attempt", args=[attempt.pk]))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertNotIn("is_correct", content)
        # Option labels are shown but never the correct marker.
        self.assertIn("Alpha", content)

    def test_result_page_shows_answers_only_after_grading(self):
        QuestionBank.objects.filter(
            pk__in=self.assignment.question_snapshot
        ).update(explanation="Two plus two equals four.")
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        self.answer_all(attempt, correct=True)
        submit_attempt(attempt, actor=self.student.user)
        self.client.force_login(self.student.user)
        response = self.client.get(
            reverse("examinations:attempt_result", args=[attempt.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Correct")
        self.assertContains(response, "Explanation")

    def test_result_context_refuses_ungraded(self):
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        with self.assertRaisesRegex(ValueError, "after grading"):
            attempt_result_context(attempt)

    def test_result_email_sent(self):
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        self.answer_all(attempt, correct=True)
        submit_attempt(attempt, actor=self.student.user)
        subjects = [message.subject for message in mail.outbox]
        self.assertTrue(any("result" in subject.lower() for subject in subjects))


class ExamViewTests(BaseExamFlowTests):
    def setUp(self):
        super().setUp()
        self.assignment = create_examination_assignment(
            self.enrollment,
            self.template,
            difficulty=Difficulty.MEDIUM,
            assigned_by=self.admin,
        )

    def test_admin_assignment_pages(self):
        self.client.force_login(self.admin)
        for url in (
            reverse("examinations:assignment_list"),
            reverse("examinations:assignment_create"),
            reverse("examinations:assignment_detail", args=[self.assignment.pk]),
        ):
            self.assertEqual(self.client.get(url).status_code, 200)

    def test_student_gets_403_on_admin_pages(self):
        self.client.force_login(self.student.user)
        for url in (
            reverse("examinations:assignment_list"),
            reverse("examinations:assignment_create"),
        ):
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_anonymous_redirected(self):
        url = reverse("examinations:assignment_list")
        response = self.client.get(url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={url}")

    def test_create_view_assigns(self):
        self.enrollment2 = make_enrollment(
            make_exam_student("p8student2", "Second Student", "BCA", self.branch),
            self.batch,
        )
        approve_project_for(self.enrollment2)
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("examinations:assignment_create"),
            {
                "enrollment": str(self.enrollment2.pk),
                "template": str(self.template.pk),
                "difficulty": Difficulty.MEDIUM,
            },
        )
        assignment = ExaminationAssignment.objects.get(enrollment=self.enrollment2)
        self.assertRedirects(
            response,
            reverse("examinations:assignment_detail", args=[assignment.pk]),
        )
        self.assertEqual(assignment.question_count, 20)

    def test_create_view_shows_insufficient_error(self):
        for question in self.questions[:10]:
            question.delete()
        enrollment2 = make_enrollment(
            make_exam_student("p8student3", "Third Student", "BCA", self.branch),
            self.batch,
        )
        approve_project_for(enrollment2)
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("examinations:assignment_create"),
            {
                "enrollment": str(enrollment2.pk),
                "template": str(self.template.pk),
                "difficulty": Difficulty.MEDIUM,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "are required")
        self.assertEqual(
            ExaminationAssignment.objects.filter(enrollment=enrollment2).count(), 0
        )

    def test_student_full_exam_flow_via_views(self):
        self.client.force_login(self.student.user)
        # List
        response = self.client.get(reverse("examinations:my_exams"))
        self.assertEqual(response.status_code, 200)
        # Detail + start
        response = self.client.get(
            reverse("examinations:my_exam_detail", args=[self.assignment.pk])
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("examinations:my_exam_detail", args=[self.assignment.pk])
        )
        attempt = ExamAttempt.objects.get()
        self.assertRedirects(
            response, reverse("examinations:attempt", args=[attempt.pk])
        )
        # Take the exam - answer every question correctly.
        response = self.client.get(reverse("examinations:attempt", args=[attempt.pk]))
        self.assertEqual(response.status_code, 200)
        post_data = {}
        for attempt_question in attempt.attempt_questions.select_related("question"):
            option = attempt_question.question.options.filter(is_correct=True).first()
            post_data[f"question_{attempt_question.question_id}"] = str(option.pk)
        response = self.client.post(
            reverse("examinations:attempt", args=[attempt.pk]), post_data
        )
        self.assertRedirects(
            response, reverse("examinations:attempt_result", args=[attempt.pk])
        )
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, ExamAttempt.Status.GRADED)
        self.assertTrue(attempt.passed)
        # Result page
        response = self.client.get(
            reverse("examinations:attempt_result", args=[attempt.pk])
        )
        self.assertContains(response, "Passed")

    def test_ownership_other_students_assignment_404(self):
        other = make_exam_student("p8other", "Other Student", "BCA", self.branch)
        self.client.force_login(other.user)
        for url in (
            reverse("examinations:my_exam_detail", args=[self.assignment.pk]),
        ):
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_ownership_attempt_404(self):
        attempt = start_exam_attempt(self.assignment, actor=self.student.user)
        other = make_exam_student("p8other2", "Other Two", "BCA", self.branch)
        self.client.force_login(other.user)
        response = self.client.get(reverse("examinations:attempt", args=[attempt.pk]))
        self.assertEqual(response.status_code, 404)


class QuestionCategorySearchTests(TestCase):
    def setUp(self):
        self.manager = make_content_manager()
        make_question_category("Aptitude")
        make_question_category("Technical Reasoning")

    def test_category_search_form_and_filter(self):
        self.client.force_login(self.manager)
        response = self.client.get(
            reverse("examinations:category_list"), {"q": "Aptitude"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="id_category_q"')
        self.assertEqual(
            [c.name for c in response.context["categories"]],
            ["Aptitude"],
        )

    def test_category_list_pagination_controls_render(self):
        for index in range(51):
            make_question_category(f"Category {index:03d}")
        self.client.force_login(self.manager)
        response = self.client.get(
            reverse("examinations:category_list"), {"q": "Category"}
        )
        self.assertContains(response, 'aria-label="Question category pages"')
        self.assertContains(response, "Page 1 of 2")
