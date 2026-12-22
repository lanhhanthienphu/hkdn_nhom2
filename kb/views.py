from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from .forms import ArticleForm
from .models import Article
from .permissions import can_manage_articles


@login_required
@never_cache
@require_safe
def article_list(request):
    query = request.GET.get("q", "").strip()
    can_manage = can_manage_articles(request.user)

    articles = Article.objects.all().order_by("-created_at", "-pk")
    if not can_manage:
        articles = articles.filter(is_published=True)

    if query:
        articles = articles.filter(
            Q(title__icontains=query)
            | Q(content__icontains=query)
            | Q(keywords__icontains=query)
        )

    paginator = Paginator(articles, 6)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return render(
        request,
        "kb/article_list.html",
        {
            "articles": page_obj,
            "page_obj": page_obj,
            "query": query,
            "can_manage_articles": can_manage,
        },
    )


@login_required
@never_cache
@require_safe
def article_detail(request, pk):
    can_manage = can_manage_articles(request.user)
    articles = Article.objects.all()
    if not can_manage:
        articles = articles.filter(is_published=True)
    article = get_object_or_404(articles, pk=pk)

    return render(
        request,
        "kb/article_detail.html",
        {"article": article, "can_manage_articles": can_manage},
    )


def _article_form(request, article=None):
    form = ArticleForm(
        request.POST if request.method == "POST" else None,
        instance=article,
    )
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        if saved.is_published:
            messages.success(request, _("Đã lưu và xuất bản bài hướng dẫn."))
        else:
            messages.success(request, _("Đã lưu bài hướng dẫn dưới dạng bản nháp."))
        return redirect("kb:article_detail", pk=saved.pk)

    return render(
        request,
        "kb/article_form.html",
        {"form": form, "article": article},
    )


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def article_create(request):
    if not can_manage_articles(request.user):
        raise PermissionDenied("Chỉ quản trị viên được tạo bài hướng dẫn.")
    return _article_form(request)


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def article_edit(request, pk):
    if not can_manage_articles(request.user):
        raise PermissionDenied("Chỉ quản trị viên được chỉnh sửa bài hướng dẫn.")
    article = get_object_or_404(Article, pk=pk)
    return _article_form(request, article)
