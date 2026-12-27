from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from apps.accounts.models import Menu, Role, RoleMenu, User, UserRole


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "display_name", "net_id", "role_names", "is_staff", "is_active")
    fieldsets = BaseUserAdmin.fieldsets + (("平台信息", {"fields": ("display_name", "net_id")}),)
    search_fields = ("username", "display_name", "net_id")


class RoleMenuInline(admin.TabularInline):
    model = RoleMenu
    extra = 1


class UserRoleInline(admin.TabularInline):
    model = UserRole
    extra = 1


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "is_active", "menu_count", "user_count")
    inlines = [RoleMenuInline, UserRoleInline]

    @admin.display(description="菜单数")
    def menu_count(self, obj):
        return obj.menus.count()

    @admin.display(description="用户数")
    def user_count(self, obj):
        return obj.users.count()


@admin.register(Menu)
class MenuAdmin(admin.ModelAdmin):
    list_display = ("name", "url_name", "icon", "sort", "is_active")
    list_editable = ("sort", "is_active")


admin.site.register(UserRole)
admin.site.register(RoleMenu)
