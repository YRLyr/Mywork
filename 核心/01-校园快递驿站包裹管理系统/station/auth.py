"""Staff authentication, separate from student recipient records in MySQL."""
from __future__ import annotations

import logging

from django.contrib.auth import login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

logger = logging.getLogger("station.business")


def operator_name(request) -> str:
    """Use the authenticated account as the audit identity; never trust POST values."""
    return request.user.get_username()[:50]


def safe_next(request) -> str:
    target = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return reverse("station:dashboard")


@never_cache
@require_http_methods(["GET", "POST"])
def login_view(request):
    target = safe_next(request)
    if request.user.is_authenticated and request.user.is_active and request.user.is_staff:
        return redirect(target)

    form = AuthenticationForm(request, data=request.POST if request.method == "POST" else None)
    if request.method == "POST":
        if form.is_valid():
            user = form.get_user()
            if user.is_staff:
                login(request, user)
                logger.info("operation=login outcome=success user_id=%s", user.pk)
                return redirect(target)
            form.add_error(None, "该账号没有工作人员访问权限。")
        logger.warning("operation=login outcome=rejected")

    return render(request, "station/login.html", {"title": "工作人员登录", "form": form, "next": target})


@never_cache
@require_POST
def logout_view(request):
    user_id = request.user.pk if request.user.is_authenticated else None
    logout(request)
    logger.info("operation=logout outcome=success user_id=%s", user_id)
    return redirect("station:login")
