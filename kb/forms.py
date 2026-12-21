from django import forms

from .models import Article


class ArticleForm(forms.ModelForm):
    class Meta:
        model = Article
        fields = ("title", "content", "keywords", "is_published")
        widgets = {
            "title": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Ví dụ: Khắc phục lỗi không kết nối được Wi-Fi",
            }),
            "content": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 12,
                "placeholder": "Mô tả dấu hiệu, nguyên nhân có thể gặp và các bước kiểm tra, xử lý.",
            }),
            "keywords": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Wi-Fi, mất kết nối, mạng không dây",
            }),
            "is_published": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }
        error_messages = {
            "title": {
                "required": "Vui lòng nhập tiêu đề bài hướng dẫn.",
                "max_length": "Tiêu đề không được vượt quá 200 ký tự.",
            },
            "content": {"required": "Vui lòng nhập nội dung hướng dẫn."},
        }
