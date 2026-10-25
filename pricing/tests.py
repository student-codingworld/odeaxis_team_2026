"""Phase 4: pricing calculation, offer eligibility, snapshots and
pricing permission tests."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from campaigns.models import InternshipCampaign
from campaigns.tests import make_batch, make_campaign, make_program, make_user

from .forms import OfferForm
from .models import BatchPrice, InternshipOffer
from .services import (
    PriceNotConfigured,
    calculate_price,
    find_eligible_offers,
    get_active_price,
    get_offer_by_code,
    is_offer_eligible,
    set_batch_price,
)

UserModel = get_user_model()

PASSWORD = "S3cure!TestPassw0rd"
NOW = timezone.now()


def set_price(batch, original="1000.00", base="800.00", is_free=False):
    return set_batch_price(
        batch,
        currency="INR",
        original_price=Decimal(original),
        base_price=Decimal(base),
        is_free=is_free,
    )


def make_offer(batch=None, campaign=None, **overrides):
    payload = {
        "name": "Early Bird 100",
        "offer_code": "EARLY100",
        "offer_type": InternshipOffer.OfferType.EARLY_BIRD,
        "discount_type": InternshipOffer.DiscountType.FLAT,
        "discount_value": Decimal("100.00"),
        "minimum_amount": Decimal("0.00"),
        "start_datetime": NOW - timedelta(days=1),
        "end_datetime": NOW + timedelta(days=10),
        "auto_apply": True,
        "priority": 5,
    }
    if batch is not None:
        payload["batch"] = batch
    elif campaign is not None:
        payload["campaign"] = campaign
    payload.update(overrides)
    return InternshipOffer.objects.create(**payload)


class PriceFixtureMixin:
    @classmethod
    def setUpTestData(cls):
        cls.campaign = make_campaign(is_published=True)
        cls.program = make_program()
        cls.batch = make_batch(cls.campaign, cls.program)


class PriceFallbackTests(PriceFixtureMixin, TestCase):
    def test_no_offer_uses_configured_price(self):
        set_price(self.batch, original="1000.00", base="800.00")
        quote = calculate_price(self.batch)
        self.assertEqual(quote.base_price, Decimal("800.00"))
        self.assertEqual(quote.final_price, Decimal("800.00"))
        self.assertEqual(quote.discount_amount, Decimal("0.00"))
        self.assertIsNone(quote.offer)

    def test_original_price_preserved_for_display(self):
        set_price(self.batch, original="1000.00", base="800.00")
        quote = calculate_price(self.batch)
        self.assertEqual(quote.original_price, Decimal("1000.00"))

    def test_free_batch_costs_zero(self):
        set_price(self.batch, original="0.00", base="0.00", is_free=True)
        quote = calculate_price(self.batch)
        self.assertTrue(quote.is_free)
        self.assertEqual(quote.final_price, Decimal("0.00"))

    def test_missing_price_raises(self):
        with self.assertRaises(PriceNotConfigured):
            calculate_price(self.batch)


class OfferApplicationTests(PriceFixtureMixin, TestCase):
    def setUp(self):
        set_price(self.batch, original="1000.00", base="800.00")

    def test_flat_offer_applies(self):
        make_offer(self.batch)
        quote = calculate_price(self.batch)
        self.assertEqual(quote.discount_amount, Decimal("100.00"))
        self.assertEqual(quote.final_price, Decimal("700.00"))
        self.assertEqual(quote.offer_code, "EARLY100")

    def test_percentage_offer_applies(self):
        make_offer(
            self.batch,
            offer_code="PCT10",
            discount_type=InternshipOffer.DiscountType.PERCENTAGE,
            discount_value=Decimal("10.00"),
        )
        quote = calculate_price(self.batch)
        self.assertEqual(quote.discount_amount, Decimal("80.00"))
        self.assertEqual(quote.final_price, Decimal("720.00"))

    def test_percentage_discount_capped_by_maximum_discount(self):
        make_offer(
            self.batch,
            offer_code="PCTCAP",
            discount_type=InternshipOffer.DiscountType.PERCENTAGE,
            discount_value=Decimal("50.00"),
            maximum_discount=Decimal("100.00"),
        )
        quote = calculate_price(self.batch)
        self.assertEqual(quote.discount_amount, Decimal("100.00"))
        self.assertEqual(quote.final_price, Decimal("700.00"))

    def test_fixed_price_offer_sets_final_price(self):
        make_offer(
            self.batch,
            offer_code="FIXED500",
            discount_type=InternshipOffer.DiscountType.FIXED_PRICE,
            discount_value=Decimal("500.00"),
        )
        quote = calculate_price(self.batch)
        self.assertEqual(quote.final_price, Decimal("500.00"))
        self.assertEqual(quote.discount_amount, Decimal("300.00"))

    def test_minimum_amount_not_met_falls_back(self):
        make_offer(
            self.batch, offer_code="MIN900", minimum_amount=Decimal("900.00")
        )
        quote = calculate_price(self.batch)
        self.assertEqual(quote.final_price, Decimal("800.00"))
        self.assertIsNone(quote.offer)

    def test_final_price_never_negative(self):
        make_offer(
            self.batch,
            offer_code="HUGEFLAT",
            discount_value=Decimal("5000.00"),
        )
        quote = calculate_price(self.batch)
        self.assertEqual(quote.final_price, Decimal("0.00"))
        self.assertEqual(quote.discount_amount, Decimal("800.00"))

    def test_highest_priority_auto_offer_wins(self):
        make_offer(
            self.batch, offer_code="LOWPRI", priority=1, discount_value=Decimal("50.00")
        )
        make_offer(
            self.batch, offer_code="HIPRI", priority=10, discount_value=Decimal("150.00")
        )
        quote = calculate_price(self.batch)
        self.assertEqual(quote.offer_code, "HIPRI")
        self.assertEqual(quote.final_price, Decimal("650.00"))

    def test_manual_coupon_not_auto_applied(self):
        make_offer(
            self.batch,
            offer_code="COUPON5",
            auto_apply=False,
            discount_value=Decimal("200.00"),
        )
        quote = calculate_price(self.batch)
        self.assertEqual(quote.final_price, Decimal("800.00"))
        self.assertIsNone(quote.offer)

        quoted = calculate_price(self.batch, offer_code="coupon5")
        self.assertEqual(quoted.final_price, Decimal("600.00"))
        self.assertEqual(quoted.offer_code, "COUPON5")

    def test_unknown_offer_code_rejected(self):
        with self.assertRaises(ValueError):
            calculate_price(self.batch, offer_code="NOPE404")

    def test_campaign_scoped_offer_applies_to_its_batches(self):
        InternshipOffer.objects.create(
            name="Campaign Promo",
            offer_code="CMP100",
            campaign=self.campaign,
            discount_type=InternshipOffer.DiscountType.FLAT,
            discount_value=Decimal("100.00"),
            start_datetime=NOW - timedelta(days=1),
            end_datetime=NOW + timedelta(days=10),
            auto_apply=True,
        )
        quote = calculate_price(self.batch)
        self.assertEqual(quote.final_price, Decimal("700.00"))

    def test_other_batches_offer_not_in_scope(self):
        other_batch = make_batch(
            self.campaign, self.program, batch_code="OTHER-B2", name="Other batch"
        )
        make_offer(other_batch, offer_code="OTHER100")
        eligible = find_eligible_offers(self.batch)
        self.assertEqual(eligible, [])
        quote = calculate_price(self.batch)
        self.assertEqual(quote.final_price, Decimal("800.00"))


class OfferWindowTests(PriceFixtureMixin, TestCase):
    def setUp(self):
        set_price(self.batch, original="1000.00", base="800.00")

    def test_future_offer_does_not_apply(self):
        make_offer(
            self.batch,
            offer_code="FUTURE1",
            start_datetime=NOW + timedelta(days=2),
            end_datetime=NOW + timedelta(days=12),
        )
        quote = calculate_price(self.batch)
        self.assertIsNone(quote.offer)
        self.assertEqual(quote.final_price, Decimal("800.00"))
        eligible, code = is_offer_eligible(InternshipOffer.objects.get(offer_code="FUTURE1"))
        self.assertFalse(eligible)
        self.assertEqual(code, "NOT_STARTED")

    def test_expired_offer_does_not_apply(self):
        make_offer(
            self.batch,
            offer_code="OLD100",
            start_datetime=NOW - timedelta(days=20),
            end_datetime=NOW - timedelta(days=2),
        )
        quote = calculate_price(self.batch)
        self.assertIsNone(quote.offer)
        self.assertEqual(quote.final_price, Decimal("800.00"))
        eligible, code = is_offer_eligible(InternshipOffer.objects.get(offer_code="OLD100"))
        self.assertFalse(eligible)
        self.assertEqual(code, "EXPIRED")

    def test_deactivated_offer_does_not_apply(self):
        offer = make_offer(self.batch, offer_code="PAUSED100")
        offer.is_active = False
        offer.save()
        quote = calculate_price(self.batch)
        self.assertIsNone(quote.offer)
        eligible, code = is_offer_eligible(offer)
        self.assertFalse(eligible)
        self.assertEqual(code, "INACTIVE")

    def test_total_usage_limit_enforced(self):
        offer = make_offer(
            self.batch, offer_code="CAPPED", total_usage_limit=5, usage_count=5
        )
        eligible, code = is_offer_eligible(offer)
        self.assertFalse(eligible)
        self.assertEqual(code, "USAGE_LIMIT_REACHED")
        with self.assertRaises(ValueError):
            get_offer_by_code("CAPPED", self.batch)

    def test_expired_offer_code_rejected(self):
        make_offer(
            self.batch,
            offer_code="GONE100",
            start_datetime=NOW - timedelta(days=20),
            end_datetime=NOW - timedelta(days=2),
        )
        with self.assertRaises(ValueError):
            get_offer_by_code("GONE100", self.batch)


class PriceSnapshotTests(PriceFixtureMixin, TestCase):
    def test_price_versions_are_preserved(self):
        v1 = set_price(self.batch, original="1000.00", base="800.00")
        v1_time = v1.created_at + timedelta(microseconds=1)
        v2 = set_price(self.batch, original="1200.00", base="900.00")

        v1.refresh_from_db()
        self.assertFalse(v1.is_active)
        self.assertIsNotNone(v1.effective_until)
        self.assertTrue(v2.is_active)
        self.assertIsNone(v2.effective_until)

        # Historical lookup still returns the version in force back then.
        self.assertEqual(get_active_price(self.batch, at=v1_time).pk, v1.pk)
        self.assertEqual(get_active_price(self.batch).pk, v2.pk)

        historical = calculate_price(self.batch, at=v1_time)
        self.assertEqual(historical.base_price, Decimal("800.00"))
        self.assertEqual(historical.original_price, Decimal("1000.00"))

        current = calculate_price(self.batch)
        self.assertEqual(current.base_price, Decimal("900.00"))
        self.assertEqual(current.original_price, Decimal("1200.00"))

    def test_price_change_creates_audit_records(self):
        set_price(self.batch, original="1000.00", base="800.00")
        set_price(self.batch, original="1200.00", base="900.00")
        self.assertTrue(AuditLog.objects.filter(action="PRICE_CREATED").exists())
        self.assertTrue(AuditLog.objects.filter(action="PRICE_CHANGED").exists())

    def test_price_form_rejects_base_above_original(self):
        from .forms import BatchPriceForm

        form = BatchPriceForm(
            data={
                "currency": "INR",
                "original_price": "500.00",
                "base_price": "900.00",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("base_price", form.errors)


class OfferFormValidationTests(PriceFixtureMixin, TestCase):
    def _form(self, **overrides):
        data = {
            "name": "Test Offer",
            "offer_code": "TESTOFF1",
            "campaign": "",
            "batch": str(self.batch.pk),
            "offer_type": InternshipOffer.OfferType.PROMOTIONAL,
            "discount_type": InternshipOffer.DiscountType.FLAT,
            "discount_value": "100.00",
            "minimum_amount": "0.00",
            "maximum_discount": "",
            "start_datetime": (NOW - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
            "end_datetime": (NOW + timedelta(days=10)).strftime("%Y-%m-%dT%H:%M"),
            "total_usage_limit": "",
            "per_student_limit": "",
            "auto_apply": "on",
            "priority": "0",
            "is_active": "on",
        }
        data.update(overrides)
        return OfferForm(data=data)

    def test_valid_offer_form(self):
        form = self._form()
        self.assertTrue(form.is_valid(), form.errors)

    def test_percentage_over_100_rejected(self):
        form = self._form(
            discount_type=InternshipOffer.DiscountType.PERCENTAGE,
            discount_value="150.00",
        )
        self.assertFalse(form.is_valid())
        self.assertIn("discount_value", form.errors)

    def test_offer_without_scope_rejected(self):
        form = self._form(batch="", campaign="")
        self.assertFalse(form.is_valid())
        self.assertIn("campaign", form.errors)

    def test_batch_campaign_mismatch_rejected(self):
        other = make_campaign(name="Other Campaign", campaign_code="OTHERC1")
        form = self._form(campaign=str(other.pk))
        self.assertFalse(form.is_valid())
        self.assertIn("campaign", form.errors)

    def test_zero_discount_rejected(self):
        form = self._form(discount_value="0.00")
        self.assertFalse(form.is_valid())
        self.assertIn("discount_value", form.errors)

    def test_end_before_start_rejected(self):
        form = self._form(
            start_datetime=(NOW + timedelta(days=10)).strftime("%Y-%m-%dT%H:%M"),
            end_datetime=(NOW - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
        )
        self.assertFalse(form.is_valid())
        self.assertIn("end_datetime", form.errors)


class PricingPermissionTests(PriceFixtureMixin, TestCase):
    def setUp(self):
        set_price(self.batch)
        self.manager = make_user("pricemgr", UserModel.Role.INTERNSHIP_OFFER_MANAGER)

    def test_anonymous_redirected_to_offer_list_login(self):
        url = reverse("pricing:offer_list")
        response = self.client.get(url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={url}")

    def test_offer_manager_can_open_price_and_offer_pages(self):
        self.client.force_login(self.manager)
        price_response = self.client.get(
            reverse("pricing:batch_price", kwargs={"pk": self.batch.pk})
        )
        self.assertEqual(price_response.status_code, 200)
        offers_response = self.client.get(reverse("pricing:offer_list"))
        self.assertEqual(offers_response.status_code, 200)

    def test_offer_manager_price_save_creates_version_and_audit(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("pricing:batch_price", kwargs={"pk": self.batch.pk}),
            {
                "currency": "INR",
                "original_price": "1500.00",
                "base_price": "1200.00",
            },
        )
        self.assertEqual(response.status_code, 302)
        current = get_active_price(self.batch, current_only=True)
        self.assertEqual(current.base_price, Decimal("1200.00"))
        self.assertEqual(BatchPrice.objects.filter(batch=self.batch).count(), 2)
        self.assertTrue(AuditLog.objects.filter(action="PRICE_CHANGED").exists())

    def test_offer_manager_can_create_offer(self):
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("pricing:offer_create"),
            {
                "name": "Manager Offer",
                "offer_code": "MGR100",
                "campaign": str(self.campaign.pk),
                "batch": "",
                "offer_type": InternshipOffer.OfferType.PROMOTIONAL,
                "discount_type": InternshipOffer.DiscountType.FLAT,
                "discount_value": "150.00",
                "minimum_amount": "0.00",
                "maximum_discount": "",
                "start_datetime": (NOW - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
                "end_datetime": (NOW + timedelta(days=20)).strftime("%Y-%m-%dT%H:%M"),
                "total_usage_limit": "",
                "per_student_limit": "",
                "auto_apply": "on",
                "priority": "3",
                "is_active": "on",
            },
        )
        self.assertRedirects(response, reverse("pricing:offer_list"))
        self.assertTrue(
            InternshipOffer.objects.filter(offer_code="MGR100").exists()
        )
        self.assertTrue(AuditLog.objects.filter(action="OFFER_CREATED").exists())

    def test_offer_toggle_flips_status_with_audit(self):
        offer = make_offer(self.batch, campaign=None)
        self.client.force_login(self.manager)
        response = self.client.post(
            reverse("pricing:offer_toggle", kwargs={"pk": offer.pk})
        )
        self.assertEqual(response.status_code, 302)
        offer.refresh_from_db()
        self.assertFalse(offer.is_active)
        self.assertTrue(
            AuditLog.objects.filter(action="OFFER_STATUS_CHANGED").exists()
        )

    def test_disallowed_roles_receive_403_on_offer_list(self):
        for role, username in (
            (UserModel.Role.ADMINISTRATOR, "padmin"),
            (UserModel.Role.ACADEMIC_CONTENT_MANAGER, "pcontent"),
            (UserModel.Role.STUDENT, "pstudent"),
        ):
            with self.subTest(role=role):
                user = make_user(username, role)
                self.client.force_login(user)
                response = self.client.get(reverse("pricing:offer_list"))
                self.assertEqual(response.status_code, 403)

    def test_student_cannot_open_price_form(self):
        student = make_user("pstudent2", UserModel.Role.STUDENT)
        self.client.force_login(student)
        response = self.client.get(
            reverse("pricing:batch_price", kwargs={"pk": self.batch.pk})
        )
        self.assertEqual(response.status_code, 403)
