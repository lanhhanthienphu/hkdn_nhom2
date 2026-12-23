from django import forms
from django.utils.translation import gettext_lazy as _
from .locations import load_locations, get_building_choices, format_location

from .attachment_validators import (
    ATTACHMENT_EXTENSIONS,
    MAX_ATTACHMENT_BYTES,
    validate_attachment,
)
from .models import Ticket


class LocationFormMixin:
    keep_legacy_location = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Requests from the existing text-location form have no building key.
        # Keep that public contract; a submitted building (even blank) always
        # opts into the new catalog validation below.
        original_location_field = self.fields["location"]
        self._legacy_location_post = (
            self.is_bound and self.add_prefix("building") not in self.data
        )

        buildings = get_building_choices()
        self.location_options = [
            {
                "building_id": str(room["building_id"]),
                "value": format_location(room["building_id"], room["id"]),
                "label": f'{room["code"]} · {room["name"]}',
            }
            for room in load_locations()["rooms"]
        ]

        self._location_buildings = {
            item["value"]: item["building_id"]
            for item in self.location_options
        }

        existing = str(self.initial.get("location") or "")

        # Cho phép giữ vị trí của ticket cũ chưa khớp danh mục.
        if (
            self.keep_legacy_location
            and existing
            and existing not in self._location_buildings
        ):
            buildings.append(("legacy", "Giữ vị trí đã lưu"))
            self.location_options.append({
                "building_id": "legacy",
                "value": existing,
                "label": existing,
            })
            self._location_buildings[existing] = "legacy"

        self.initial.setdefault(
            "building",
            self._location_buildings.get(existing, ""),
        )

        self.fields["building"] = forms.ChoiceField(
            label=_("Tòa nhà"),
            choices=buildings,
            required=not self._legacy_location_post,
            widget=forms.Select(attrs={
                "class": "form-select",
                "data-building-select": "",
            }),
        )

        self.fields["location"] = forms.ChoiceField(
            label=_("Phòng học"),
            choices=[("", _("Chọn phòng học"))] + [
                (item["value"], item["label"])
                for item in self.location_options
            ],
            widget=forms.Select(attrs={
                "class": "form-select",
                "data-room-select": "",
            }),
        )

        if self._legacy_location_post:
            # Retain required/max_length/strip validation of the original
            # CharField. Keep a select widget so error responses still render
            # correctly with the location picker JavaScript.
            original_location_field.widget = self.fields["location"].widget
            self.fields["location"] = original_location_field

    def clean(self):
        cleaned = super().clean()
        building = cleaned.get("building")
        location = cleaned.get("location")

        if not self._legacy_location_post and building and location:
            if self._location_buildings.get(location) != building:
                self.add_error(
                    "location",
                    _("Phòng học không thuộc tòa nhà đã chọn."),
                )

        return cleaned


class IncidentLookupForm(LocationFormMixin, forms.Form):
    category = forms.ChoiceField(choices=Ticket.CATEGORY_CHOICES)
    location = forms.CharField(max_length=100)


