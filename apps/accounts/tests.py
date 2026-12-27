"""账号与权限回归测试：注册事务、角色菜单、越权拦截。

运行：python manage.py test apps.accounts
"""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.accounts.models import Menu, Role, RoleMenu, UserRole
from apps.accounts.permissions import allowed_menus
from apps.core.models import AnchorVerifyLog, Identity

User = get_user_model()


def setup_rbac():
    """按 seed_system 的口径建角色与菜单映射。"""
    menus = {}
    for name, url_name, sort in [
        ("工作台", "dashboard", 10),
        ("身份", "identity_list", 20),
        ("提交评分", "score_index", 30),
        ("我的评分", "my_scores", 32),
        ("作品管理", "book_manage", 35),
        ("攻击模拟", "attack_index", 50),
        ("系统管理", "system_index", 90),
    ]:
        menus[name] = Menu.objects.create(name=name, url_name=url_name, sort=sort)

    roles = {
        "reader": Role.objects.create(name="读者", code="reader"),
        "operator": Role.objects.create(name="运营", code="operator"),
        "admin": Role.objects.create(name="管理员", code="admin"),
    }
    mapping = {
        "reader": ["工作台", "身份", "提交评分", "我的评分"],
        "operator": ["工作台", "身份", "作品管理"],
        "admin": ["工作台", "身份", "作品管理", "攻击模拟", "系统管理"],
    }
    for code, names in mapping.items():
        for name in names:
            RoleMenu.objects.create(role=roles[code], menu=menus[name])

    return {"menus": menus, **roles}


class RegisterTests(TestCase):
    """注册即绑定身份，且四步写入必须原子。"""

    def setUp(self):
        self.rbac = setup_rbac()
        self.payload = {
            "username": "newreader",
            "password": "reader123456",
            "password2": "reader123456",
            "display_name": "新读者",
            "net_id": "NID-REG-T-0001",
        }

    def test_register_creates_user_role_identity_and_log(self):
        resp = self.client.post("/accounts/register/", self.payload)
        self.assertEqual(resp.status_code, 302)
        user = User.objects.get(username="newreader")
        self.assertTrue(user.roles.filter(code="reader").exists())
        identity = user.identities.get()
        self.assertEqual(identity.net_id, "NID-REG-T-0001")
        self.assertFalse(identity.is_anchored)
        self.assertTrue(AnchorVerifyLog.objects.filter(net_id="NID-REG-T-0001").exists())

    def test_register_rolls_back_when_verify_fails(self):
        with patch(
            "apps.accounts.views.service.build_identity",
            side_effect=RuntimeError("核验服务不可用"),
        ):
            resp = self.client.post("/accounts/register/", self.payload)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(User.objects.filter(username="newreader").exists())
        self.assertFalse(Identity.objects.filter(net_id="NID-REG-T-0001").exists())
        self.assertFalse(AnchorVerifyLog.objects.filter(net_id="NID-REG-T-0001").exists())

    def test_weak_password_rejected(self):
        payload = dict(self.payload, password="123456", password2="123456")
        resp = self.client.post("/accounts/register/", payload)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(User.objects.filter(username="newreader").exists())


class MenuPermissionTests(TestCase):
    """菜单可见性与后端越权拦截。"""

    def setUp(self):
        self.rbac = setup_rbac()
        self.reader = User.objects.create_user(username="reader", password="reader123456")
        UserRole.objects.create(user=self.reader, role=self.rbac["reader"])
        self.operator = User.objects.create_user(username="operator", password="operator123")
        UserRole.objects.create(user=self.operator, role=self.rbac["operator"])
        self.admin = User.objects.create_user(username="boss", password="boss12345")
        UserRole.objects.create(user=self.admin, role=self.rbac["admin"])
        self.superuser = User.objects.create_superuser(
            username="root", password="root12345", email=""
        )

    def menu_names(self, user):
        return set(allowed_menus(user).values_list("name", flat=True))

    def test_reader_menus(self):
        self.assertEqual(
            self.menu_names(self.reader), {"工作台", "身份", "提交评分", "我的评分"}
        )

    def test_operator_menus(self):
        self.assertEqual(self.menu_names(self.operator), {"工作台", "身份", "作品管理"})

    def test_admin_has_no_scoring_menus(self):
        names = self.menu_names(self.admin)
        self.assertNotIn("提交评分", names)
        self.assertNotIn("我的评分", names)
        self.assertIn("系统管理", names)

    def test_superuser_follows_admin_menu_config(self):
        self.assertEqual(self.menu_names(self.superuser), self.menu_names(self.admin))

    def test_reader_backend_pages_forbidden(self):
        self.client.force_login(self.reader)
        for url in ("/books/", "/attempts/", "/system/", "/attack/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_operator_can_manage_books_but_not_system(self):
        self.client.force_login(self.operator)
        self.assertEqual(self.client.get("/books/").status_code, 200)
        self.assertEqual(self.client.get("/system/").status_code, 403)
