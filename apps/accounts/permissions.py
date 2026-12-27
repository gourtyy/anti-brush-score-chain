"""菜单权限查询与角色校验装饰器。"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from apps.accounts.models import Menu


def allowed_menus(user):
    """按角色取菜单并集；超级管理员使用 admin 角色的菜单配置。"""
    menus = Menu.objects.filter(is_active=True)
    if not user.is_authenticated:
        return menus.none()
    if user.is_superuser:
        return menus.filter(roles__code="admin").distinct()
    return menus.filter(roles__users=user).distinct()


def has_role(user, *codes) -> bool:
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    return user.roles.filter(code__in=codes, is_active=True).exists()


def role_required(*codes):
    """限定角色访问，越权返回 403 页面。"""

    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(request, *args, **kwargs):
            if has_role(request.user, *codes):
                return view(request, *args, **kwargs)
            return render(request, "403.html", status=403)

        return wrapper

    return decorator
