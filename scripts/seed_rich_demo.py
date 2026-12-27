"""补一批真实作品与读者评分数据，让演示更丰满。

作品与作者取自起点中文网公开作品；评分由 12 个演示读者身份真实上链产生。
可重复执行：已存在的作品、身份与评分都会跳过。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from apps.core.models import Book, Identity, ScoreRecord
from chain import client, service

BOOKS = [
    ("诡秘之主", "爱潜水的乌贼", "玄幻"),
    ("大奉打更人", "卖报小郎君", "仙侠"),
    ("深空彼岸", "辰东", "玄幻"),
    ("夜的命名术", "会说话的肘子", "都市"),
    ("赤心巡天", "情何以甚", "仙侠"),
    ("道诡异仙", "狐尾的笔", "仙侠"),
    ("万相之王", "天蚕土豆", "玄幻"),
    ("灵境行者", "卖报小郎君", "都市"),
    ("宿命之环", "爱潜水的乌贼", "玄幻"),
    ("星门", "血红", "玄幻"),
]

READERS = [
    ("夜雨闻笛", 9),
    ("白露横江", 8),
    ("旧巷猫", 8),
    ("青灯古卷", 7),
    ("夏天的风", 9),
    ("半盏浮生", 10),
    ("书虫阿七", 8),
    ("墨染青衣", 9),
    ("月下独酌", 7),
    ("风起长林", 8),
    ("山海不可平", 9),
    ("拾光者", 8),
]


def ensure_books() -> list[Book]:
    created = []
    for title, author, category in BOOKS:
        book, is_new = Book.objects.get_or_create(
            title=title, defaults={"author": author, "category": category, "is_active": True}
        )
        if is_new:
            created.append(book)
            print("新增作品", book.pk, book.title, book.author)
    return list(Book.objects.filter(title__in=[b[0] for b in BOOKS]).order_by("pk"))


def ensure_readers() -> list[tuple[Identity, int]]:
    readers = []
    for index, (nickname, base) in enumerate(READERS, 1):
        net_id = f"NID-DEMO-{index:04d}"
        identity = Identity.objects.filter(net_id=net_id).first()
        if not identity:
            identity = service.build_identity(nickname, net_id)
            identity.is_active = True
            identity.save()
            print("新增读者身份", identity.nickname, identity.address)

        if not identity.is_anchored:
            result = service.register_identity(identity)
            print("锚定", identity.nickname, result.get("tx_hash"))

        readers.append((identity, base))
    return readers


def main() -> None:
    try:
        client.get_web3().eth.block_number
    except Exception as err:  # noqa: BLE001
        raise SystemExit(f"链节点不可用，请先启动 Ganache：{err}")

    books = ensure_books()
    readers = ensure_readers()

    added = 0
    for book_index, book in enumerate(books):
        for reader_index, (identity, base) in enumerate(readers):
            if (reader_index + book_index) % 5 == 4:
                continue
            if ScoreRecord.objects.filter(identity=identity, book=book).exists():
                continue
            score = base + ((reader_index + book_index) % 3) - 1
            score = max(6, min(10, score))
            try:
                service.submit_score(identity, book, score)
            except service.BusinessError as err:
                print("跳过", identity.nickname, book.title, err)
                continue
            added += 1

    print("本次新增评分", added)
    print("作品总数", Book.objects.count(), "身份总数", Identity.objects.count(), "评分总数", ScoreRecord.objects.count())


if __name__ == "__main__":
    main()
