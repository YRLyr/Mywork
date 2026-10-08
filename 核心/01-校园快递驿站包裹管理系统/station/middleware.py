"""Restrict every management page and JSON endpoint to active staff accounts."""
from django.contrib.auth.views import redirect_to_login
from django.http import JsonResponse
from django.urls import reverse
from django.utils.deprecation import MiddlewareMixin


class StaffAccessMiddleware(MiddlewareMixin):
    def process_view(self, request, view_func, view_args, view_kwargs):
        match = request.resolver_match
        if not match or "station" not in match.namespaces or match.url_name in {"login", "logout"}:
            return None
        if request.user.is_authenticated and request.user.is_active and request.user.is_staff:
            return None
        if request.path.startswith("/api/"):
            return JsonResponse(
                {"ok": False, "message": "请使用工作人员账号登录后访问。", "login_url": reverse("station:login")},
                status=403 if request.user.is_authenticated else 401,
            )
        return redirect_to_login(request.get_full_path(), reverse("station:login"))

    def process_response(self, request, response):
        match = getattr(request, "resolver_match", None)
        if match and "station" in match.namespaces:
            response["Cache-Control"] = "no-store, private, max-age=0"
        return response
