"""Phase 6: project template creation, qualification/difficulty rules,
content lifecycle, filtering, archive behaviour and manager access.
Phase 7: project allocation (random eligible selection, difficulty
suggestion/override, no-match handling), versioned submissions, file
validation, ownership, review workflow and late detection."""
import shutil
import tempfile

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from campaigns.tests import make_batch, make_campaign, make_program, make_user
from enrollments.models import Enrollment
from programs.qualifications import Difficulty, Qualification
from students.models import StudentProfile

from .models import (
    ContentStatus,
    ProjectAllocation,
    ProjectCategory,
    ProjectSubmission,
    ProjectTemplate,
)
from .services import (
    activate_project,
    allocate_project,
    approve_project,
    approve_submission,
    archive_project,
    create_project_template,
    deactivate_project,
    eligible_project_pool,
    reject_project,
    reject_submission,
    request_revision,
    revert_project,
    start_submission_review,
    submit_project,
    submit_project_submission,
    suggest_allocation_difficulty,
)

UserModel = get_user_model()

MEDIA_ROOT = tempfile.mkdtemp(prefix="codeaxis-p7-media-")


def make_content_manager(username="contentmgr"):
    return make_user(username, UserModel.Role.ACADEMIC_CONTENT_MANAGER)


def make_category(name="Web Development"):
    return ProjectCategory.objects.create(name=name)


def make_project(program, branch, category, **overrides):
    payload = {
        "title": "Build a portfolio site",
        "project_code": "PORT-01",
        "program": program,
        "branch": branch,
        "category": category,
        "applicable_qualifications": [Qualification.BCA],
        "difficulty": "",
        "description": "Create a responsive portfolio website.",
        "created_by": None,
    }
    payload.update(overrides)
    return create_project_template(**payload)


class BaseProjectTests(TestCase):
    def setUp(self):
        self.campaign = make_campaign(is_published=True)
        self.program = make_program()
        self.batch = make_batch(self.campaign, self.program)
        self.branch = self.program.branch
        self.category = make_category()
        self.manager = make_content_manager()
        self.superadmin = make_user("p6super", UserModel.Role.SUPER_ADMINISTRATOR)


class ContentManagerAccessTests(TestCase):
    def setUp(self):
        self.url = reverse("projects:list")
        self.manager = make_content_manager()

    def test_content_manager_can_open_list(self):
        self.client.force_login(self.manager)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_super_admin_can_open_list(self):
        self.client.force_login(make_user("p6super", UserModel.Role.SUPER_ADMINISTRATOR))
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_student_gets_403(self):
        from enrollments.tests import make_student

        student = make_student("p6student")
        self.client.force_login(student.user)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_offer_manager_gets_403(self):
        self.client.force_login(make_user("p6offmgr", UserModel.Role.INTERNSHIP_OFFER_MANAGER))
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(self.url)
        self.assertRedirects(
            response, f"{reverse('accounts:login')}?next={self.url}"
        )

    def test_report_viewer_gets_403(self):
        self.client.force_login(make_user("p6reporter", UserModel.Role.REPORTING_AUDIT_VIEWER))
        self.assertEqual(self.client.get(self.url).status_code, 403)


class ProjectCreationTests(BaseProjectTests):
    def test_create_defaults_to_draft_with_uppercased_code(self):
        project = make_project(
            self.program, self.branch, self.category, project_code="port-02"
        )
        self.assertEqual(project.content_status, ContentStatus.DRAFT)
        self.assertEqual(project.project_code, "PORT-02")
        self.assertEqual(project.difficulty, Difficulty.MEDIUM)  # BCA mapping
        self.assertTrue(
            AuditLog.objects.filter(
                action="PROJECT_CREATED", entity_id=str(project.pk)
            ).exists()
        )

    def test_create_via_view(self):
        self.client.force_login(self.manager)
        url = reverse("projects:create")
        response = self.client.post(
            url,
            {
                "title": "API service",
                "project_code": "API-01",
                "program": str(self.program.pk),
                "branch": str(self.branch.pk),
                "category": str(self.category.pk),
                "applicable_qualifications": ["DIPLOMA"],
                "difficulty": "",
                "description": "Build a REST API.",
                "objectives": "",
                "requirements": "",
                "expected_output": "",
                "submission_instructions": "",
                "suggested_duration_days": 10,
                "allowed_file_types": "pdf,zip",
                "maximum_file_size": 10,
                "maximum_marks": 100,
                "passing_marks": 50,
            },
        )
        project = ProjectTemplate.objects.get(project_code="API-01")
        self.assertRedirects(response, reverse("projects:detail", args=[project.pk]))
        self.assertEqual(project.difficulty, Difficulty.EASY)  # DIPLOMA mapping
        self.assertEqual(project.created_by, self.manager)

    def test_passing_marks_cannot_exceed_maximum(self):
        with self.assertRaises(ValidationError):
            make_project(
                self.program,
                self.branch,
                self.category,
                project_code="BAD-01",
                maximum_marks=50,
                passing_marks=80,
            )

    def test_duplicate_project_code_rejected(self):
        make_project(self.program, self.branch, self.category)
        with self.assertRaises(ValidationError):
            make_project(
                self.program, self.branch, self.category, title="Second project"
            )