class TicketForm(LocationFormMixin, forms.Form):
    title = forms.CharField(
        label=_('Tiêu đề sự cố'), min_length=5, max_length=150,
        help_text=_('Mô tả ngắn gọn vấn đề bạn gặp (5–150 ký tự).'),
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('Ví dụ: Không kết nối được Wi-Fi tại phòng A.201')}))
    category = forms.ChoiceField(
        label=_('Nhóm sự cố'), choices=[('', _('Chọn nhóm sự cố'))] + Ticket.CATEGORY_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'}))
    priority = forms.ChoiceField(
        label=_('Độ ưu tiên'), choices=Ticket.PRIORITY_CHOICES, required=False,
        widget=forms.Select(attrs={'class': 'form-select'}))
    location = forms.CharField(
        label=_('Phòng / vị trí xảy ra sự cố'), max_length=100,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': _('Ví dụ: Tòa A, phòng A.201')}))
    description = forms.CharField(
        label=_('Mô tả chi tiết'), min_length=20, max_length=5000,
        help_text=_('Nêu thời điểm xảy ra lỗi, thiết bị, mức độ ảnh hưởng và những cách bạn đã thử (ít nhất 20 ký tự).'),
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 6, 'data-character-count': '',
                                    'placeholder': _('Sự cố bắt đầu khi nào? Bạn nhìn thấy thông báo lỗi gì?')}))
    attachment = forms.FileField(
        label=_('File đính kèm'), required=False,
        help_text=_('Chọn 1 file JPG, PNG, PDF, TXT hoặc LOG; tối đa 10 MB.'),
        widget=forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': '.jpg,.jpeg,.png,.pdf,.txt,.log',
                                              'data-max-bytes': MAX_ATTACHMENT_BYTES}))

    def __init__(self, *args, demo_mode=False, **kwargs):
        super().__init__(*args, **kwargs)
        if demo_mode:
            self.fields['attachment'].help_text = f"{self.fields['attachment'].help_text} {_('Bản xem thử chỉ ghi nhận tên và dung lượng, chưa lưu nội dung file.')}"
        for field in self.fields.values():
            field.error_messages.update({
                'required': _('Vui lòng nhập hoặc chọn thông tin này.'),
                'min_length': _('Vui lòng nhập ít nhất %(limit_value)s ký tự.'),
                'max_length': _('Chỉ được nhập tối đa %(limit_value)s ký tự.'),
                'invalid_choice': _('Lựa chọn không hợp lệ. Vui lòng chọn lại.'),
            })

    def clean_attachment(self):
        attachment = self.cleaned_data.get('attachment')
        if attachment:
            validate_attachment(attachment)
        return attachment


class TicketEditForm(LocationFormMixin, forms.Form):
    keep_legacy_location = True
    title = forms.CharField(
        label=_('Tiêu đề sự cố'), min_length=5, max_length=150,
        help_text=_('Mô tả ngắn gọn vấn đề bạn gặp (5–150 ký tự).'),
        widget=forms.TextInput(attrs={'class': 'form-control'}))
    category = forms.ChoiceField(
        label=_('Nhóm sự cố'), choices=Ticket.CATEGORY_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'}))
    priority = forms.ChoiceField(
        label=_('Độ ưu tiên'), choices=Ticket.PRIORITY_CHOICES, required=False,
        widget=forms.Select(attrs={'class': 'form-select'}))
    location = forms.CharField(
        label=_('Phòng / vị trí xảy ra sự cố'), max_length=100,
        widget=forms.TextInput(attrs={'class': 'form-control'}))
    description = forms.CharField(
        label=_('Mô tả chi tiết'), min_length=20, max_length=5000,
        help_text=_('Nêu thời điểm xảy ra lỗi, thiết bị, mức độ ảnh hưởng và những cách bạn đã thử (ít nhất 20 ký tự).'),
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 6, 'data-character-count': ''}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.error_messages.update({
                'required': _('Vui lòng nhập hoặc chọn thông tin này.'),
                'min_length': _('Vui lòng nhập ít nhất %(limit_value)s ký tự.'),
                'max_length': _('Chỉ được nhập tối đa %(limit_value)s ký tự.'),
                'invalid_choice': _('Lựa chọn không hợp lệ. Vui lòng chọn lại.'),
            })


class ReplyForm(forms.Form):
    content = forms.CharField(
        label=_('Thêm phản hồi'), min_length=3, max_length=2000,
        error_messages={'required': _('Vui lòng nhập nội dung phản hồi.'),
                        'min_length': _('Phản hồi cần ít nhất 3 ký tự.'),
                        'max_length': _('Phản hồi chỉ được dài tối đa 2.000 ký tự.')},
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 4,
                                    'placeholder': _('Bổ sung thông tin hoặc trao đổi về sự cố…')}))
