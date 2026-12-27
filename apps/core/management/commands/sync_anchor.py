"""对齐身份锚定状态：链上已注册的补记本地，未注册的可选择补发交易。

用法：
    python manage.py sync_anchor            # 同步已存在的 + 补发缺失的
    python manage.py sync_anchor --dry-run  # 只看差异，不发交易不改库
    python manage.py sync_anchor --no-send  # 只同步已存在的，缺失的跳过
"""
from django.core.management.base import BaseCommand
from web3 import Web3

from apps.core.models import Identity
from chain import client, service

ZERO_ADDRESS = "0x0000000000000000000000000000000000000000"


class Command(BaseCommand):
    help = "对齐链上与本地库的身份锚定状态"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="只检查，不发交易也不改库")
        parser.add_argument("--no-send", action="store_true", help="只同步链上已存在的身份")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        no_send = options["no_send"]
        contract = client.get_contract()

        pending = Identity.objects.filter(is_anchored=False).order_by("pk")
        self.stdout.write(f"待检查身份：{pending.count()} 个，合约 {contract.address}")

        synced = sent = skipped = conflicts = 0
        for identity in pending:
            anchor_hash = Web3.to_bytes(hexstr=identity.anchor_hash)
            owner = contract.functions.anchors(anchor_hash).call()
            account = client.account_for(anchor_hash)

            if owner != ZERO_ADDRESS:
                if owner.lower() != account.address.lower():
                    self.stdout.write(
                        self.style.WARNING(
                            f"  冲突 {identity.nickname}：链上绑定的是 {owner}，与本地地址不一致"
                        )
                    )
                    conflicts += 1
                    continue
                if dry_run:
                    self.stdout.write(f"  可同步 {identity.nickname}：链上已注册")
                else:
                    identity.is_anchored = True
                    identity.save(update_fields=["is_anchored"])
                    self.stdout.write(self.style.SUCCESS(f"  已同步 {identity.nickname}"))
                synced += 1
            else:
                if dry_run or no_send:
                    self.stdout.write(f"  待注册 {identity.nickname}：链上无记录")
                    skipped += 1
                    continue
                try:
                    result = service.register_identity(identity)
                except Exception as err:  # noqa: BLE001
                    self.stdout.write(self.style.ERROR(f"  失败 {identity.nickname}：{err}"))
                    conflicts += 1
                else:
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"  已注册 {identity.nickname}：{result['tx_hash'][:16]}…"
                        )
                    )
                    sent += 1

        self.stdout.write(
            f"完成：同步 {synced}，新注册 {sent}，跳过 {skipped}，异常 {conflicts}"
        )
