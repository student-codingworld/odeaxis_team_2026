"""Ambassador Program tests: registration, referrals, exact reward rules,
ledger, withdrawals, program control and manager authorization."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from enrollments.models import Enrollment
from enrollments.tests import make_student

from . import policy
from .models import (
    AmbassadorCategory,
    AmbassadorCertificate,
    AmbassadorProgramConfig,
    AmbassadorProfile,
    AmbassadorStatus,
    PaymentMethod,
    Referral,
    RewardTransaction,
    RewardTransactionType,
    WithdrawalClaim,
    WithdrawalStatus,
)
from .services import (
    activate_ambassador,
    apply_manual_adjustment,
    available_balance,
    create_withdrawal_claim,
    deactivate_ambassador,
    process_referral_rewards,
    qualifying_referral_count,
    record_referral,
    register_ambassador,
    reject_ambassador,
    restore_ambassador,
    review_withdrawal_claim,
    set_program_status,
    suspend_ambassador,
)

User = get_user_model()

_student_counter = {"n": 0}


def _next_student():
    _student_counter["n"] += 1
    return make_student(username=f"stu{_student_counter['n']}")


def make_ambassador(
    username="amb1",
    email=None,
    category=AmbassadorCategory.STUDENT,
    status=AmbassadorStatus.ACTIVE,
    code="CA-AMB-TEST01",
    **overrides,
):
    user = User.objects.create_user(
        username=username,
        email=email or f"{username}@example.com",
        password="pass12345!",
        role=User.Role.AMBASSADOR,
    )
    profile = AmbassadorProfile.objects.create(
        user=user,
        full_name=overrides.pop("full_name", "Test Ambassador"),
        phone_number="9999999999",
        category=category,
        status=status,
        payment_method=PaymentMethod.UPI,
        upi_id="test@upi",
        referral_code=code if status == AmbassadorStatus.ACTIVE else None,
        **overrides,
    )
    return profile


def make_referral(ambassador, student, category=None):
    return Referral.objects.create(
        ambassador=ambassador,
        student=student,
        ambassador_category=category or ambassador.category,
        status=Referral.Status.REGISTERED,
    )


def make_qualifying_enrollment(student, *, payment_verified=True):
    """Create a seat-holding enrollment with completed milestones.

    Marks payment VERIFIED, project APPROVED and exam passed so
    ``process_referral_rewards`` sees a fully successful referral.
    """
    from datetime import timedelta

    from campaigns.tests import make_batch, make_campaign, make_program
    from django.utils import timezone
    from examinations.models import (
        ExaminationAssignment,
        ExaminationTemplate,
        ExamAttempt,
        QuestionCategory,
    )
    from programs.qualifications import Qualification
    from projects.models import (
        ProjectAllocation,
        ProjectCategory,
        ProjectTemplate,
    )

    program = make_program(code=f"P{student.pk}")
    campaign = make_campaign()
    batch = make_batch(campaign, program)
    enrollment = Enrollment.objects.create(
        student=student,
        batch=batch,
        enrollment_number=f"ENR-T-{student.pk}",
        original_price_snapshot=Decimal("1000.00"),
        final_price_snapshot=Decimal("1000.00"),
        currency_snapshot="INR",
        payment_status=(
            Enrollment.PaymentStatus.VERIFIED
            if payment_verified
            else Enrollment.PaymentStatus.PENDING
        ),
        project_status="APPROVED",
        examination_status="COMPLETED",
        status=Enrollment.Status.ACTIVE,
    )
    branch = program.branch
    category, _ = ProjectCategory.objects.get_or_create(name="General")
    template = ProjectTemplate.objects.create(
        project_code=f"PT{student.pk}",
        title=f"Project {student.pk}",
        program=program,
        branch=branch,
        category=category,
        applicable_qualifications=[Qualification.BCA],
        difficulty="",
        description="Test project.",
        content_status="ACTIVE",
    )
    now = timezone.now()
    ProjectAllocation.objects.create(
        enrollment=enrollment,
        project_template=template,
        selected_difficulty="EASY",
        start_date=now,
        due_date=now + timedelta(days=14),
        status="APPROVED",
    )
    qcat, _ = QuestionCategory.objects.get_or_create(name="General")
    exam_template = ExaminationTemplate.objects.create(
        title=f"Exam {student.pk}",
        program=program,
        branch=branch,
        question_category=qcat,
        is_active=True,
    )
    assignment = ExaminationAssignment.objects.create(
        enrollment=enrollment,
        template=exam_template,
        selected_difficulty="EASY",
        status="COMPLETED",
    )
    ExamAttempt.objects.create(
        assignment=assignment,
        attempt_number=1,
        started_at=now,
        expires_at=now + timedelta(hours=1),
        submitted_at=now,
        status="GRADED",
        passed=True,
        total_marks=20,
        marks_obtained=18,
        percentage=Decimal("90.00"),
    )
    return enrollment


class RewardPolicyTests(TestCase):
    """Exact Student/Other Ambassador reward tables from the guide."""

    def test_student_rates(self):
        # Position = count_before + 1
        self.assertEqual(policy.referral_reward_rate(AmbassadorCategory.STUDENT, 0), Decimal("0.00"))
        self.assertEqual(policy.referral_reward_rate(AmbassadorCategory.STUDENT, 4), Decimal("0.00"))
        self.assertEqual(policy.referral_reward_rate(AmbassadorCategory.STUDENT, 5), Decimal("30.00"))
        self.assertEqual(policy.referral_reward_rate(AmbassadorCategory.STUDENT, 19), Decimal("30.00"))
        self.assertEqual(policy.referral_reward_rate(AmbassadorCategory.STUDENT, 20), Decimal("50.00"))
        self.assertEqual(policy.referral_reward_rate(AmbassadorCategory.STUDENT, 21), Decimal("50.00"))

    def test_other_rates(self):
        self.assertEqual(policy.referral_reward_rate(AmbassadorCategory.OTHER, 0), Decimal("50.00"))
        self.assertEqual(policy.referral_reward_rate(AmbassadorCategory.OTHER, 19), Decimal("50.00"))
        self.assertEqual(policy.referral_reward_rate(AmbassadorCategory.OTHER, 20), Decimal("80.00"))
        self.assertEqual(policy.referral_reward_rate(AmbassadorCategory.OTHER, 21), Decimal("80.00"))

    def test_milestone_bonus_only_at_five_for_student(self):
        self.assertTrue(policy.milestone_bonus_due(AmbassadorCategory.STUDENT, 5))
        self.assertFalse(policy.milestone_bonus_due(AmbassadorCategory.STUDENT, 6))
        self.assertFalse(policy.milestone_bonus_due(AmbassadorCategory.OTHER, 5))


class RegistrationTests(TestCase):
    def test_no_answer_assigns_other_ambassador_category(self):
        user, profile = register_ambassador(
            full_name="Alice Amb",
            phone_number="9999999999",
            email="alice@example.com",
            username="aliceamb",
            password="s3curePass!",
            payment_method=PaymentMethod.UPI,
            upi_id="alice@upi",
            has_qualifying_certificate=False,
        )
        self.assertEqual(profile.category, AmbassadorCategory.OTHER)
        profile.refresh_from_db()
        self.assertEqual(profile.category, AmbassadorCategory.OTHER)
        self.assertEqual(profile.status, AmbassadorStatus.PENDING)
        self.assertEqual(user.role, User.Role.AMBASSADOR)
        self.assertIsNone(profile.referral_code)
        self.assertEqual(
            policy.referral_reward_rate(profile.category, 0), Decimal("50.00")
        )

    def test_yes_answer_assigns_student_category_with_verified_certificate(self):
        # Create a real certificate owned by a student with this email.
        from certificates.models import Certificate, CertificateTemplate
        from campaigns.tests import make_batch, make_campaign, make_program

        student = make_student(username="certowner")
        student.user.email = "owner@example.com"
        student.user.save()
        program = make_program(code="CERT")
        campaign = make_campaign()
        batch = make_batch(campaign, program)
        enrollment = Enrollment.objects.create(
            student=student,
            batch=batch,
            enrollment_number="ENR-CERT-1",
            payment_status=Enrollment.PaymentStatus.VERIFIED,
            project_status="APPROVED",
            examination_status="COMPLETED",
            certificate_status="ISSUED",
            status=Enrollment.Status.ACTIVE,
        )
        template = CertificateTemplate.objects.create(
            template_code="TPL-AMB-T",
            name="Test",
            title="Certificate",
            body_text="Body",
            content_status="ACTIVE",
        )
        cert = Certificate.objects.create(
            enrollment=enrollment,
            template=template,
            certificate_number="CA-2026-CERT-00001",
            issue_date=timezone.localdate(),
        )
        user, profile = register_ambassador(
            full_name="Bob Cert",
            phone_number="8888888888",
            email="owner@example.com",
            username="bobcert",
            password="s3curePass!",
            payment_method=PaymentMethod.BANK,
            bank_name="HDFC",
            account_holder_name="Bob",
            account_number="1234567890",
            bank_ifsc="HDFC0000123",
            has_qualifying_certificate=True,
            claimed_certificate_number=cert.certificate_number,
        )
        self.assertEqual(profile.category, AmbassadorCategory.STUDENT)
        profile.refresh_from_db()
        self.assertEqual(profile.category, AmbassadorCategory.STUDENT)
        self.assertTrue(profile.has_qualifying_certificate)
        self.assertEqual(profile.verified_certificate, cert)
        self.assertFalse(profile.needs_manual_review)
        self.assertEqual(
            policy.referral_reward_rate(profile.category, 0), Decimal("0.00")
        )

    def test_unverified_certificate_flagged_for_manual_review(self):
        user, profile = register_ambassador(
            full_name="Carol No",
            phone_number="7777777777",
            email="carol@example.com",
            username="carolno",
            password="s3curePass!",
            payment_method=PaymentMethod.UPI,
            upi_id="carol@upi",
            has_qualifying_certificate=True,
            claimed_certificate_number="CA-2026-NOPE-99999",
        )
        self.assertEqual(profile.category, AmbassadorCategory.STUDENT)
        self.assertTrue(profile.needs_manual_review)
        self.assertEqual(profile.status, AmbassadorStatus.PENDING)

    def test_unrelated_registration_fields_do_not_change_category(self):
        _, first = register_ambassador(
            full_name="Alice Amb",
            phone_number="9999999999",
            email="alice-fields@example.com",
            username="alicefields",
            password="s3curePass!",
            payment_method=PaymentMethod.UPI,
            upi_id="alice@upi",
            has_qualifying_certificate=False,
        )
        _, second = register_ambassador(
            full_name="Bob Different",
            phone_number="8888888888",
            email="bob-fields@example.com",
            username="bobfields",
            password="s3curePass!",
            payment_method=PaymentMethod.BANK,
            bank_name="Test Bank",
            account_holder_name="Bob Different",
            account_number="1234567890",
            bank_ifsc="TEST0000123",
            has_qualifying_certificate=False,
        )
        self.assertEqual(first.category, AmbassadorCategory.OTHER)
        self.assertEqual(second.category, AmbassadorCategory.OTHER)

    def test_duplicate_email_rejected(self):
        register_ambassador(
            full_name="A",
            phone_number="1",
            email="dup@example.com",
            username="dupuser1",
            password="s3curePass!",
            payment_method=PaymentMethod.UPI,
            upi_id="a@upi",
        )
        with self.assertRaises(ValueError):
            register_ambassador(
                full_name="B",
                phone_number="2",
                email="dup@example.com",
                username="dupuser2",
                password="s3curePass!",
                payment_method=PaymentMethod.UPI,
                upi_id="b@upi",
            )

    def test_conditional_payment_validation(self):
        with self.assertRaises(ValueError):
            register_ambassador(
                full_name="D",
                phone_number="3",
                email="d@example.com",
                username="duser",
                password="s3curePass!",
                payment_method=PaymentMethod.UPI,
                upi_id="",
            )
        with self.assertRaises(ValueError):
            register_ambassador(
                full_name="E",
                phone_number="4",
                email="e@example.com",
                username="euser",
                password="s3curePass!",
                payment_method=PaymentMethod.BANK,
                bank_name="",
                account_holder_name="",
                account_number="",
                bank_ifsc="",
            )

    def test_program_paused_blocks_registration(self):
        set_program_status(is_active=False, reason="maintenance")
        with self.assertRaises(ValueError):
            register_ambassador(
                full_name="F",
                phone_number="5",
                email="f@example.com",
                username="fuser",
                password="s3curePass!",
                payment_method=PaymentMethod.UPI,
                upi_id="f@upi",
            )


class AccountLifecycleTests(TestCase):
    def test_activate_assigns_referral_code(self):
        profile = make_ambassador(status=AmbassadorStatus.PENDING, code=None)
        activate_ambassador(profile, actor=None)
        profile.refresh_from_db()
        self.assertEqual(profile.status, AmbassadorStatus.ACTIVE)
        self.assertTrue(profile.referral_code.startswith("CA-AMB-"))

    def test_suspend_restore_deactivate_reject(self):
        profile = make_ambassador()
        suspend_ambassador(profile, reason="spam", actor=None)
        profile.refresh_from_db()
        self.assertEqual(profile.status, AmbassadorStatus.SUSPENDED)
        restore_ambassador(profile, actor=None)
        profile.refresh_from_db()
        self.assertEqual(profile.status, AmbassadorStatus.ACTIVE)
        deactivate_ambassador(profile, reason="bye", actor=None)
        profile.refresh_from_db()
        self.assertEqual(profile.status, AmbassadorStatus.DEACTIVATED)
        restore_ambassador(profile, actor=None)
        profile.refresh_from_db()
        self.assertEqual(profile.status, AmbassadorStatus.ACTIVE)
        reject_ambassador(profile, reason="bad", actor=None)
        profile.refresh_from_db()
        self.assertEqual(profile.status, AmbassadorStatus.REJECTED)

    def test_suspend_requires_reason(self):
        profile = make_ambassador()
        with self.assertRaises(ValueError):
            suspend_ambassador(profile, reason="  ", actor=None)


class ReferralTests(TestCase):
    def test_record_referral_creates_attribution(self):
        amb = make_ambassador()
        student = _next_student()
        ref = record_referral(referral_code=amb.referral_code, student_profile=student)
        self.assertEqual(ref.ambassador, amb)
        self.assertEqual(ref.student, student)
        self.assertEqual(ref.ambassador_category, AmbassadorCategory.STUDENT)

    def test_invalid_code_rejected(self):
        student = _next_student()
        with self.assertRaises(ValueError):
            record_referral(referral_code="NOPE", student_profile=student)

    def test_inactive_ambassador_rejected(self):
        amb = make_ambassador(status=AmbassadorStatus.SUSPENDED)
        student = _next_student()
        with self.assertRaises(ValueError):
            record_referral(referral_code=amb.referral_code, student_profile=student)

    def test_self_referral_rejected(self):
        amb = make_ambassador()
        # Same user id: simulate by making student.user == amb.user (edge).
        student = _next_student()
        # Force the user id match for the guard.
        student.user_id = amb.user_id
        with self.assertRaises(ValueError):
            record_referral(referral_code=amb.referral_code, student_profile=student)

    def test_duplicate_attribution_is_idempotent(self):
        amb = make_ambassador()
        student = _next_student()
        r1 = record_referral(referral_code=amb.referral_code, student_profile=student)
        r2 = record_referral(referral_code=amb.referral_code, student_profile=student)
        self.assertEqual(r1.pk, r2.pk)

    def test_program_paused_blocks_attribution(self):
        amb = make_ambassador()
        student = _next_student()
        set_program_status(is_active=False, reason="paused")
        with self.assertRaises(ValueError):
            record_referral(referral_code=amb.referral_code, student_profile=student)

    def test_historical_attribution_preserved_after_pause(self):
        amb = make_ambassador()
        student = _next_student()
        ref = record_referral(referral_code=amb.referral_code, student_profile=student)
        set_program_status(is_active=False, reason="paused")
        ref.refresh_from_db()
        self.assertEqual(ref.ambassador, amb)


class StudentAmbassadorRewardTests(TestCase):
    """Successful-referral counts 0,1,4,5,6,19,20,21,22 per guide."""

    def _credit_n(self, n):
        amb = make_ambassador()
        for i in range(n):
            student = make_student(username=f"stu{i}")
            ref = record_referral(referral_code=amb.referral_code, student_profile=student)
            enrollment = make_qualifying_enrollment(student)
            result = process_referral_rewards(enrollment)
            self.assertTrue(result["credited"], f"referral {i+1} not credited: {result}")
        return amb

    def test_zero_referrals_no_credit(self):
        amb = make_ambassador()
        self.assertEqual(qualifying_referral_count(amb), 0)
        self.assertEqual(available_balance(amb), Decimal("0.00"))

    def test_first_five_referrals_milestone_not_per_referral(self):
        amb = self._credit_n(5)
        # No per-referral credits for 1-5; exactly one ₹500 milestone bonus.
        rewards = RewardTransaction.objects.filter(
            ambassador=amb, transaction_type=RewardTransactionType.REFERRAL_REWARD
        )
        bonuses = RewardTransaction.objects.filter(
            ambassador=amb, transaction_type=RewardTransactionType.MILESTONE_BONUS
        )
        self.assertEqual(rewards.count(), 0)
        self.assertEqual(bonuses.count(), 1)
        self.assertEqual(bonuses.first().amount, Decimal("500.00"))
        self.assertEqual(available_balance(amb), Decimal("500.00"))

    def test_sixth_referral_earns_thirty(self):
        amb = self._credit_n(6)
        rewards = RewardTransaction.objects.filter(
            ambassador=amb, transaction_type=RewardTransactionType.REFERRAL_REWARD
        )
        self.assertEqual(rewards.count(), 1)
        self.assertEqual(rewards.first().amount, Decimal("30.00"))
        self.assertEqual(available_balance(amb), Decimal("530.00"))

    def test_nineteen_and_twenty_then_fifty(self):
        amb = self._credit_n(20)
        rewards = list(
            RewardTransaction.objects.filter(
                ambassador=amb, transaction_type=RewardTransactionType.REFERRAL_REWARD
            ).order_by("created_at")
        )
        # Referrals 6-20 = 15 x ₹30
        self.assertEqual(len(rewards), 15)
        for tx in rewards:
            self.assertEqual(tx.amount, Decimal("30.00"))
        self.assertEqual(available_balance(amb), Decimal("500.00") + Decimal("30.00") * 15)

        # 21st referral
        student = make_student(username="stu21")
        record_referral(referral_code=amb.referral_code, student_profile=student)
        enrollment = make_qualifying_enrollment(student)
        process_referral_rewards(enrollment)
        tx21 = RewardTransaction.objects.filter(
            ambassador=amb,
            transaction_type=RewardTransactionType.REFERRAL_REWARD,
        ).order_by("created_at").last()
        self.assertEqual(tx21.amount, Decimal("50.00"))

    def test_no_retroactive_repricing(self):
        amb = self._credit_n(6)
        tx = RewardTransaction.objects.filter(
            ambassador=amb, transaction_type=RewardTransactionType.REFERRAL_REWARD
        ).first()
        self.assertEqual(tx.amount, Decimal("30.00"))
        # Even after more referrals, old rows unchanged.
        for i in range(10):
            student = make_student(username=f"more{i}")
            record_referral(referral_code=amb.referral_code, student_profile=student)
            process_referral_rewards(make_qualifying_enrollment(student))
        tx.refresh_from_db()
        self.assertEqual(tx.amount, Decimal("30.00"))

    def test_milestone_bonus_once_only(self):
        amb = self._credit_n(6)
        # Re-process an already-credited enrollment: no duplicate bonus.
        student = make_student(username="dupb")
        ref = record_referral(referral_code=amb.referral_code, student_profile=student)
        enrollment = make_qualifying_enrollment(student)
        process_referral_rewards(enrollment)
        process_referral_rewards(enrollment)
        bonuses = RewardTransaction.objects.filter(
            ambassador=amb, transaction_type=RewardTransactionType.MILESTONE_BONUS
        )
        self.assertEqual(bonuses.count(), 1)

    def test_incomplete_milestones_defer_reward(self):
        amb = make_ambassador()
        student = _next_student()
        record_referral(referral_code=amb.referral_code, student_profile=student)
        enrollment = make_qualifying_enrollment(student, payment_verified=False)
        result = process_referral_rewards(enrollment)
        self.assertFalse(result["credited"])
        self.assertEqual(qualifying_referral_count(amb), 0)

    def test_registration_alone_does_not_create_reward(self):
        amb = make_ambassador()
        student = _next_student()
        record_referral(referral_code=amb.referral_code, student_profile=student)
        self.assertEqual(qualifying_referral_count(amb), 0)
        self.assertEqual(available_balance(amb), Decimal("0.00"))


class OtherAmbassadorRewardTests(TestCase):
    def _credit_n(self, n):
        amb = make_ambassador(category=AmbassadorCategory.OTHER)
        for i in range(n):
            student = make_student(username=f"ostu{i}")
            record_referral(referral_code=amb.referral_code, student_profile=student)
            enrollment = make_qualifying_enrollment(student)
            result = process_referral_rewards(enrollment)
            self.assertTrue(result["credited"], f"referral {i+1}: {result}")
        return amb

    def test_fifty_per_referral_up_to_twenty(self):
        amb = self._credit_n(2)
        rewards = RewardTransaction.objects.filter(
            ambassador=amb, transaction_type=RewardTransactionType.REFERRAL_REWARD
        )
        self.assertEqual(rewards.count(), 2)
        for tx in rewards:
            self.assertEqual(tx.amount, Decimal("50.00"))

    def test_eighty_from_twenty_one(self):
        amb = self._credit_n(21)
        rewards = list(
            RewardTransaction.objects.filter(
                ambassador=amb, transaction_type=RewardTransactionType.REFERRAL_REWARD
            ).order_by("created_at")
        )
        self.assertEqual(len(rewards), 21)
        self.assertEqual(rewards[0].amount, Decimal("50.00"))
        self.assertEqual(rewards[20].amount, Decimal("80.00"))

    def test_no_milestone_bonus_for_other(self):
        amb = self._credit_n(6)
        bonuses = RewardTransaction.objects.filter(
            ambassador=amb, transaction_type=RewardTransactionType.MILESTONE_BONUS
        )
        self.assertEqual(bonuses.count(), 0)


class IdempotencyTests(TestCase):
    def test_repeated_processing_no_duplicate(self):
        amb = make_ambassador(category=AmbassadorCategory.OTHER)
        student = _next_student()
        record_referral(referral_code=amb.referral_code, student_profile=student)
        enrollment = make_qualifying_enrollment(student)
        r1 = process_referral_rewards(enrollment)
        r2 = process_referral_rewards(enrollment)
        r3 = process_referral_rewards(enrollment)
        self.assertTrue(r1["credited"])
        self.assertFalse(r2["credited"])
        self.assertFalse(r3["credited"])
        self.assertEqual(
            RewardTransaction.objects.filter(
                ambassador=amb, transaction_type=RewardTransactionType.REFERRAL_REWARD
            ).count(),
            1,
        )


class LedgerAndAdjustmentTests(TestCase):
    def test_manual_credit_and_debit(self):
        amb = make_ambassador(category=AmbassadorCategory.OTHER)
        student = _next_student()
        record_referral(referral_code=amb.referral_code, student_profile=student)
        process_referral_rewards(make_qualifying_enrollment(student))
        self.assertEqual(available_balance(amb), Decimal("50.00"))
        apply_manual_adjustment(
            amb,
            adjustment_type=RewardTransactionType.MANUAL_CREDIT,
            amount=Decimal("50.00"),
            reason="goodwill",
        )
        self.assertEqual(available_balance(amb), Decimal("100.00"))
        apply_manual_adjustment(
            amb,
            adjustment_type=RewardTransactionType.MANUAL_DEBIT,
            amount=Decimal("20.00"),
            reason="correction",
        )
        self.assertEqual(available_balance(amb), Decimal("80.00"))

    def test_debit_cannot_go_negative(self):
        amb = make_ambassador()
        with self.assertRaises(ValueError):
            apply_manual_adjustment(
                amb,
                adjustment_type=RewardTransactionType.MANUAL_DEBIT,
                amount=Decimal("10.00"),
                reason="x",
            )

    def test_adjustment_requires_reason(self):
        amb = make_ambassador()
        with self.assertRaises(ValueError):
            apply_manual_adjustment(
                amb,
                adjustment_type=RewardTransactionType.MANUAL_CREDIT,
                amount=Decimal("10.00"),
                reason="  ",
            )

    def test_zero_or_negative_amount_rejected(self):
        amb = make_ambassador()
        with self.assertRaises(ValueError):
            apply_manual_adjustment(
                amb,
                adjustment_type=RewardTransactionType.MANUAL_CREDIT,
                amount=Decimal("0"),
                reason="x",
            )


class WithdrawalTests(TestCase):
    def _fund(self, amb):
        apply_manual_adjustment(
            amb,
            adjustment_type=RewardTransactionType.MANUAL_CREDIT,
            amount=Decimal("500.00"),
            reason="Test funding",
        )

    def test_minimum_200_enforced(self):
        amb = make_ambassador()
        self._fund(amb)
        with self.assertRaises(ValueError):
            create_withdrawal_claim(amb, amount=Decimal("199.00"))

    def test_claim_cannot_exceed_balance(self):
        amb = make_ambassador()
        self._fund(amb)  # balance 500
        with self.assertRaises(ValueError):
            create_withdrawal_claim(amb, amount=Decimal("600.00"))

    def test_valid_claim_reserves_funds(self):
        amb = make_ambassador()
        self._fund(amb)
        claim = create_withdrawal_claim(amb, amount=Decimal("200.00"))
        self.assertEqual(claim.status, WithdrawalStatus.REQUESTED)
        self.assertEqual(available_balance(amb), Decimal("300.00"))

    def test_paid_claim_debits_exactly_once(self):
        amb = make_ambassador()
        self._fund(amb)
        claim = create_withdrawal_claim(amb, amount=Decimal("200.00"))
        review_withdrawal_claim(claim, new_status=WithdrawalStatus.APPROVED)
        review_withdrawal_claim(
            claim, new_status=WithdrawalStatus.PAID, payment_reference="UPI-123"
        )
        claim.refresh_from_db()
        self.assertEqual(claim.status, WithdrawalStatus.PAID)
        self.assertEqual(available_balance(amb), Decimal("300.00"))
        debits = RewardTransaction.objects.filter(
            ambassador=amb, transaction_type=RewardTransactionType.WITHDRAWAL_DEBIT
        )
        self.assertEqual(debits.count(), 1)
        # Second pay attempt blocked.
        with self.assertRaises(ValueError):
            review_withdrawal_claim(claim, new_status=WithdrawalStatus.PAID)

    def test_rejected_claim_releases_reserve(self):
        amb = make_ambassador()
        self._fund(amb)
        claim = create_withdrawal_claim(amb, amount=Decimal("200.00"))
        review_withdrawal_claim(claim, new_status=WithdrawalStatus.REJECTED, reason="no")
        claim.refresh_from_db()
        self.assertEqual(available_balance(amb), Decimal("500.00"))

    def test_open_claim_blocks_another(self):
        amb = make_ambassador()
        self._fund(amb)
        create_withdrawal_claim(amb, amount=Decimal("200.00"))
        with self.assertRaises(ValueError):
            create_withdrawal_claim(amb, amount=Decimal("200.00"))


class ProgramControlTests(TestCase):
    def test_pause_and_resume(self):
        config = AmbassadorProgramConfig.get_solo()
        self.assertTrue(config.is_active)
        set_program_status(is_active=False, reason="ops")
        config.refresh_from_db()
        self.assertFalse(config.is_active)
        set_program_status(is_active=True)
        config.refresh_from_db()
        self.assertTrue(config.is_active)


class AmbassadorCertificateTests(TestCase):
    def test_certificate_eligible_at_six(self):
        amb = make_ambassador()
        for i in range(6):
            student = make_student(username=f"cs{i}")
            record_referral(referral_code=amb.referral_code, student_profile=student)
            process_referral_rewards(make_qualifying_enrollment(student))
        from .services import evaluate_ambassador_certificate

        # process_referral_rewards already issued the certificate on the 6th
        # referral; evaluate_ambassador_certificate is idempotent.
        cert = AmbassadorCertificate.objects.filter(ambassador=amb).first()
        self.assertIsNotNone(cert)
        self.assertEqual(cert.successful_referrals_snapshot, 6)
        self.assertEqual(cert.status, AmbassadorCertificate.Status.VALID)
        self.assertIsNone(evaluate_ambassador_certificate(amb))
        self.assertEqual(
            AmbassadorCertificate.objects.filter(ambassador=amb).count(), 1
        )


class ManagerAuthorizationTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            username="amanager",
            email="mgr@example.com",
            password="pass12345!",
            role=User.Role.AMBASSADOR_MANAGER,
        )
        self.manager.account_status = "ACTIVE"
        self.manager.save()
        self.other = User.objects.create_user(
            username="studentx",
            email="sx@example.com",
            password="pass12345!",
            role=User.Role.STUDENT,
        )
        self.amb = make_ambassador()

    def test_manager_dashboard_allowed(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("ambassadors:manager_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<section class="py-4 contrast-cards">')

    def test_manager_ambassador_list_uses_contrast_styles(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("ambassadors:manager_student_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<section class="py-4 contrast-cards">')
        self.assertContains(response, "Name")
        self.assertContains(response, self.amb.full_name)
        self.assertContains(response, "btn-outline-primary btn-sm")

        empty_response = self.client.get(
            reverse("ambassadors:manager_student_list"),
            {"q": "no-matching-ambassador"},
        )
        self.assertContains(empty_response, "No ambassadors found.")
        self.assertContains(empty_response, "text-center text-white-50 py-4")

    def test_manager_lists_saved_category_for_no_certificate_answer(self):
        _, profile = register_ambassador(
            full_name="Other Category Applicant",
            phone_number="7777777777",
            email="other-category@example.com",
            username="othercategory",
            password="s3curePass!",
            payment_method=PaymentMethod.UPI,
            upi_id="other@upi",
            has_qualifying_certificate=False,
        )
        self.client.force_login(self.manager)

        other_response = self.client.get(reverse("ambassadors:manager_other_list"))
        self.assertContains(other_response, profile.full_name)
        self.assertContains(other_response, "Other Ambassador")

        student_response = self.client.get(reverse("ambassadors:manager_student_list"))
        self.assertNotContains(student_response, profile.full_name)

    def test_student_denied_manager_dashboard(self):
        self.client.force_login(self.other)
        response = self.client.get(reverse("ambassadors:manager_dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_anonymous_redirected(self):
        response = self.client.get(reverse("ambassadors:manager_dashboard"))
        self.assertEqual(response.status_code, 302)

    def test_ambassador_cannot_access_manager_dashboard(self):
        amb_user = self.amb.user
        self.client.force_login(amb_user)
        response = self.client.get(reverse("ambassadors:manager_dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_ambassador_dashboard_isolation(self):
        amb2 = make_ambassador(username="amb2", code="CA-AMB-OTHER9")
        self.client.force_login(self.amb.user)
        response = self.client.get(reverse("ambassadors:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.amb.referral_code)
        self.assertNotContains(response, amb2.referral_code)


class PublicPagesTests(TestCase):
    def test_program_info_renders(self):
        response = self.client.get(reverse("ambassadors:program_info"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Student Ambassador")
        self.assertContains(response, "Other Ambassador")
        self.assertContains(response, "₹500")
        self.assertContains(response, 'class="row g-4 mb-5 contrast-cards"')

    def test_register_page_renders(self):
        response = self.client.get(reverse("ambassadors:register"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<select name="payment_method"')
        self.assertEqual(response.content.count(b'name="upi_id"'), 1)
        self.assertEqual(response.content.count(b'name="bank_name"'), 1)
        self.assertNotContains(response, 'type="radio" name="payment_method"')

    def test_registration_answer_is_required_and_choice_limited(self):
        from .forms import AmbassadorRegistrationForm

        data = {
            "full_name": "Test Ambassador",
            "phone_number": "9999999999",
            "email": "answer-validation@example.com",
            "username": "answer-validation",
            "password1": "Safe-test-password-2026",
            "password2": "Safe-test-password-2026",
            "payment_method": PaymentMethod.UPI,
            "upi_id": "test@upi",
        }

        missing_answer = AmbassadorRegistrationForm(data=data)
        self.assertFalse(missing_answer.is_valid())
        self.assertIn("has_qualifying_certificate", missing_answer.errors)

        invalid_answer = AmbassadorRegistrationForm(
            data={**data, "has_qualifying_certificate": "maybe"}
        )
        self.assertFalse(invalid_answer.is_valid())
        self.assertIn("has_qualifying_certificate", invalid_answer.errors)

    def test_registration_saves_answer_category_and_ignores_submitted_category(self):
        response = self.client.post(
            reverse("ambassadors:register"),
            {
                "full_name": "No Certificate Applicant",
                "phone_number": "9999999999",
                "email": "no-certificate@example.com",
                "username": "nocertificate",
                "password1": "Safe-test-password-2026",
                "password2": "Safe-test-password-2026",
                "payment_method": PaymentMethod.UPI,
                "upi_id": "no@upi",
                "has_qualifying_certificate": "no",
                "category": AmbassadorCategory.STUDENT,
            },
        )
        self.assertEqual(response.status_code, 302)
        profile = AmbassadorProfile.objects.get(user__email="no-certificate@example.com")
        self.assertFalse(profile.has_qualifying_certificate)
        self.assertEqual(profile.category, AmbassadorCategory.OTHER)

    def test_registration_form_keeps_only_selected_payment_details(self):
        from .forms import AmbassadorRegistrationForm

        upi_form = AmbassadorRegistrationForm(
            data={
                "full_name": "Test Ambassador",
                "phone_number": "9999999999",
                "email": "test@example.com",
                "username": "testambassador",
                "password1": "Safe-test-password-2026",
                "password2": "Safe-test-password-2026",
                "payment_method": PaymentMethod.UPI,
                "upi_id": "test@upi",
                "bank_name": "Unexpected Bank",
                "account_holder_name": "Test Ambassador",
                "account_number": "1234567890",
                "bank_ifsc": "TEST0000123",
                "has_qualifying_certificate": "no",
            }
        )
        self.assertTrue(upi_form.is_valid(), upi_form.errors)
        self.assertEqual(upi_form.cleaned_data["upi_id"], "test@upi")
        self.assertEqual(upi_form.cleaned_data["bank_name"], "")
        self.assertEqual(upi_form.cleaned_data["account_number"], "")

        bank_form = AmbassadorRegistrationForm(
            data={
                "full_name": "Bank Ambassador",
                "phone_number": "8888888888",
                "email": "bank@example.com",
                "username": "bankambassador",
                "password1": "Safe-test-password-2026",
                "password2": "Safe-test-password-2026",
                "payment_method": PaymentMethod.BANK,
                "upi_id": "unexpected@upi",
                "bank_name": "Test Bank",
                "account_holder_name": "Bank Ambassador",
                "account_number": "0987654321",
                "bank_ifsc": "TEST0000123",
                "has_qualifying_certificate": "no",
            }
        )
        self.assertTrue(bank_form.is_valid(), bank_form.errors)
        self.assertEqual(bank_form.cleaned_data["upi_id"], "")
        self.assertEqual(bank_form.cleaned_data["bank_name"], "Test Bank")

    def test_homepage_has_ambassador_banner(self):
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Become a CodeAxis Ambassador")


class StudentRegistrationReferralFieldTests(TestCase):
    def test_blank_referral_keeps_existing_behaviour(self):
        response = self.client.post(
            reverse("students:register"),
            {
                "username": "newstud",
                "email": "newstud@example.com",
                "password1": "s3curePass!",
                "password2": "s3curePass!",
                "full_name": "New Stud",
                "phone_number": "9000000000",
                "current_course_or_qualification": "BCA",
                "other_course_name": "",
                "college_name": "Test College",
                "college_address": "",
                "academic_year": "2025-26",
                "semester": "3",
                "branch": "",
                "referral_code": "",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(email="newstud@example.com").exists())

    def test_valid_referral_code_attribution(self):
        amb = make_ambassador()
        response = self.client.post(
            reverse("students:register"),
            {
                "username": "referred1",
                "email": "referred1@example.com",
                "password1": "s3curePass!",
                "password2": "s3curePass!",
                "full_name": "Referred One",
                "phone_number": "9000000001",
                "current_course_or_qualification": "BCA",
                "other_course_name": "",
                "college_name": "Test College",
                "college_address": "",
                "academic_year": "2025-26",
                "semester": "3",
                "branch": "",
                "referral_code": amb.referral_code,
            },
        )
        self.assertEqual(response.status_code, 302)
        from students.models import StudentProfile

        profile = StudentProfile.objects.get(user__email="referred1@example.com")
        self.assertTrue(Referral.objects.filter(student=profile, ambassador=amb).exists())

    def test_invalid_referral_code_shows_error(self):
        response = self.client.post(
            reverse("students:register"),
            {
                "username": "referred2",
                "email": "referred2@example.com",
                "password1": "s3curePass!",
                "password2": "s3curePass!",
                "full_name": "Referred Two",
                "phone_number": "9000000002",
                "current_course_or_qualification": "BCA",
                "other_course_name": "",
                "college_name": "Test College",
                "college_address": "",
                "academic_year": "2025-26",
                "semester": "3",
                "branch": "",
                "referral_code": "CA-AMB-BADCODE",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not valid")


class RoleGroupTests(TestCase):
    def test_ambassador_groups_exist(self):
        from django.contrib.auth.models import Group

        self.assertTrue(Group.objects.filter(name="AMBASSADOR").exists())
        self.assertTrue(Group.objects.filter(name="AMBASSADOR_MANAGER").exists())

    def test_team_form_excludes_ambassador_role(self):
        from accounts.forms import TEAM_ROLE_CHOICES

        values = [v for v, _l in TEAM_ROLE_CHOICES]
        self.assertNotIn("AMBASSADOR", values)
        self.assertIn("AMBASSADOR_MANAGER", values)
        self.assertIn("ADMINISTRATOR", values)
