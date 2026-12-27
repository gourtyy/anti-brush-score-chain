"""页面视图：身份锚定模拟、打分与去重。"""
import csv
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.permissions import has_role, role_required
from apps.core import attack
from apps.core.models import (
    AnchorVerifyLog,
    AttackRun,
    AttemptLog,
    Book,
    Identity,
    ScoreRecord,
)
from chain import service


def _is_admin(user) -> bool:
    """管理员：超级用户或拥有 admin 角色。"""
    return user.is_superuser or user.roles.filter(code="admin", is_active=True).exists()


@login_required
def dashboard(request):
    """工作台：核心指标与最近动态。读者不展示平台内部运营数据。"""
    can_view_ops = has_role(request.user, "admin", "operator")
    metrics = [
        ("作品", Book.objects.count(), "fa-book"),
        ("评分记录", ScoreRecord.objects.count(), "fa-star"),
        ("拦截次数", AttemptLog.objects.count(), "fa-ban"),
    ]
    if can_view_ops:
        metrics[1:1] = [
            ("身份", Identity.objects.filter(is_active=True).count(), "fa-id-card"),
            (
                "已锚定",
                Identity.objects.filter(is_active=True, is_anchored=True).count(),
                "fa-link",
            ),
        ]
        metrics.append(("攻击模拟", AttackRun.objects.count(), "fa-bug"))

    recent_scores = ScoreRecord.objects.select_related("identity", "book")
    if not can_view_ops:
        recent_scores = recent_scores.filter(identity__user=request.user)

    return render(
        request,
        "dashboard.html",
        {
            "metrics": metrics,
            "can_view_ops": can_view_ops,
            "recent_scores": recent_scores[:6],
            "recent_runs": AttackRun.objects.select_related("book")[:5] if can_view_ops else [],
        },
    )


def _can_manage_identity(user) -> bool:
    """锚定属于平台运营操作，仅运营与管理员可用；身份本身只能由读者本人注册产生。"""
    return _is_admin(user) or has_role(user, "operator")


@login_required
def identity_list(request):
    """身份列表。读者只读自己的身份；运营与管理员可锚定，不提供代建入口。"""
    can_manage = _can_manage_identity(request.user)

    if request.method == "POST":
        messages.error(request, "身份只能由读者本人在注册页核验网号后生成，平台不代建")
        return redirect("identity_list")

    identities = Identity.objects.filter(is_active=True).order_by("is_anchored", "-created_at")
    if not can_manage:
        identities = identities.filter(user=request.user)

    verify_logs = AnchorVerifyLog.objects.all()
    if not can_manage:
        verify_logs = verify_logs.filter(net_id__in=identities.values_list("net_id", flat=True))

    return render(
        request,
        "identity_list.html",
        {
            "identities": identities,
            "anchored_count": identities.filter(is_anchored=True).count(),
            "total_count": identities.count(),
            "can_manage": can_manage,
            "verify_logs": verify_logs[:20],
            "verify_total": verify_logs.count(),
        },
    )


@login_required
def identity_anchor(request, pk: int):
    """把身份写入合约（register）。仅运营与管理员可执行。"""
    if request.method != "POST":
        return redirect("identity_list")
    if not _can_manage_identity(request.user):
        return render(request, "403.html", status=403)

    identity = get_object_or_404(Identity, pk=pk)
    if identity.is_anchored:
        messages.info(request, f"{identity.nickname} 已经锚定过了")
        return redirect("identity_list")

    try:
        result = service.register_identity(identity)
    except service.BusinessError as err:
        messages.error(request, f"锚定失败：{err}")
    except Exception as err:  # noqa: BLE001
        messages.error(request, f"锚定异常：{err}")
    else:
        if result.get("recovered"):
            messages.success(
                request, f"{identity.nickname} 此前已在链上完成锚定，已同步本地状态"
            )
        else:
            messages.success(
                request,
                f"{identity.nickname} 锚定成功，交易 {result['tx_hash']}（区块 {result['block']}）",
            )
    return redirect("identity_list")


