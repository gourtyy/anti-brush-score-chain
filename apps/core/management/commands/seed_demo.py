"""示例数据导入：python manage.py seed_demo [--anchor]"""
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.core.models import Book, Identity
from chain import service


class Command(BaseCommand):
    help = "导入示例作品与模拟身份；加 --anchor 会同时写入链上锚定"

    def add_arguments(self, parser):
        parser.add_argument("--anchor", action="store_true", help="同时执行链上 register")

    def handle(self, *args, **options):
        books = [
            ("星海拾遗", "陈墨", "科幻"),
            ("长夜行舟", "林晚", "悬疑"),
            ("山中有信", "苏禾", "都市"),
        ]
        identities = [
            ("读者甲", "NID-202341503-0001"),
            ("读者乙", "NID-202341503-0002"),
            ("读者丙", "NID-202341503-0003"),
        ]

        with transaction.atomic():
            for title, author, category in books:
                Book.objects.get_or_create(
                    title=title, defaults={"author": author, "category": category}
                )
            for nickname, net_id in identities:
                if Identity.objects.filter(net_id=net_id).exists():
                    continue
                draft = service.build_identity(nickname, net_id)
                Identity.objects.create(
                    nickname=draft.nickname,
                    net_id=draft.net_id,
                    anchor_hash=draft.anchor_hash,
                    commitment=draft.commitment,
                    address=draft.address,
                    provider=draft.provider,
                )

        self.stdout.write(f"作品 {Book.objects.count()} 本，身份 {Identity.objects.count()} 个")

        if options["anchor"]:
            for identity in Identity.objects.filter(is_anchored=False):
                try:
                    result = service.register_identity(identity)
                    self.stdout.write(f"  {identity.nickname} 已锚定：{result['tx_hash']}")
                except Exception as err:  # noqa: BLE001
                    self.stdout.write(f"  {identity.nickname} 锚定失败：{err}")
