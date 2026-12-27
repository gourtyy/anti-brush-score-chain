"""初始化角色与菜单：python manage.py seed_system"""
from django.core.management.base import BaseCommand

from apps.accounts.models import Menu, Role, RoleMenu

MENUS = [
    ("工作台", "dashboard", "fa-gauge-high", 10),
    ("身份", "identity_list", "fa-id-card", 20),
    ("提交评分", "score_index", "fa-star", 30),
    ("我的评分", "my_scores", "fa-clipboard-check", 32),
    ("作品管理", "book_manage", "fa-book-open", 35),
    ("排行榜", "ranking", "fa-ranking-star", 45),
    ("聚合统计", "stats_index", "fa-chart-column", 40),
    ("攻击模拟", "attack_index", "fa-bug", 50),
    ("拦截记录", "attempts_index", "fa-triangle-exclamation", 55),
    ("系统管理", "system_index", "fa-gear", 90),
]

ROLES = {
    "reader": ("读者", "绑定网号后为自己的身份打分", ["工作台", "身份", "提交评分", "我的评分", "排行榜", "聚合统计"]),
    "operator": ("运营", "核验锚定身份、管理作品、处理拦截告警", ["工作台", "身份", "作品管理", "排行榜", "聚合统计", "拦截记录"]),
    "admin": ("管理员", "审计、配置与系统管理，不参与评分", [name for name, *_ in MENUS if name not in ("提交评分", "我的评分")]),
}


class Command(BaseCommand):
    help = "写入默认的角色、菜单与角色菜单映射（可重复执行）"

    def handle(self, *args, **options):
        Menu.objects.filter(name__in=["我的身份", "身份管理"]).delete()
        menus = {}
        for name, url_name, icon, sort in MENUS:
            menu, _ = Menu.objects.update_or_create(
                name=name, defaults={"url_name": url_name, "icon": icon, "sort": sort}
            )
            menus[name] = menu

        for code, (name, description, menu_names) in ROLES.items():
            role, _ = Role.objects.update_or_create(
                code=code, defaults={"name": name, "description": description}
            )
            for menu_name in menu_names:
                RoleMenu.objects.get_or_create(role=role, menu=menus[menu_name])
            RoleMenu.objects.filter(role=role).exclude(menu__name__in=menu_names).delete()
            self.stdout.write(f"  角色 {name}：{len(menu_names)} 个菜单")

        self.stdout.write(f"菜单 {Menu.objects.count()} 个，角色 {Role.objects.count()} 个")