@login_required
def my_scores(request):
    """我的评分：只看当前账号自己身份的评分记录。"""
    identities = Identity.objects.filter(user=request.user)

    records = (
        ScoreRecord.objects.filter(identity__in=identities)
        .select_related("identity", "book")
        .order_by("-created_at")
    )
    scores = list(records.values_list("score", flat=True))
    summary = {
        "count": len(scores),
        "average": round(sum(scores) / len(scores), 2) if scores else 0,
        "books": len({book_id for book_id in records.values_list("book_id", flat=True)}),
    }
    page = Paginator(records, 15).get_page(request.GET.get("page"))
    return render(
        request,
        "my_scores.html",
        {"page": page, "summary": summary, "has_identity": identities.exists()},
    )


@login_required
def score_index(request):
    """打分页：选择身份与作品提交评分，重复提交由合约拦截。"""
    is_admin = _is_admin(request.user)
    if request.method == "POST":
        identity_id = request.POST.get("identity", "")
        book_id = request.POST.get("book", "")
        raw_score = request.POST.get("score", "")

        try:
            score = int(raw_score)
            identity = Identity.objects.get(pk=identity_id)
            book = Book.objects.get(pk=book_id)
        except (ValueError, Identity.DoesNotExist, Book.DoesNotExist):
            messages.error(request, "请选择有效的身份、作品和分数")
            return redirect("score_index")

        if identity.user_id != request.user.id:
            return render(request, "403.html", status=403)
        if not book.is_active:
            messages.error(request, f"《{book.title}》已下架，不能评分")
            return redirect("score_index")
        if not identity.is_anchored:
            messages.error(request, f"{identity.nickname} 尚未完成链上锚定，无法打分")
            return redirect("score_index")

        existing = ScoreRecord.objects.filter(identity=identity, book=book).first()
        if existing:
            AttemptLog.objects.create(
                kind=AttemptLog.KIND_REPLAY,
                identity=identity,
                book=book,
                reason="你已经为这本书打过分了（本地预检拦截）",
            )
            messages.warning(
                request,
                f"{identity.nickname} 已经为《{book.title}》打过分了（{existing.score} 分），无需重复提交",
            )
            return redirect("score_index")

        try:
            record = service.submit_score(identity, book, score)
        except service.BusinessError as err:
            messages.warning(request, f"{identity.nickname} →《{book.title}》：{err}")
        except Exception as err:  # noqa: BLE001
            messages.error(request, f"提交异常：{err}")
        else:
            messages.success(
                request,
                f"{identity.nickname} →《{book.title}》{record.score} 分已上链，"
                f"交易 {record.tx_hash}（区块 {record.block_number}）",
            )
        return redirect("score_index")

    books = list(Book.objects.filter(is_active=True).order_by("pk"))
    book_stats = service.local_stats(books)
    for book in books:
        book.stat = book_stats[book.pk]

    identities = Identity.objects.filter(user=request.user, is_anchored=True).order_by("pk")

    voted = {}
    for row in ScoreRecord.objects.filter(identity__in=identities).values(
        "identity_id", "book_id", "score"
    ):
        voted.setdefault(str(row["identity_id"]), {})[str(row["book_id"])] = row["score"]

    records = (
        ScoreRecord.objects.select_related("identity", "book").order_by("-created_at")
    )
    if not is_admin:
        records = records.filter(identity__in=identities)

    blocked = AttemptLog.objects.select_related("identity", "book").filter(
        identity__in=identities
    )[:10]

    return render(
        request,
        "score_index.html",
        {
            "identities": identities,
            "books": books,
            "voted": voted,
            "page": Paginator(records, 15).get_page(request.GET.get("page")),
            "blocked": blocked,
        },
    )


@login_required
def stats_index(request):
    """聚合展示：每本书的分数分布、简单均值与截尾均值对比。"""
    books = list(Book.objects.order_by("pk"))
    palette = ["#02743B", "#0FDC78", "#80C1FF", "#B4FDD9"]
    rows, datasets = [], []
    local_stats = service.local_stats(books)
    chain_ok = True
    try:
        mapped_counts = service.mapped_chain_counts()
    except Exception:  # noqa: BLE001
        mapped_counts, chain_ok = {}, False
    chain_stats = service.book_stats(books)

    for index, book in enumerate(books):
        local = local_stats[book.pk]
        rows.append(
            {
                "book": book,
                "local": local,
                "chain": chain_stats[book.pk],
                "chain_mapped": mapped_counts.get(book.pk, 0),
            }
        )
        datasets.append(
            {
                "label": book.title,
                "data": local["distribution"],
                "backgroundColor": palette[index % len(palette)],
            }
        )

    chart = {
        "labels": [str(i) for i in range(1, 11)],
        "distribution": datasets,
        "compare": {
            "labels": [row["book"].title for row in rows],
            "simple": [row["local"]["average"] for row in rows],
            "trimmed": [row["local"]["trimmed_average"] for row in rows],
        },
    }
    total = sum(row["local"]["count"] for row in rows)
    mismatch = [row for row in rows if row["chain_mapped"] != row["local"]["count"]] if chain_ok else []
    return render(
        request,
        "stats_index.html",
        {
            "rows": rows,
            "chart": chart,
            "total": total,
            "can_export": has_role(request.user, "admin", "operator"),
            "mismatch": mismatch,
        },
    )


