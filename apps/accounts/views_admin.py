"""系统管理：用户角色、角色菜单、菜单维护。"""
from django.contrib import messages
from django.shortcuts import redirect, render

from apps.accounts.models import Menu, Role, RoleMenu, User, UserRole
from apps.accounts.permissions import role_required


@role_required("admin")
def system_index(request):
    if request.method == "POST":
        action = request.POST.get("action", "")

        if action == "user_roles":
            user = User.objects.filter(pk=request.POST.get("user")).first()
            if user:
                role_ids = request.POST.getlist("roles")
                UserRole.objects.filter(user=user).delete()
                for role_id in role_ids:
                    UserRole.objects.create(user=user, role_id=role_id)
                messages.success(request, f"{user.username} 的角色已更新")
            else:
                messages.error(request, "用户不存在")

        elif action == "role_menus":
            role = Role.objects.filter(pk=request.POST.get("role")).first()
            if role:
                menu_ids = request.POST.getlist("menus")
                RoleMenu.objects.filter(role=role).delete()
                for menu_id in menu_ids:
                    RoleMenu.objects.create(role=role, menu_id=menu_id)
                messages.success(request, f"角色「{role.name}」的菜单已更新")
            else:
                messages.error(request, "角色不存在")

        elif action == "create_menu":
            name = request.POST.get("name", "").strip()
            url_name = request.POST.get("url_name", "").strip()
            icon = request.POST.get("icon", "").strip() or "fa-circle"
            sort = request.POST.get("sort", "0") or "0"
            if not name:
                messages.error(request, "菜单名不能为空")
            else:
                Menu.objects.create(name=name, url_name=url_name, icon=icon, sort=int(sort))
                messages.success(request, f"菜单「{name}」已创建，记得给角色勾选")
        return redirect("system_index")

    users = User.objects.prefetch_related("roles").order_by("id")
    roles = Role.objects.prefetch_related("menus").order_by("id")
    menus = list(Menu.objects.order_by("sort", "id"))

    return render(
        request,
        "system_index.html",
        {
            "user_rows": [
                {"user": user, "role_ids": set(user.roles.values_list("id", flat=True))}
                for user in users
            ],
            "role_rows": [
                {"role": role, "menu_ids": set(role.menus.values_list("id", flat=True))}
                for role in roles
            ],
            "roles": roles,
            "menus": menus,
        },
    )
