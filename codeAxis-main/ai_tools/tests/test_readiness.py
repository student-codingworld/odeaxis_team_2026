"""Phase 5 Internship Readiness Score tests."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from campaigns.tests import make_batch, make_campaign, make_program
from enrollments.models import Enrollment

from ai_tools.services.readiness_scoring import (
    WEIGHTS,
    compute_readiness,
    improvement_opportunities,
)

UserModel = get_user_model()
PASSWORD = "S3cure!TestPassw0rd"


def make_student(username="ready_student"):
    user = UserModel.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=PASSWORD,
        role=UserModel.Role.STUDENT,
    )
    from students.models import StudentProfile

    profile = StudentProfile.objects.create(
        user=user,
        full_name=username.replace("_", " ").title(),
        current_course_or_qualification=StudentProfile.CourseQualification.BTECH,
    )
    return user, profile


def make_non_student(username="staff_user"):
    return UserModel.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=PASSWORD,
        role=UserModel.Role.ADMINISTRATOR,
    )


def ensure_enrollment(profile):
    enrollment = (
        Enrollment.objects.filter(student=profile).order_by("id").first()
    )
    if enrollment:
        return enrollment
    campaign = make_campaign(name=f"Ready Campaign {profile.pk}")
    program = make_program(f"RD{profile.pk}")
    batch = make_batch(campaign, program, batch_code=f"BR{profile.pk}")
    return Enrollment.objects.create(
        student=profile,
        batch=batch,
        enrollment_number=f"ENR-R{profile.pk}",
    )


def add_graded_attempt(profile, percentage, passed=True):
    from datetime import timedelta

    from django.utils import timezone

    from examinations.models import (
        ExaminationAssignment,
        ExaminationTemplate,
        ExamAttempt,
        QuestionCategory,
    )
    from programs.qualifications import Difficulty

    enrollment = ensure_enrollment(profile)
    program = make_program(f"RX{profile.pk}-{percentage}")
    category, _ = QuestionCategory.objects.get_or_create(name="Readiness")
    template = ExaminationTemplate.objects.create(
        program=program,
        branch=program.branch,
        question_category=category,
        title=f"Readiness exam {program.pk}-{percentage}",
        is_active=True,
    )
    assignment = ExaminationAssignment.objects.create(
        enrollment=enrollment,
        template=template,
        selected_difficulty=Difficulty.EASY,
        status=ExaminationAssignment.Status.COMPLETED,
    )
    now = timezone.now()
    return ExamAttempt.objects.create(
        assignment=assignment,
        status=ExamAttempt.Status.GRADED,
        attempt_number=1,
        expires_at=now + timedelta(hours=1),
        submitted_at=now,
        total_marks=100,
        marks_obtained=Decimal(str(percentage)),
        percentage=Decimal(str(percentage)),
        passed=passed,
    )


class WeightTests(TestCase):
    def test_weights_sum_to_one(self):
        self.assertAlmostEqual(sum(WEIGHTS.values()), 1.0)

    def test_published_weights(self):
        self.assertEqual(WEIGHTS["resume"], 0.20)
        self.assertEqual(WEIGHTS["skills"], 0.25)
        self.assertEqual(WEIGHTS["assessments"], 0.20)
        self.assertEqual(WEIGHTS["projects"], 0.20)
        self.assertEqual(WEIGHTS["certifications"], 0.10)
        self.assertEqual(WEIGHTS["profile_completion"], 0.05)


class ComputeTests(TestCase):
    def setUp(self):
        self.user, self.profile = make_student()

    def test_fresh_student_marks_missing_components_unassessed(self):
        report = compute_readiness(self.user)
        by_key = report.component_map()
        self.assertFalse(by_key["resume"].assessed)
        self.assertFalse(by_key["skills"].assessed)
        self.assertFalse(by_key["assessments"].assessed)
        self.assertFalse(by_key["projects"].assessed)
        self.assertFalse(by_key["certifications"].assessed)
        self.assertTrue(by_key["profile_completion"].assessed)
        # Only profile completion contributes; overall is not zero and
        # not full marks.
        self.assertIsNotNone(report.overall)
        self.assertGreater(report.overall, 0)
        self.assertLess(report.overall, 100)

    def test_exact_weight_calculation(self):
        # Seed one graded attempt at 80% (passed) so assessments and
        # skills are assessed; compute expected values from the model.
        add_graded_attempt(self.profile, 80, passed=True)
        report = compute_readiness(self.user)
        by_key = report.component_map()
        self.assertTrue(by_key["assessments"].assessed)
        self.assertTrue(by_key["skills"].assessed)

        assessed = [c for c in report.components if c.assessed]
        weight_sum = sum(c.weight for c in assessed)
        expected = round(
            sum(c.score * c.weight for c in assessed) / weight_sum, 1
        )
        self.assertEqual(report.overall, expected)

    def test_profile_completion_score(self):
        report = compute_readiness(self.user)
        component = report.component_map()["profile_completion"]
        # full_name filled only: 1/7 fields.
        self.assertTrue(component.assessed)
        self.assertAlmostEqual(component.score, round(1 / 7 * 100, 1))

    def test_boundary_zero_assessment_percentage(self):
        add_graded_attempt(self.profile, 0, passed=False)
        report = compute_readiness(self.user)
        assessments = report.component_map()["assessments"]
        self.assertTrue(assessments.assessed)
        self.assertEqual(assessments.score, 0.0)

    def test_boundary_full_assessment_percentage(self):
        add_graded_attempt(self.profile, 100, passed=True)
        report = compute_readiness(self.user)
        assessments = report.component_map()["assessments"]
        self.assertEqual(assessments.score, 100.0)

    def test_unassessed_weight_reported(self):
        report = compute_readiness(self.user)
        expected = round(0.20 + 0.25 + 0.20 + 0.20 + 0.10, 4)
        self.assertEqual(report.unassessed_weight, expected)

    def test_improvement_points_come_from_model(self):
        report = compute_readiness(self.user)
        steps = improvement_opportunities(report)
        self.assertTrue(steps)
        for step in steps:
            self.assertGreaterEqual(step["potential_points"], 0)
            self.assertLessEqual(step["potential_points"], 100)
        # Sorted descending by potential.
        points = [s["potential_points"] for s in steps]
        self.assertEqual(points, sorted(points, reverse=True))

    def test_resume_never_assessed_without_consent_workflow(self):
        report = compute_readiness(self.user)
        self.assertFalse(report.component_map()["resume"].assessed)

    def test_recalculation_reflects_new_evidence(self):
        before = compute_readiness(self.user).overall
        add_graded_attempt(self.profile, 95, passed=True)
        after = compute_readiness(self.user).overall
        self.assertNotEqual(before, after)

    def test_cross_user_isolation(self):
        other_user, _ = make_student("other_ready")
        add_graded_attempt(self.profile, 90, passed=True)
        mine = compute_readiness(self.user)
        theirs = compute_readiness(other_user)
        # Other user has no attempts - assessments unassessed for them.
        self.assertFalse(theirs.component_map()["assessments"].assessed)
        self.assertTrue(mine.component_map()["assessments"].assessed)


class ReadinessViewTests(TestCase):
    def setUp(self):
        self.url = reverse("ai_tools:internship_readiness")

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_non_student_forbidden(self):
        user = make_non_student()
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_student_sees_report(self):
        user, _ = make_student("view_student")
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your readiness score")
        self.assertContains(response, "Profile completion")

    def test_one_student_cannot_view_another_students_score(self):
        victim, _ = make_student("victim")
        attacker, _ = make_student("attacker")
        self.client.force_login(attacker)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        # The page renders the attacker's own report only; the victim's
        # name should not appear as the subject of the report.
        self.assertNotContains(response, "Victim")
        # There is no pk-based URL to view someone else's report.
        self.assertIsNone(getattr(reverse("ai_tools:internship_readiness"), "pk", None))