@role_required("admin", "operator")
def reconcile_scores(request):
    """以链上事件为准补录本地缺失的评分记录。"""
    if request.method != "POST":
        return redirect("stats_index")
    try:
        report = service.score_reconcile_report()
        result = service.score_reconcile_apply(report)
    except Exception as err:  # noqa: BLE001
        messages.error(request, f"对账失败：{err}")
    else:
        messages.success(
            request,
            f"对账完成：链上 {report['chain_total']} 条、本地原有 {report['local_total']} 条，"
            f"补录 {result['created']} 条，跳过 {result['skipped']} 条；"
            f"另有 {len(report['unmapped'])} 条链上记录因身份或作品已删除无法归属，"
            f"本地多出 {len(report['local_only'])} 条",
        )
    return redirect("stats_index")


@role_required("admin", "operator")
def attempts_index(request):
    """拦截记录：运营与管理员查看刷分告警，只读。"""
    kind = request.GET.get("kind", "")
    logs = AttemptLog.objects.select_related("identity", "book").order_by("-created_at")
    if kind:
        logs = logs.filter(kind=kind)

    summary = {
        "total": AttemptLog.objects.count(),
        "replay": AttemptLog.objects.filter(kind=AttemptLog.KIND_REPLAY).count(),
        "sybil": AttemptLog.objects.filter(kind=AttemptLog.KIND_SYBIL).count(),
        "forged": AttemptLog.objects.filter(kind=AttemptLog.KIND_FORGED).count(),
        "range": AttemptLog.objects.filter(kind=AttemptLog.KIND_RANGE).count(),
    }
    return render(
        request,
        "attempts_index.html",
        {
            "page": Paginator(logs, 20).get_page(request.GET.get("page")),
            "summary": summary,
            "kind": kind,
            "kinds": AttemptLog.KIND_CHOICES,
        },
    )


@role_required("admin", "operator")
def export_csv(request, kind: str):
    """导出实验数据：评分记录、拦截日志、攻击模拟。"""
    stamp = date.today().strftime("%Y%m%d")
    response = HttpResponse(content_type="text/csv; charset=utf-8-sig")
    response["Content-Disposition"] = f'attachment; filename="{kind}-{stamp}.csv"'
    writer = csv.writer(response)

    if kind == "scores":
        writer.writerow(["身份", "作品", "分数", "nullifier", "交易哈希", "区块", "时间"])
        for record in ScoreRecord.objects.select_related("identity", "book"):
            writer.writerow(
                [
                    record.identity.nickname,
                    record.book.title,
                    record.score,
                    record.nullifier,
                    record.tx_hash,
                    record.block_number,
                    record.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                ]
            )
    elif kind == "attempts":
        writer.writerow(["类型", "身份", "作品", "原因", "时间"])
        for log in AttemptLog.objects.select_related("identity", "book"):
            writer.writerow(
                [
                    log.get_kind_display(),
                    log.identity.nickname if log.identity else "",
                    log.book.title if log.book else "",
                    log.reason,
                    log.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                ]
            )
    elif kind == "attacks":
        writer.writerow(["攻击类型", "作品", "发起", "成功", "拦截", "拦截率", "时间"])
        for run in AttackRun.objects.select_related("book"):
            writer.writerow(
                [
                    run.get_mode_display(),
                    run.book.title if run.book else "",
                    run.attempts,
                    run.succeeded,
                    run.blocked,
                    f"{run.block_rate}%",
                    run.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                ]
            )
    else:
        raise Http404("未知的导出类型")

    return response


