"""链上/链下评分对账：python manage.py reconcile_scores [--apply]"""
from django.core.management.base import BaseCommand

from chain import service


class Command(BaseCommand):
    help = "以链上 ScoreSubmitted 事件为准比对本地评分；--apply 会把缺失记录补录进本地库"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="补录链上有、本地无的评分")

    def handle(self, *args, **options):
        report = service.score_reconcile_report()
        self.stdout.write(
            f"链上评分 {report['chain_total']} 条，本地 {report['local_total']} 条"
        )

        for event in report["chain_only"]:
            identity = event["identity"].nickname if event["identity"] else "未知身份"
            book = event["book"].title if event["book"] else "未知作品"
            self.stdout.write(
                f"  链上独有：{identity} →《{book}》{event['score']} 分"
                f"（区块 {event['block']}）"
            )
        for record in report["local_only"]:
            self.stdout.write(
                f"  本地独有：{record.identity.nickname} →《{record.book.title}》"
                f"{record.score} 分（{record.nullifier[:14]}…）"
            )
        for event in report["unmapped"]:
            self.stdout.write(
                f"  无法归属：{event['nullifier'][:14]}…（身份或作品已不存在）"
            )

        if not report["chain_only"] and not report["local_only"]:
            self.stdout.write(self.style.SUCCESS("链上与本地评分一致，无需处理"))
        elif not options["apply"]:
            self.stdout.write("未加 --apply，仅做比对，不写入数据库")
        else:
            result = service.score_reconcile_apply(report)
            self.stdout.write(
                self.style.SUCCESS(
                    f"补录完成：新增 {result['created']} 条，跳过 {result['skipped']} 条"
                )
            )