class QualificationDifficultyTests(BaseProjectTests):
    def difficulty_for(self, qualifications, difficulty=""):
        project = make_project(
            self.program,
            self.branch,
            self.category,
            project_code=f"QD-{ProjectTemplate.objects.count() + 1:03d}",
            applicable_qualifications=qualifications,
            difficulty=difficulty,
        )
        return project.difficulty

    def test_single_qualification_suggests_mapped_difficulty(self):
        self.assertEqual(
            self.difficulty_for([Qualification.DIPLOMA]), Difficulty.EASY
        )
        self.assertEqual(self.difficulty_for([Qualification.BCA]), Difficulty.MEDIUM)
        self.assertEqual(
            self.difficulty_for([Qualification.BTECH]), Difficulty.HARD
        )
        self.assertEqual(
            self.difficulty_for([Qualification.OTHER]), Difficulty.MEDIUM
        )

    def test_single_qualification_may_override_suggestion(self):
        self.assertEqual(
            self.difficulty_for([Qualification.BCA], Difficulty.HARD),
            Difficulty.HARD,
        )

    def test_multiple_qualifications_require_explicit_difficulty(self):
        with self.assertRaisesRegex(ValidationError, "explicitly"):
            make_project(
                self.program,
                self.branch,
                self.category,
                project_code="MULTI-1",
                applicable_qualifications=[Qualification.DIPLOMA, Qualification.BCA],
                difficulty="",
            )

    def test_multiple_qualifications_with_explicit_difficulty_ok(self):
        project = make_project(
            self.program,
            self.branch,
            self.category,
            project_code="MULTI-2",
            applicable_qualifications=[
                Qualification.DIPLOMA,
                Qualification.BTECH,
                Qualification.OTHER,
            ],
            difficulty=Difficulty.HARD,
        )
        self.assertEqual(project.difficulty, Difficulty.HARD)
        self.assertEqual(len(project.applicable_qualifications), 3)

    def test_all_qualifications_treated_as_multiple(self):
        with self.assertRaisesRegex(ValidationError, "explicitly"):
            make_project(
                self.program,
                self.branch,
                self.category,
                project_code="ALL-1",
                applicable_qualifications=[c for c, _ in Qualification.CHOICES],
                difficulty="",
            )

    def test_empty_qualifications_rejected(self):
        with self.assertRaisesRegex(ValidationError, "qualification"):
            make_project(
                self.program,
                self.branch,
                self.category,
                project_code="EMPTY-1",
                applicable_qualifications=[],
            )

    def test_invalid_qualification_rejected(self):
        with self.assertRaisesRegex(ValidationError, "not a valid qualification"):
            make_project(
                self.program,
                self.branch,
                self.category,
                project_code="BADQUAL",
                applicable_qualifications=["PHD"],
            )

    def test_form_all_qualifications_expands_and_requires_difficulty(self):
        self.client.force_login(self.manager)
        payload = {
            "title": "All-qual project",
            "project_code": "ALLFORM",
            "program": str(self.program.pk),
            "branch": str(self.branch.pk),
            "category": str(self.category.pk),
            "applicable_qualifications": ["BCA"],
            "all_qualifications": "on",
            "difficulty": "",
            "description": "Applies to everyone.",
            "suggested_duration_days": 7,
            "allowed_file_types": "pdf",
            "maximum_file_size": 5,
            "maximum_marks": 100,
            "passing_marks": 40,
        }
        response = self.client.post(reverse("projects:create"), payload)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "explicitly")
        self.assertFalse(ProjectTemplate.objects.filter(project_code="ALLFORM").exists())

        payload["difficulty"] = Difficulty.MEDIUM
        response = self.client.post(reverse("projects:create"), payload)
        project = ProjectTemplate.objects.get(project_code="ALLFORM")
        self.assertRedirects(response, reverse("projects:detail", args=[project.pk]))
        self.assertEqual(len(project.applicable_qualifications), 4)

    def test_form_requires_at_least_one_qualification(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("projects:create"),
            {
                "title": "No qual",
                "project_code": "NOQUAL",
                "program": str(self.program.pk),
                "branch": str(self.branch.pk),
                "category": str(self.category.pk),
                "difficulty": "",
                "description": "Missing qualifications.",
                "suggested_duration_days": 7,
                "allowed_file_types": "pdf",
                "maximum_file_size": 5,
                "maximum_marks": 100,
                "passing_marks": 40,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(ProjectTemplate.objects.filter(project_code="NOQUAL").exists())


class ContentLifecycleTests(BaseProjectTests):
    def setUp(self):
        super().setUp()
        self.project = make_project(self.program, self.branch, self.category)

    def test_full_happy_path_to_active(self):
        submit_project(self.project, actor=self.manager)
        self.assertEqual(self.project.content_status, ContentStatus.UNDER_REVIEW)
        approve_project(self.project, actor=self.manager)
        self.assertEqual(self.project.content_status, ContentStatus.APPROVED)
        self.assertEqual(self.project.approved_by, self.manager)
        activate_project(self.project, actor=self.manager)
        self.assertEqual(self.project.content_status, ContentStatus.ACTIVE)
        deactivate_project(self.project, actor=self.manager)
        self.assertEqual(self.project.content_status, ContentStatus.INACTIVE)
        activate_project(self.project, actor=self.manager)
        self.assertEqual(self.project.content_status, ContentStatus.ACTIVE)

    def test_every_transition_is_audited(self):
        submit_project(self.project, actor=self.manager)
        approve_project(self.project, actor=self.manager)
        activate_project(self.project, actor=self.manager)
        for action in (
            "PROJECT_SUBMITTED",
            "PROJECT_APPROVED",
            "PROJECT_ACTIVATED",
        ):
            self.assertTrue(AuditLog.objects.filter(action=action).exists())

    def test_cannot_approve_from_draft(self):
        with self.assertRaisesRegex(ValueError, "cannot be approved"):
            approve_project(self.project, actor=self.manager)

    def test_cannot_activate_from_draft(self):
        with self.assertRaisesRegex(ValueError, "cannot be activated"):
            activate_project(self.project, actor=self.manager)

    def test_reject_returns_to_draft_with_reason(self):
        submit_project(self.project, actor=self.manager)
        reject_project(self.project, actor=self.manager, reason="Needs more detail")
        self.assertEqual(self.project.content_status, ContentStatus.DRAFT)
        log = AuditLog.objects.filter(action="PROJECT_REJECTED").first()
        self.assertIn("Needs more detail", log.description)

    def test_unknown_action_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unknown project content action"):
            from .services import transition_project

            transition_project(self.project, "publish", actor=self.manager)

    def test_action_view_approves(self):
        submit_project(self.project, actor=self.manager)
        self.client.force_login(self.manager)
        url = reverse("projects:action", args=[self.project.pk, "approve"])
        response = self.client.post(url)
        self.assertRedirects(
            response, reverse("projects:detail", args=[self.project.pk])
        )
        self.project.refresh_from_db()
        self.assertEqual(self.project.content_status, ContentStatus.APPROVED)

    def test_action_view_invalid_transition_shows_error(self):
        self.client.force_login(self.manager)
        url = reverse("projects:action", args=[self.project.pk, "approve"])
        response = self.client.post(url, follow=True)
        self.assertContains(response, "cannot be approved")
        self.project.refresh_from_db()
        self.assertEqual(self.project.content_status, ContentStatus.DRAFT)


class ArchiveBehaviorTests(BaseProjectTests):
    def setUp(self):
        super().setUp()
        self.project = make_project(self.program, self.branch, self.category)
        submit_project(self.project, actor=self.manager)
        approve_project(self.project, actor=self.manager)
        activate_project(self.project, actor=self.manager)

    def test_archive_from_active(self):
        archive_project(self.project, actor=self.manager)
        self.assertEqual(self.project.content_status, ContentStatus.ARCHIVED)
        self.assertTrue(
            AuditLog.objects.filter(action="PROJECT_ARCHIVED").exists()
        )

    def test_archived_project_cannot_be_submitted(self):
        archive_project(self.project, actor=self.manager)
        with self.assertRaisesRegex(ValueError, "cannot be submitted"):
            submit_project(self.project, actor=self.manager)

    def test_archived_project_cannot_be_activated(self):
        archive_project(self.project, actor=self.manager)
        with self.assertRaisesRegex(ValueError, "cannot be activated"):
            activate_project(self.project, actor=self.manager)

    def test_revert_archived_to_draft(self):
        archive_project(self.project, actor=self.manager)
        revert_project(self.project, actor=self.manager)
        self.assertEqual(self.project.content_status, ContentStatus.DRAFT)

    def test_draft_cannot_be_archived(self):
        fresh = make_project(
            self.program, self.branch, self.category, project_code="NOARCH"
        )
        with self.assertRaisesRegex(ValueError, "cannot be archived"):
            archive_project(fresh, actor=self.manager)


class ProgramBranchFilteringTests(BaseProjectTests):
    def setUp(self):
        super().setUp()
        from programs.models import Branch, Program

        self.other_branch, _ = Branch.objects.get_or_create(
            code="ECE", name="Electronics"
        )
        self.other_program = Program.objects.create(
            name="ECE Engineering",
            program_code="ECE",
            short_description="Other track.",
            duration_text="8 weeks",
            duration_weeks=8,
            branch=self.other_branch,
        )
        self.project_a = make_project(
            self.program, self.branch, self.category,
            project_code="FILT-A",
            applicable_qualifications=[Qualification.DIPLOMA],
            difficulty=Difficulty.EASY,
        )
        submit_project(self.project_a, actor=self.manager)
        approve_project(self.project_a, actor=self.manager)
        activate_project(self.project_a, actor=self.manager)
        self.project_b = make_project(
            self.other_program, self.other_branch, self.category,
            project_code="FILT-B",
            applicable_qualifications=[Qualification.BTECH, Qualification.BCA],
            difficulty=Difficulty.HARD,
        )

    def filter_list(self, **params):
        self.client.force_login(self.manager)
        return self.client.get(reverse("projects:list"), params)

    def test_filter_by_program(self):
        response = self.filter_list(program=str(self.other_program.pk))
        codes = [p.project_code for p in response.context["projects"]]
        self.assertIn("FILT-B", codes)
        self.assertNotIn("FILT-A", codes)

    def test_filter_by_branch(self):
        response = self.filter_list(branch=str(self.other_branch.pk))
        codes = [p.project_code for p in response.context["projects"]]
        self.assertEqual(codes, ["FILT-B"])

    def test_filter_by_qualification_uses_applicability(self):
        response = self.filter_list(qualification=Qualification.DIPLOMA)
        codes = [p.project_code for p in response.context["projects"]]
        self.assertIn("FILT-A", codes)
        self.assertNotIn("FILT-B", codes)

    def test_filter_by_difficulty(self):
        response = self.filter_list(difficulty=Difficulty.HARD)
        codes = [p.project_code for p in response.context["projects"]]
        self.assertEqual(codes, ["FILT-B"])

    def test_filter_by_status(self):
        response = self.filter_list(status=ContentStatus.ACTIVE)
        codes = [p.project_code for p in response.context["projects"]]
        self.assertIn("FILT-A", codes)
        self.assertNotIn("FILT-B", codes)

    def test_search_by_code(self):
        response = self.filter_list(q="FILT-A")
        codes = [p.project_code for p in response.context["projects"]]
        self.assertEqual(codes, ["FILT-A"])


class CategoryTests(BaseProjectTests):
    def test_category_create_view(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("projects:category_create"), {"name": "Data Science"}
        )
        self.assertRedirects(response, reverse("projects:category_list"))
        self.assertTrue(ProjectCategory.objects.filter(name="Data Science").exists())
        self.assertTrue(
            AuditLog.objects.filter(action="PROJECT_CATEGORY_CREATED").exists()
        )

    def test_duplicate_category_name_rejected(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("projects:category_create"), {"name": self.category.name}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            ProjectCategory.objects.filter(name=self.category.name).count(), 1
        )

    def test_category_slug_auto_generated(self):
        category = ProjectCategory.objects.create(name="Mobile Apps")
        self.assertEqual(category.slug, "mobile-apps")

    def test_inactive_category_excluded_from_project_form(self):
        self.category.is_active = False
        self.category.save()
        self.client.force_login(self.manager)
        response = self.client.get(reverse("projects:create"))
        categories = response.context["form"].fields["category"].queryset
        self.assertFalse(categories.filter(pk=self.category.pk).exists())


# --- Phase 7: allocation and submissions ------------------------------------


def make_student(username, full_name="Alloc Student", qualification="BCA", branch=None):
    user = UserModel.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password="S3cure!TestPassw0rd",
        role=UserModel.Role.STUDENT,
    )
    return StudentProfile.objects.create(
        user=user,
        full_name=full_name,
        current_course_or_qualification=qualification,
        college_name="Test College",
        status=StudentProfile.Status.ACTIVE,
        branch=branch,
    )


def make_enrollment(student, batch, number=None):
    number = number or f"ENR-{timezone.now().year}-{Enrollment.objects.count() + 1:05d}"
    return Enrollment.objects.create(
        student=student,
        batch=batch,
        enrollment_number=number,
        original_price_snapshot=0,
        final_price_snapshot=0,
        payment_status=Enrollment.PaymentStatus.NOT_REQUIRED,
        status=Enrollment.Status.ACTIVE,
    )


def make_template(program, branch, category, **overrides):
    payload = {
        "title": "Allocation test project",
        "project_code": f"ALLOC-{ProjectTemplate.objects.count() + 1:03d}",
        "program": program,
        "branch": branch,
        "category": category,
        "applicable_qualifications": [Qualification.BCA],
        "difficulty": "",
        "description": "A project used in allocation tests.",
        "suggested_duration_days": 7,
        "allowed_file_types": "pdf,zip",
        "maximum_file_size": 5,
        "maximum_marks": 100,
        "passing_marks": 40,
    }
    payload.update(overrides)
    template = ProjectTemplate(**payload)
    template.full_clean()
    template.save()
    return template


def approve_template(template):
    template.content_status = ContentStatus.APPROVED
    template.save(update_fields=["content_status", "updated_at"])
    return template


def make_pdf_upload(name="submission.pdf", size_kb=1):
    content = b"%PDF-1.4\n" + b"0" * (size_kb * 1024)
    return SimpleUploadedFile(name, content, content_type="application/pdf")


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class BaseAllocationTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.campaign = make_campaign(is_published=True)
        self.program = make_program()
        self.batch = make_batch(self.campaign, self.program)
        self.branch = self.program.branch
        self.category = make_category()
        self.admin = make_user("p7admin", UserModel.Role.ADMINISTRATOR)
        self.superadmin = make_user("p7super", UserModel.Role.SUPER_ADMINISTRATOR)
        self.student = make_student("p7student", "Alice Alloc", "BCA", self.branch)
        self.enrollment = make_enrollment(self.student, self.batch)
        self.template = approve_template(
            make_template(self.program, self.branch, self.category)
        )


class AllocationPermissionTests(BaseAllocationTests):
    def test_admin_can_open_list_and_create(self):
        self.client.force_login(self.admin)
        for url in (
            reverse("projects:allocation_list"),
            reverse("projects:allocation_create"),
        ):
            self.assertEqual(self.client.get(url).status_code, 200)

    def test_student_gets_403_on_admin_pages(self):
        self.client.force_login(self.student.user)
        for url in (
            reverse("projects:allocation_list"),
            reverse("projects:allocation_create"),
        ):
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_offer_manager_gets_403(self):
        manager = make_user("p7offmgr", UserModel.Role.INTERNSHIP_OFFER_MANAGER)
        self.client.force_login(manager)
        self.assertEqual(
            self.client.get(reverse("projects:allocation_list")).status_code, 403
        )

    def test_content_manager_gets_403_on_allocations(self):
        content = make_user("p7cmgr", UserModel.Role.ACADEMIC_CONTENT_MANAGER)
        self.client.force_login(content)
        self.assertEqual(
            self.client.get(reverse("projects:allocation_list")).status_code, 403
        )

    def test_anonymous_redirected_to_login(self):
        url = reverse("projects:allocation_list")
        response = self.client.get(url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={url}")


class AllocationSuggestionTests(BaseAllocationTests):
    def test_suggestion_mapping(self):
        for qualification, expected in (
            ("DIPLOMA", Difficulty.EASY),
            ("BCA", Difficulty.MEDIUM),
            ("BTECH", Difficulty.HARD),
            ("OTHER", Difficulty.MEDIUM),
        ):
            self.student.current_course_or_qualification = qualification
            self.assertEqual(suggest_allocation_difficulty(self.student), expected)

    def test_suggestion_in_create_form_context(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("projects:allocation_create"))
        self.assertContains(response, '"%d": "%s"' % (self.enrollment.pk, Difficulty.MEDIUM))


class AllocationSelectionTests(BaseAllocationTests):
    def test_allocate_picks_matching_template(self):
        easy_other = approve_template(
            make_template(
                self.program,
                self.branch,
                self.category,
                applicable_qualifications=[Qualification.DIPLOMA],
                difficulty=Difficulty.EASY,
            )
        )
        allocation = allocate_project(
            self.enrollment, difficulty=Difficulty.MEDIUM, allocated_by=self.admin
        )
        self.assertEqual(allocation.project_template, self.template)
        self.assertEqual(allocation.selected_difficulty, Difficulty.MEDIUM)
        self.assertEqual(allocation.status, ProjectAllocation.Status.ASSIGNED)
        self.assertNotEqual(allocation.project_template, easy_other)
        self.assertEqual(allocation.allocated_by, self.admin)

    def test_pool_filters_by_difficulty_and_qualification(self):
        hard = approve_template(
            make_template(
                self.program,
                self.branch,
                self.category,
                applicable_qualifications=[Qualification.BTECH],
                difficulty=Difficulty.HARD,
            )
        )
        pool = list(eligible_project_pool(self.enrollment, Difficulty.HARD))
        self.assertEqual(pool, [])
        self.student.current_course_or_qualification = Qualification.BTECH
        self.student.save()
        pool = list(eligible_project_pool(self.enrollment, Difficulty.HARD))
        self.assertEqual(pool, [hard])

    def test_administrator_override_difficulty(self):
        easy = approve_template(
            make_template(
                self.program,
                self.branch,
                self.category,
                applicable_qualifications=[Qualification.BCA],
                difficulty=Difficulty.EASY,
            )
        )
        allocation = allocate_project(
            self.enrollment, difficulty=Difficulty.EASY, allocated_by=self.admin
        )
        self.assertEqual(allocation.project_template, easy)
        self.assertEqual(allocation.selected_difficulty, Difficulty.EASY)

    def test_no_match_raises_and_creates_nothing(self):
        with self.assertRaisesRegex(ValueError, "No approved active project"):
            allocate_project(
                self.enrollment, difficulty=Difficulty.HARD, allocated_by=self.admin
            )
        self.assertEqual(ProjectAllocation.objects.count(), 0)

    def test_draft_or_inactive_templates_not_picked(self):
        self.template.content_status = ContentStatus.DRAFT
        self.template.save()
        with self.assertRaisesRegex(ValueError, "No approved active project"):
            allocate_project(
                self.enrollment, difficulty=Difficulty.MEDIUM, allocated_by=self.admin
            )

    def test_branch_mismatch_not_picked(self):
        from programs.models import Branch, Program

        other_branch, _ = Branch.objects.get_or_create(code="ECE", name="Electronics")
        other_program = Program.objects.create(
            name="ECE Engineering",
            program_code="ECE",
            short_description="ECE.",
            duration_text="8 weeks",
            duration_weeks=8,
            branch=other_branch,
        )
        approve_template(
            make_template(
                other_program, other_branch, self.category,
                applicable_qualifications=[Qualification.BCA],
            )
        )
        self.student.branch = other_branch
        self.student.save()
        with self.assertRaisesRegex(ValueError, "No approved active project"):
            allocate_project(
                self.enrollment, difficulty=Difficulty.MEDIUM, allocated_by=self.admin
            )

    def test_student_without_branch_fails_clearly(self):
        self.student.branch = None
        self.student.save()
        with self.assertRaisesRegex(ValueError, "no branch"):
            allocate_project(
                self.enrollment, difficulty=Difficulty.MEDIUM, allocated_by=self.admin
            )

    def test_invalid_difficulty_rejected(self):
        with self.assertRaisesRegex(ValueError, "difficulty"):
            allocate_project(
                self.enrollment, difficulty="EXTREME", allocated_by=self.admin
            )

    def test_duplicate_open_allocation_blocked(self):
        allocate_project(
            self.enrollment, difficulty=Difficulty.MEDIUM, allocated_by=self.admin
        )
        with self.assertRaisesRegex(ValueError, "already has an open"):
            allocate_project(
                self.enrollment, difficulty=Difficulty.MEDIUM, allocated_by=self.admin
            )

    def test_inactive_enrollment_blocked(self):
        self.enrollment.status = Enrollment.Status.WITHDRAWN
        self.enrollment.save()
        with self.assertRaisesRegex(ValueError, "active enrollments"):
            allocate_project(
                self.enrollment, difficulty=Difficulty.MEDIUM, allocated_by=self.admin
            )

    def test_persists_deadline_and_instructions(self):
        start = timezone.now()
        due = start + timedelta(days=14)
        allocation = allocate_project(
            self.enrollment,
            difficulty=Difficulty.MEDIUM,
            allocated_by=self.admin,
            start_date=start,
            due_date=due,
            special_instructions="Focus on responsive layout.",
        )
        self.assertEqual(allocation.due_date, due)
        self.assertEqual(allocation.special_instructions, "Focus on responsive layout.")

    def test_due_date_defaults_from_template_duration(self):
        allocation = allocate_project(
            self.enrollment, difficulty=Difficulty.MEDIUM, allocated_by=self.admin
        )
        expected = allocation.start_date + timedelta(
            days=self.template.suggested_duration_days
        )
        self.assertEqual(allocation.due_date, expected)

    def test_due_before_start_rejected(self):
        with self.assertRaisesRegex(ValueError, "due date"):
            allocate_project(
                self.enrollment,
                difficulty=Difficulty.MEDIUM,
                allocated_by=self.admin,
                start_date=timezone.now(),
                due_date=timezone.now() - timedelta(days=1),
            )

    def test_audit_and_email_emitted(self):
        allocation = allocate_project(
            self.enrollment, difficulty=Difficulty.MEDIUM, allocated_by=self.admin
        )
        self.assertTrue(
            AuditLog.objects.filter(
                action="PROJECT_ALLOCATED", entity_id=str(allocation.pk)
            ).exists()
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("allocated", mail.outbox[0].subject.lower())
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.project_status, "IN_PROGRESS")

    def test_random_selection_uses_pool(self):
        second = approve_template(
            make_template(
                self.program,
                self.branch,
                self.category,
                applicable_qualifications=[Qualification.BCA],
                difficulty=Difficulty.MEDIUM,
            )
        )
        allocation = allocate_project(
            self.enrollment, difficulty=Difficulty.MEDIUM, allocated_by=self.admin
        )
        self.assertIn(allocation.project_template, [self.template, second])


class AllocationViewTests(BaseAllocationTests):
    def test_create_view_allocates(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("projects:allocation_create"),
            {"enrollment": str(self.enrollment.pk), "difficulty": Difficulty.MEDIUM},
        )
        allocation = ProjectAllocation.objects.get()
        self.assertRedirects(
            response, reverse("projects:allocation_detail", args=[allocation.pk])
        )
        self.assertEqual(allocation.project_template, self.template)

    def test_create_view_shows_no_match_error(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("projects:allocation_create"),
            {"enrollment": str(self.enrollment.pk), "difficulty": Difficulty.HARD},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No approved active project")
        self.assertEqual(ProjectAllocation.objects.count(), 0)

    def test_create_view_requires_difficulty(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("projects:allocation_create"),
            {"enrollment": str(self.enrollment.pk), "difficulty": ""},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ProjectAllocation.objects.count(), 0)

    def test_list_filters_by_status_and_search(self):
        allocation = allocate_project(
            self.enrollment, difficulty=Difficulty.MEDIUM, allocated_by=self.admin
        )
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("projects:allocation_list"),
            {"status": ProjectAllocation.Status.ASSIGNED, "q": "Alice"},
        )
        self.assertEqual(list(response.context["allocations"]), [allocation])


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class SubmissionTests(BaseAllocationTests):
    def setUp(self):
        super().setUp()
        self.allocation = allocate_project(
            self.enrollment, difficulty=Difficulty.MEDIUM, allocated_by=self.admin
        )

    def test_submit_creates_version_one(self):
        submission = submit_project_submission(
            self.allocation, submission_file=make_pdf_upload()
        )
        self.assertEqual(submission.version_number, 1)
        self.assertEqual(submission.status, ProjectSubmission.Status.SUBMITTED)
        self.allocation.refresh_from_db()
        self.assertEqual(self.allocation.status, ProjectAllocation.Status.SUBMITTED)
        self.assertEqual(len(mail.outbox), 2)  # allocation + submission emails

    def test_file_extension_validated(self):
        with self.assertRaisesRegex(ValueError, "not allowed"):
            submit_project_submission(
                self.allocation,
                submission_file=SimpleUploadedFile(
                    "malware.exe", b"MZ", content_type="application/octet-stream"
                ),
            )
        self.assertEqual(ProjectSubmission.objects.count(), 0)

    def test_file_size_validated(self):
        big = SimpleUploadedFile(
            "big.pdf", b"0" * (6 * 1024 * 1024), content_type="application/pdf"
        )
        with self.assertRaisesRegex(ValueError, "too large"):
            submit_project_submission(self.allocation, submission_file=big)
        self.assertEqual(ProjectSubmission.objects.count(), 0)

    def test_second_submission_is_version_two(self):
        submit_project_submission(
            self.allocation, submission_file=make_pdf_upload()
        )
        request_revision(
            ProjectSubmission.objects.get(),
            actor=self.admin,
            feedback="Fix the navbar.",
            revision_deadline=timezone.now() + timedelta(days=3),
        )
        self.allocation.refresh_from_db()
        second = submit_project_submission(
            self.allocation, submission_file=make_pdf_upload(name="v2.pdf")
        )
        self.assertEqual(second.version_number, 2)
        self.assertEqual(second.status, ProjectSubmission.Status.RESUBMITTED)
        self.assertEqual(ProjectSubmission.objects.count(), 2)

    def test_ownership_student_cannot_open_others_allocation(self):
        other = make_student("p7other", "Bob Other", "BCA", self.branch)
        self.client.force_login(other.user)
        url = reverse("projects:my_project_detail", args=[self.allocation.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_owner_can_open_detail(self):
        self.client.force_login(self.student.user)
        url = reverse("projects:my_project_detail", args=[self.allocation.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.template.title)

    def test_student_submit_view(self):
        self.client.force_login(self.student.user)
        response = self.client.post(
            reverse("projects:my_project_submit", args=[self.allocation.pk]),
            {"submission_file": make_pdf_upload()},
        )
        self.assertRedirects(
            response,
            reverse("projects:my_project_detail", args=[self.allocation.pk]),
        )
        self.assertEqual(ProjectSubmission.objects.count(), 1)

    def test_student_submit_wrong_extension_via_view(self):
        self.client.force_login(self.student.user)
        response = self.client.post(
            reverse("projects:my_project_submit", args=[self.allocation.pk]),
            {
                "submission_file": SimpleUploadedFile(
                    "x.txt", b"hi", content_type="text/plain"
                )
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not allowed")
        self.assertEqual(ProjectSubmission.objects.count(), 0)

    def test_closed_allocation_rejects_submission(self):
        self.allocation.status = ProjectAllocation.Status.APPROVED
        self.allocation.save()
        with self.assertRaisesRegex(ValueError, "not accepting"):
            submit_project_submission(
                self.allocation, submission_file=make_pdf_upload()
            )

    def test_late_submission_detected(self):
        now = timezone.now()
        self.allocation.start_date = now - timedelta(days=10)
        self.allocation.due_date = now - timedelta(days=1)
        self.allocation.save()
        submission = submit_project_submission(
            self.allocation, submission_file=make_pdf_upload()
        )
        self.assertTrue(submission.is_late)

    def test_on_time_submission_not_late(self):
        submission = submit_project_submission(
            self.allocation, submission_file=make_pdf_upload()
        )
        self.assertFalse(submission.is_late)


class SubmissionReviewTests(BaseAllocationTests):
    def setUp(self):
        super().setUp()
        self.allocation = allocate_project(
            self.enrollment, difficulty=Difficulty.MEDIUM, allocated_by=self.admin
        )
        self.submission = submit_project_submission(
            self.allocation, submission_file=make_pdf_upload()
        )

    def test_approve_submission(self):
        approve_submission(
            self.submission, actor=self.admin, marks=85, feedback="Great work."
        )
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.status, ProjectSubmission.Status.APPROVED)
        self.assertEqual(self.submission.marks_awarded, 85)
        self.assertEqual(self.submission.reviewed_by, self.admin)
        self.allocation.refresh_from_db()
        self.assertEqual(self.allocation.status, ProjectAllocation.Status.APPROVED)
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.project_status, "APPROVED")
        self.assertTrue(
            AuditLog.objects.filter(action="SUBMISSION_APPROVED").exists()
        )
        subjects = [m.subject for m in mail.outbox]
        self.assertTrue(any("approved" in s.lower() for s in subjects))

    def test_marks_cannot_exceed_maximum(self):
        with self.assertRaisesRegex(ValueError, "cannot exceed"):
            approve_submission(self.submission, actor=self.admin, marks=101)

    def test_request_revision(self):
        deadline = timezone.now() + timedelta(days=5)
        request_revision(
            self.submission,
            actor=self.admin,
            feedback="Add unit tests.",
            revision_deadline=deadline,
        )
        self.submission.refresh_from_db()
        self.assertEqual(
            self.submission.status, ProjectSubmission.Status.REVISION_REQUESTED
        )
        self.assertEqual(self.submission.revision_deadline, deadline)
        self.allocation.refresh_from_db()
        self.assertEqual(
            self.allocation.status, ProjectAllocation.Status.REVISION_REQUESTED
        )
        self.assertEqual(self.allocation.due_date, deadline)

    def test_revision_requires_future_deadline(self):
        with self.assertRaisesRegex(ValueError, "future"):
            request_revision(
                self.submission,
                actor=self.admin,
                feedback="Fix it.",
                revision_deadline=timezone.now() - timedelta(days=1),
            )

    def test_revision_requires_feedback(self):
        with self.assertRaisesRegex(ValueError, "feedback"):
            request_revision(
                self.submission,
                actor=self.admin,
                feedback="  ",
                revision_deadline=timezone.now() + timedelta(days=2),
            )

    def test_reject_submission(self):
        reject_submission(
            self.submission, actor=self.admin, feedback="Does not meet the brief."
        )
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.status, ProjectSubmission.Status.REJECTED)
        self.allocation.refresh_from_db()
        self.assertEqual(self.allocation.status, ProjectAllocation.Status.REJECTED)
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.project_status, "REJECTED")
        self.assertTrue(
            AuditLog.objects.filter(action="SUBMISSION_REJECTED").exists()
        )

    def test_reject_requires_feedback(self):
        with self.assertRaisesRegex(ValueError, "feedback"):
            reject_submission(self.submission, actor=self.admin, feedback="")

    def test_start_review_then_approve(self):
        start_submission_review(self.submission, actor=self.admin)
        self.assertEqual(
            self.submission.status, ProjectSubmission.Status.UNDER_REVIEW
        )
        approve_submission(self.submission, actor=self.admin, marks=60)
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.status, ProjectSubmission.Status.APPROVED)

    def test_cannot_approve_already_rejected(self):
        reject_submission(
            self.submission, actor=self.admin, feedback="No."
        )
        with self.assertRaisesRegex(ValueError, "approved"):
            approve_submission(self.submission, actor=self.admin)

    def test_review_actions_via_views(self):
        self.client.force_login(self.admin)
        pk = self.submission.pk
        base = reverse("projects:allocation_detail", args=[self.allocation.pk])
        response = self.client.post(reverse("projects:submission_review", args=[pk]))
        self.assertRedirects(response, base)
        response = self.client.post(
            reverse("projects:submission_approve", args=[pk]),
            {"marks_awarded": "90", "reviewer_feedback": "Solid."},
        )
        self.assertRedirects(response, base)
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.status, ProjectSubmission.Status.APPROVED)
        self.assertEqual(self.submission.marks_awarded, 90)

    def test_review_action_requires_reviewer_role(self):
        self.client.force_login(self.student.user)
        response = self.client.post(
            reverse("projects:submission_approve", args=[self.submission.pk]),
            {"marks_awarded": "90"},
        )
        self.assertEqual(response.status_code, 403)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class ProtectedProjectFileTests(BaseAllocationTests):
    """Phase 14: submission and supporting files stream from protected
    endpoints with role + ownership checks."""

    def setUp(self):
        super().setUp()
        self.allocation = allocate_project(
            self.enrollment, difficulty=Difficulty.MEDIUM, allocated_by=self.admin
        )
        self.submission = submit_project_submission(
            self.allocation, submission_file=make_pdf_upload(name="work.pdf")
        )
        self.other_student = make_student("p7other", "Otto Other", "BCA", self.branch)
        self.content_manager = make_content_manager("p7supportcm")
        from django.core.files.base import ContentFile

        self.template.supporting_file.save(
            "guide.pdf", ContentFile(b"%PDF-1.4 supporting guide"), save=True
        )
        self.submission_url = reverse(
            "projects:submission_file", args=[self.submission.pk]
        )
        self.supporting_url = reverse(
            "projects:supporting_file", args=[self.template.pk]
        )

    def test_owner_student_downloads_submission(self):
        self.client.force_login(self.student.user)
        response = self.client.get(self.submission_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")

    def test_other_student_submission_404(self):
        self.client.force_login(self.other_student.user)
        self.assertEqual(self.client.get(self.submission_url).status_code, 404)

    def test_reviewer_admin_downloads_submission(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.submission_url).status_code, 200)

    def test_anonymous_submission_redirects_to_login(self):
        response = self.client.get(self.submission_url)
        self.assertRedirects(
            response, f"{reverse('accounts:login')}?next={self.submission_url}"
        )

    def test_supporting_file_allowed_for_content_manager_and_reviewer(self):
        for user in (self.content_manager, self.admin):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.supporting_url).status_code, 200)
                self.client.logout()

    def test_supporting_file_denied_for_students_and_other_roles(self):
        for user in (self.student.user,):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.supporting_url).status_code, 403)

    def test_detail_templates_link_protected_endpoints(self):
        self.client.force_login(self.admin)
        detail = self.client.get(
            reverse("projects:allocation_detail", args=[self.allocation.pk])
        )
        self.assertContains(detail, self.submission_url)
        self.assertNotContains(detail, self.submission.submission_file.url)
        self.client.force_login(self.student.user)
        mine = self.client.get(
            reverse("projects:my_project_detail", args=[self.allocation.pk])
        )
        self.assertContains(mine, self.submission_url)