@role_required("admin", "operator")
def book_manage(request):
    """作品管理：新增、编辑、下架/恢复。下架为软删除，链上历史评分保留。"""
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action == "create":
            title = request.POST.get("title", "").strip()
            author = request.POST.get("author", "").strip()
            category = request.POST.get("category", "").strip()
            if not title or not author:
                messages.error(request, "书名和作者都不能为空")
            else:
                Book.objects.create(title=title, author=author, category=category)
                messages.success(request, f"《{title}》已上架，可以开始评分")
        elif action == "toggle":
            book = Book.objects.filter(pk=request.POST.get("book")).first()
            if book:
                book.is_active = not book.is_active
                book.save(update_fields=["is_active", "updated_at"])
                messages.success(
                    request, f"《{book.title}》已{'上架' if book.is_active else '下架'}"
                )
        return redirect("book_manage")

    books = Book.objects.annotate(score_count=Count("scorerecord")).order_by(
        "-is_active", "pk"
    )
    return render(request, "book_manage.html", {"books": books})


@role_required("admin", "operator")
def book_edit(request, pk: int):
    """编辑作品基础信息。bookId 由主键派生，改名不影响链上历史评分。"""
    book = get_object_or_404(Book, pk=pk)
    if request.method == "POST":
        title = request.POST.get("title", "").strip()
        author = request.POST.get("author", "").strip()
        category = request.POST.get("category", "").strip()
        if not title or not author:
            messages.error(request, "书名和作者都不能为空")
        else:
            book.title = title
            book.author = author
            book.category = category
            book.save(update_fields=["title", "author", "category", "updated_at"])
            messages.success(request, f"《{book.title}》已更新")
            return redirect("book_manage")
    return render(request, "book_edit.html", {"book": book})


@login_required
def ranking(request):
    """作品排行榜：按截尾均值降序，仅统计已上架作品。"""
    books = list(Book.objects.filter(is_active=True).order_by("pk"))
    stats = service.local_stats(books)
    rows = []
    for book in books:
        stat = stats[book.pk]
        rows.append(
            {
                "book": book,
                "stat": stat,
                "bars": [
                    {"score": index + 1, "count": count}
                    for index, count in enumerate(stat["distribution"])
                ],
            }
        )

    rows.sort(key=lambda row: (-row["stat"]["trimmed_average"], -row["stat"]["count"]))
    for index, row in enumerate(rows, start=1):
        row["rank"] = index

    return render(request, "ranking.html", {"rows": rows})


@role_required("admin")
def attack_index(request):
    """攻击模拟：一键触发重放、协同刷分与伪造提交；可清理累积的模拟身份。"""
    if request.method == "POST":
        if request.POST.get("action") == "cleanup":
            simulated = attack.simulated_identities()
            identity_count = simulated.count()
            score_count = ScoreRecord.objects.filter(identity__in=simulated).count()
            simulated.delete()
            messages.success(
                request,
                f"已清理 {identity_count} 个模拟身份及其 {score_count} 条链下评分；"
                "链上交易与拦截日志保留（链上数据无法删除）",
            )
            return redirect("attack_index")

        if not cache.add("attack_simulation_lock", 1, 600):
            messages.warning(request, "已有模拟任务正在运行，请等待其完成后再试")
            return redirect("attack_index")
        try:
            mode = request.POST.get("mode", "")
            book = Book.objects.get(pk=request.POST.get("book", ""))
            if mode == AttackRun.MODE_REPLAY:
                run = attack.run_replay(book)
            elif mode == AttackRun.MODE_SYBIL:
                run = attack.run_sybil(book)
            elif mode == AttackRun.MODE_FORGED:
                run = attack.run_forged(book)
            else:
                raise ValueError("未知的攻击类型")
        except (Book.DoesNotExist, ValueError) as err:
            messages.error(request, f"模拟失败：{err}")
        except Exception as err:  # noqa: BLE001
            messages.error(request, f"模拟异常：{err}")
        else:
            messages.success(
                request,
                f"{run.get_mode_display()}完成：发起 {run.attempts} 次，"
                f"成功 {run.succeeded} 次，拦截 {run.blocked} 次（{run.block_rate}%）",
            )
        finally:
            cache.delete("attack_simulation_lock")
        return redirect("attack_index")

    simulated = attack.simulated_identities()
    return render(
        request,
        "attack_index.html",
        {
            "books": Book.objects.order_by("pk"),
            "runs": AttackRun.objects.select_related("book")[:10],
            "simulated_count": simulated.count(),
            "simulated_scores": ScoreRecord.objects.filter(identity__in=simulated).count(),
        },
    )
