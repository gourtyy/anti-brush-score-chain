"""链与本地数据自检命令：python manage.py chain_check"""
from django.core.management.base import BaseCommand, CommandError

from apps.core.models import Book, Identity, ScoreRecord
from chain import client, service


class Command(BaseCommand):
    help = "检查 Ganache 连接、合约可用性与链上/链下数据一致性"

    def handle(self, *args, **options):
        w3 = client.get_web3()
        if not w3.is_connected():
            raise CommandError(f"无法连接 {w3.provider.endpoint_uri}，请先启动 Ganache")

        self.stdout.write("=" * 62)
        self.stdout.write(f"RPC        : {w3.provider.endpoint_uri}")
        self.stdout.write(f"chainId    : {w3.eth.chain_id}   当前区块: {w3.eth.block_number}")

        try:
            contract = client.get_contract()
        except RuntimeError as err:
            raise CommandError(str(err)) from err

        code_size = len(w3.eth.get_code(contract.address))
        self.stdout.write(f"合约地址    : {contract.address}（字节码 {code_size} 字节）")

        relayer = w3.eth.accounts[0]
        balance = w3.from_wei(w3.eth.get_balance(relayer), "ether")
        self.stdout.write(f"中继账户    : {relayer}   余额 {balance} ETH")

        self.stdout.write("-" * 62)
        self.stdout.write("数据概览")
        self.stdout.write(f"  作品 {Book.objects.count()} 本 / 身份 {Identity.objects.count()} 个"
                          f"（已锚定 {Identity.objects.filter(is_anchored=True).count()}）"
                          f" / 评分记录 {ScoreRecord.objects.count()} 条")

        books = Book.objects.all()
        if not books:
            self.stdout.write("  （暂无作品，可执行 python manage.py seed_demo 导入示例数据）")
        for book in books:
            try:
                chain_stat = service.book_stat(book)
            except Exception as err:  # noqa: BLE001
                chain_stat = {"count": "-", "sum": "-", "average": client.revert_text(err)}
            local = service.local_stat(book)
            self.stdout.write(
                f"  {book.title}：链上 笔数={chain_stat.get('count')} 总分={chain_stat.get('sum')} "
                f"均值={chain_stat.get('average')}｜链下 笔数={local['count']} "
                f"均值={local['average']} 截尾均值={local['trimmed_average']}"
            )

        self.stdout.write("=" * 62)
        self.stdout.write("自检完成")
