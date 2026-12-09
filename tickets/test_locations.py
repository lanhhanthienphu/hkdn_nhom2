"""Catalog selection and compatibility with the existing text-location form."""

from django import forms
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .forms import TicketEditForm, TicketForm
from .locations import format_location, load_locations
from .models import Ticket


class LocationPayload:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        rooms = load_locations()["rooms"]
        cls.room = rooms[0]
        cls.other_room = next(
            room for room in rooms
            if room["building_id"] != cls.room["building_id"]
        )
        cls.location = format_location(cls.room["building_id"], cls.room["id"])

    def data(self, **changes):
        return {
            "title": "Không kết nối được mạng trong phòng học",
            "category": "network",
            "priority": "normal",
            "description": "Mất kết nối từ đầu giờ học, đã thử kết nối lại.",
            "building": str(self.room["building_id"]),
            "location": self.location,
            **changes,
        }


class LocationFormTests(LocationPayload, SimpleTestCase):
    def test_new_form_has_required_catalog_selects(self):
        form = TicketForm()
        for name in ("building", "location"):
            self.assertTrue(form.fields[name].required)
            self.assertIsInstance(form.fields[name].widget, forms.Select)

    def test_matching_building_and_room_are_valid(self):
        form = TicketForm(self.data())
        self.assertTrue(form.is_valid(), form.errors.as_json())
        self.assertEqual(form.cleaned_data["location"], self.location)

    def test_room_from_another_building_is_rejected(self):
        form = TicketForm(self.data(building=str(self.other_room["building_id"])))
        self.assertFalse(form.is_valid())
        self.assertIn("location", form.errors)

    def test_blank_building_does_not_fall_back_to_text_mode(self):
        for location in (self.location, "A.201"):
            with self.subTest(location=location):
                form = TicketForm(self.data(building="", location=location))
                self.assertFalse(form.is_valid())
                self.assertIn("building", form.errors)

    def test_unknown_building_is_rejected(self):
        form = TicketForm(self.data(building="not-a-building"))
        self.assertFalse(form.is_valid())
        self.assertIn("building", form.errors)

    def test_arbitrary_text_is_rejected_when_building_is_submitted(self):
        form = TicketForm(self.data(location="Vị trí không có trong danh mục"))
        self.assertFalse(form.is_valid())
        self.assertIn("location", form.errors)

    def test_missing_room_is_rejected(self):
        data = self.data()
        data.pop("location")
        form = TicketForm(data)
        self.assertFalse(form.is_valid())
        self.assertIn("location", form.errors)

    def test_existing_text_location_payload_still_validates(self):
        data = self.data(location="B.102")
        data.pop("building")
        form = TicketForm(data)
        self.assertTrue(form.is_valid(), form.errors.as_json())
        self.assertEqual(form.cleaned_data["location"], "B.102")
        self.assertIsInstance(form.fields["location"].widget, forms.Select)

    def test_legacy_location_preserves_original_length_limit(self):
        for length, valid in ((100, True), (101, False)):
            with self.subTest(length=length):
                data = self.data(location="x" * length)
                data.pop("building")
                form = TicketForm(data)
                self.assertEqual(form.is_valid(), valid)
                if not valid:
                    self.assertIn("location", form.errors)

    def test_legacy_location_remains_required_and_stripped(self):
        for value in ("", "   "):
            with self.subTest(value=value):
                data = self.data(location=value)
                data.pop("building")
                form = TicketForm(data)
                self.assertFalse(form.is_valid())
                self.assertIn("location", form.errors)
        data = self.data(location="  B.102  ")
        data.pop("building")
        form = TicketForm(data)
        self.assertTrue(form.is_valid(), form.errors.as_json())
        self.assertEqual(form.cleaned_data["location"], "B.102")

    def test_form_prefix_is_respected_in_both_request_shapes(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                data = self.data(location="B.102" if legacy else self.location)
                if legacy:
                    data.pop("building")
                data = {"ticket-" + key: value for key, value in data.items()}
                form = TicketForm(data, prefix="ticket")
                self.assertTrue(form.is_valid(), form.errors.as_json())
        data = {"ticket-" + key: value for key, value in self.data(building="").items()}
        form = TicketForm(data, prefix="ticket")
        self.assertFalse(form.is_valid())
        self.assertIn("building", form.errors)

    def test_edit_prefills_a_saved_catalog_building(self):
        form = TicketEditForm(initial={"location": self.location})
        self.assertEqual(form["building"].value(), str(self.room["building_id"]))
        self.assertEqual(form["location"].value(), self.location)

    def test_edit_can_keep_only_its_trusted_saved_legacy_location(self):
        initial = {"location": "Phòng Lab cũ"}
        form = TicketEditForm(
            self.data(building="legacy", location=initial["location"]),
            initial=initial,
        )
        self.assertTrue(form.is_valid(), form.errors.as_json())
        self.assertEqual(form.cleaned_data["location"], initial["location"])
        form = TicketEditForm(
            self.data(building="legacy", location="Phòng khác được chèn vào"),
            initial=initial,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("location", form.errors)

    def test_create_cannot_claim_a_legacy_choice_from_initial_or_post(self):
        form = TicketForm(
            self.data(building="legacy", location="Phòng được chèn vào"),
            initial={"location": "Phòng được chèn vào"},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("building", form.errors)

    def test_edit_can_move_from_legacy_to_a_catalog_room(self):
        form = TicketEditForm(self.data(), initial={"location": "Phòng Lab cũ"})
        self.assertTrue(form.is_valid(), form.errors.as_json())
        self.assertEqual(form.cleaned_data["location"], self.location)


@override_settings(
    FRONTEND_DEMO_ENABLED=None,
    MAILERS={"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}},
)
class LocationViewTests(LocationPayload, TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="location-owner")
        self.client.force_login(self.user)

    def test_catalog_post_saves_and_edit_prefills_the_selected_room(self):
        response = self.client.post(reverse("tickets:create"), self.data())
        self.assertEqual(response.status_code, 302)
        ticket = Ticket.objects.get()
        self.assertEqual(ticket.location, self.location)
        self.assertEqual(ticket.created_by, self.user)
        edit = self.client.get(reverse("tickets:edit", args=[ticket.pk]))
        self.assertEqual(edit.status_code, 200)
        self.assertEqual(edit.context["form"]["building"].value(), str(self.room["building_id"]))
        self.assertEqual(edit.context["form"]["location"].value(), self.location)

    def test_mismatched_catalog_post_does_not_create_a_ticket(self):
        response = self.client.post(
            reverse("tickets:create"),
            self.data(building=str(self.other_room["building_id"])),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("location", response.context["form"].errors)
        self.assertFalse(Ticket.objects.exists())

    def test_old_text_post_still_saves_the_original_location(self):
        data = self.data(location="B.102")
        data.pop("building")
        response = self.client.post(reverse("tickets:create"), data)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Ticket.objects.get().location, "B.102")

    def test_new_blank_building_post_cannot_use_legacy_compatibility(self):
        response = self.client.post(
            reverse("tickets:create"), self.data(building="", location="B.102"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("building", response.context["form"].errors)
        self.assertFalse(Ticket.objects.exists())
