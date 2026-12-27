"""用户、角色、菜单：经典五表 RBAC。"""
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """平台用户。读者用网号绑定身份，运营与管理员用账号密码登录。"""

    display_name = models.CharField(max_length=50, blank=True, verbose_name="显示名")
    net_id = models.CharField(max_length=80, blank=True, default="", verbose_name="绑定网号")

    class Meta:
        verbose_name = "用户"
        verbose_name_plural = "用户"

    @property
    def role_names(self) -> str:
        return "、".join(self.roles.values_list("name", flat=True)) or "未分配"


class Menu(models.Model):
    """侧边栏菜单项，权限的最小控制单位。"""

    name = models.CharField(max_length=50, verbose_name="菜单名")
    url_name = models.CharField(max_length=60, blank=True, verbose_name="路由名或路径")
    icon = models.CharField(max_length=40, blank=True, default="fa-circle", verbose_name="图标")
    sort = models.IntegerField(default=0, verbose_name="排序")
    is_active = models.BooleanField(default=True, verbose_name="启用")

    class Meta:
        verbose_name = "菜单"
        verbose_name_plural = "菜单"
        ordering = ["sort", "id"]

    def __str__(self) -> str:
        return self.name


class Role(models.Model):
    """角色：reader / operator / admin。"""

    name = models.CharField(max_length=50, unique=True, verbose_name="角色名")
    code = models.SlugField(max_length=30, unique=True, verbose_name="角色标识")
    description = models.CharField(max_length=200, blank=True, verbose_name="说明")
    is_active = models.BooleanField(default=True, verbose_name="启用")
    users = models.ManyToManyField(User, through="UserRole", related_name="roles", blank=True)
    menus = models.ManyToManyField(Menu, through="RoleMenu", related_name="roles", blank=True)

    class Meta:
        verbose_name = "角色"
        verbose_name_plural = "角色"
        ordering = ["id"]

    def __str__(self) -> str:
        return self.name


class UserRole(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="用户")
    role = models.ForeignKey(Role, on_delete=models.CASCADE, verbose_name="角色")

    class Meta:
        verbose_name = "用户-角色"
        verbose_name_plural = "用户-角色"
        unique_together = ("user", "role")

    def __str__(self) -> str:
        return f"{self.user.username} → {self.role.name}"


class RoleMenu(models.Model):
    role = models.ForeignKey(Role, on_delete=models.CASCADE, verbose_name="角色")
    menu = models.ForeignKey(Menu, on_delete=models.CASCADE, verbose_name="菜单")

    class Meta:
        verbose_name = "角色-菜单"
        verbose_name_plural = "角色-菜单"
        unique_together = ("role", "menu")

    def __str__(self) -> str:
        return f"{self.role.name} → {self.menu.name}"
