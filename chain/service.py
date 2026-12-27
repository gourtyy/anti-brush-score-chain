"""链交互业务层：把合约调用包装成业务动作，并把 revert 翻译成中文。"""
from datetime import datetime, timezone

from django.core.cache import cache
from web3 import Web3

from apps.core.models import AttemptLog, Book, Identity, ScoreRecord
from chain import client

# 链上统计的缓存时长：评分成功后主动失效，平时短暂缓存以分担节点压力
CHAIN_STAT_TTL = 10

# 合约 revert 文案 → 面向用户的中文提示
REVERT_HINTS = {
    "identity not anchored": "该身份尚未完成链上锚定",
    "anchor already registered": "该网号已绑定其他身份",
    "address already anchored": "该身份地址已绑定其他网号",
    "commitment mismatch": "承诺值与地址不匹配",
    "score must be 1-10": "分数必须在 1-10 之间",
    "nullifier already used": "你已经为这本书打过分了",
    "signature mismatch": "签名校验失败，提交者不是该身份本人",
}

# 合约 revert 文案 → 拦截类型，避免靠中文文案猜测
REVERT_KINDS = {
    "nullifier already used": AttemptLog.KIND_REPLAY,
    "score must be 1-10": AttemptLog.KIND_RANGE,
    "signature mismatch": AttemptLog.KIND_FORGED,
    "identity not anchored": AttemptLog.KIND_FORGED,
    "commitment mismatch": AttemptLog.KIND_FORGED,
    "anchor already registered": AttemptLog.KIND_FORGED,
    "address already anchored": AttemptLog.KIND_FORGED,
}


class BusinessError(Exception):
    """可直接展示给用户的业务异常。"""


def translate_text(raw: str) -> str:
    """把合约 revert 原文翻译成中文，未收录的原文照旧返回。"""
    for key, hint in REVERT_HINTS.items():
        if key in raw:
            return hint
    return raw


def translate(err: Exception) -> str:
    return translate_text(client.revert_text(err))


def book_id_of(book: Book) -> bytes:
    """书籍在链上的 ID，由主键派生，改名不影响。"""
    return Web3.keccak(text=f"book:{book.pk}")


def build_identity(nickname: str, net_id: str, provider: str = Identity.PROVIDER_MOCK) -> Identity:
    """按网号生成锚定哈希、地址与承诺值（不落私钥）。"""
    anchor_hash = client.anchor_hash_for(net_id)
    account = client.account_for(anchor_hash)
    commitment = client.commitment_for(account.address, anchor_hash)
    return Identity(
        nickname=nickname,
        net_id=net_id,
        anchor_hash=Web3.to_hex(anchor_hash),
        commitment=Web3.to_hex(commitment),
        address=account.address,
        provider=provider,
    )


def register_identity(identity: Identity) -> dict:
    """把身份锚定写入合约：由身份地址本地签名，交易费由中继账户垫付不适用，故自付。"""
    contract = client.get_contract()
    anchor_hash = Web3.to_bytes(hexstr=identity.anchor_hash)
    account = client.account_for(anchor_hash)

    # 链上可能已存在该锚定（例如本地库重建过），先对齐状态避免无谓 revert
    on_chain_owner = contract.functions.anchors(anchor_hash).call()
    if on_chain_owner != "0x0000000000000000000000000000000000000000":
        if on_chain_owner.lower() != account.address.lower():
            raise BusinessError("该网号已被其他地址占用，无法锚定")
        identity.is_anchored = True
        identity.save(update_fields=["is_anchored"])
        return {
            "tx_hash": identity.register_tx or "",
            "block": 0,
            "gas_used": 0,
            "recovered": True,
        }

    w3 = client.get_web3()
    relayer = w3.eth.accounts[0]
    if w3.eth.get_balance(account.address) == 0:
        fund = w3.eth.send_transaction(
            {"from": relayer, "to": account.address, "value": w3.to_wei(1, "ether")}
        )
        client.wait_receipt(fund)

    try:
        tx_hash = client.send(
            contract.functions.register(anchor_hash, Web3.to_bytes(hexstr=identity.commitment)),
            account,
        )
    except Exception as err:  # noqa: BLE001
        raise BusinessError(translate(err)) from err

    receipt = client.wait_receipt(tx_hash)
    identity.is_anchored = True
    identity.register_tx = tx_hash
    identity.save(update_fields=["is_anchored", "register_tx"])
    return {"tx_hash": tx_hash, "block": receipt["blockNumber"], "gas_used": receipt["gasUsed"]}


def submit_score(identity: Identity, book: Book, score: int) -> ScoreRecord:
    """签名并提交评分，成功则落库；失败抛出中文业务异常并记录拦截日志。"""
    contract = client.get_contract()
    anchor_hash = Web3.to_bytes(hexstr=identity.anchor_hash)
    book_id = book_id_of(book)
    nullifier = contract.functions.computeNullifier(anchor_hash, book_id).call()

    try:
        signature = client.sign_score(anchor_hash, book_id, score)
        tx_hash = client.send(
            contract.functions.submitScore(anchor_hash, book_id, score, signature)
        )
    except Exception as err:  # noqa: BLE001
        raw = client.revert_text(err)
        reason = translate_text(raw)
        AttemptLog.objects.create(
            kind=_classify(raw),
            identity=identity,
            book=book,
            nullifier=Web3.to_hex(nullifier),
            reason=reason[:200],
        )
        raise BusinessError(reason) from err

    receipt = client.wait_receipt(tx_hash)
    record, _ = ScoreRecord.objects.update_or_create(
        identity=identity,
        book=book,
        defaults={
            "nullifier": Web3.to_hex(nullifier),
            "score": score,
            "tx_hash": tx_hash,
            "block_number": receipt["blockNumber"],
            "gas_used": receipt["gasUsed"],
        },
    )
    cache.delete(f"chain:book_stat:{book.pk}")
    return record


def book_stat(book: Book) -> dict:
    """从合约读取链上统计，短时间内缓存以免页面反复调用节点。"""
    key = f"chain:book_stat:{book.pk}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    count, total = client.get_contract().functions.getBookStat(book_id_of(book)).call()
    stat = {"count": count, "sum": total, "average": round(total / count, 2) if count else 0}
    cache.set(key, stat, CHAIN_STAT_TTL)
    return stat


def book_stats(books) -> dict[int, dict]:
    """批量读链上统计。第一本失败即判定节点不可用，其余直接标记，避免逐个等超时。"""
    result: dict[int, dict] = {}
    error = ""
    for book in books:
        if error:
            result[book.pk] = {"count": "-", "sum": "-", "average": error}
            continue
        try:
            result[book.pk] = book_stat(book)
        except Exception as err:  # noqa: BLE001
            error = client.revert_text(err)
            result[book.pk] = {"count": "-", "sum": "-", "average": error}
    return result


def _stat_of(scores: list[int]) -> dict:
    """链下明细统计。截尾平均：3 笔起两端各削 1，10 笔起按 10% 削。"""
    distribution = [0] * 10
    for score in scores:
        if 1 <= score <= 10:
            distribution[score - 1] += 1
    if not scores:
        return {"count": 0, "average": 0, "trimmed_average": 0, "distribution": distribution}

    ordered = sorted(scores)
    if len(ordered) < 3:
        trim = 0
    elif len(ordered) < 10:
        trim = 1
    else:
        trim = max(1, len(ordered) // 10)
    kept = ordered[trim: len(ordered) - trim] if trim else ordered
    return {
        "count": len(ordered),
        "average": round(sum(ordered) / len(ordered), 2),
        "trimmed_average": round(sum(kept) / len(kept), 2),
        "distribution": distribution,
    }


def local_stat(book: Book) -> dict:
    """单本书的链下统计。"""
    return _stat_of(list(ScoreRecord.objects.filter(book=book).values_list("score", flat=True)))


def local_stats(books) -> dict[int, dict]:
    """一次查询算出多本书的链下统计，避免逐本查库。"""
    grouped: dict[int, list[int]] = {}
    for book_id, score in ScoreRecord.objects.filter(book__in=books).values_list(
        "book_id", "score"
    ):
        grouped.setdefault(book_id, []).append(score)
    return {book.pk: _stat_of(grouped.get(book.pk, [])) for book in books}


def _classify(raw: str) -> str:
    """按合约 revert 关键字判定拦截类型。"""
    for key, kind in REVERT_KINDS.items():
        if key in raw:
            return kind
    return AttemptLog.KIND_OTHER


def chain_score_events() -> list[dict]:
    """读取链上全部 ScoreSubmitted 事件，并把 nullifier、书、身份放进一条记录。"""
    contract = client.get_contract()
    books = {Web3.to_hex(book_id_of(book)).lower(): book for book in Book.objects.all()}
    identities = {item.anchor_hash.lower(): item for item in Identity.objects.all()}

    w3 = client.get_web3()
    timestamps: dict[int, int] = {}
    events = []
    for log in contract.events.ScoreSubmitted.get_logs(from_block=0, to_block="latest"):
        args = log["args"]
        block = log["blockNumber"]
        if block not in timestamps:
            timestamps[block] = w3.eth.get_block(block)["timestamp"]
        nullifier = Web3.to_hex(args["nullifier"])
        book_id = Web3.to_hex(args["bookId"]).lower()
        anchor_hash = Web3.to_hex(args["anchorHash"]).lower()
        events.append(
            {
                "nullifier": nullifier,
                "score": args["score"],
                "tx_hash": Web3.to_hex(log["transactionHash"]),
                "block": block,
                "timestamp": timestamps[block],
                "book": books.get(book_id),
                "identity": identities.get(anchor_hash),
            }
        )
    return events


def mapped_chain_counts() -> dict[int, int]:
    """按作品统计"能对应到本地身份与作品"的链上票数，用于和链下明细比对。"""
    counts: dict[int, int] = {}
    for event in chain_score_events():
        if event["identity"] and event["book"]:
            counts[event["book"].pk] = counts.get(event["book"].pk, 0) + 1
    return counts


def score_reconcile_report() -> dict:
    """以链上事件为准比对本地评分：找出链上有本地无、本地有链上无、无法归属的记录。"""
    events = chain_score_events()
    local = {record.nullifier.lower(): record for record in ScoreRecord.objects.all()}
    chain_ids = {event["nullifier"].lower() for event in events}

    return {
        "chain_total": len(events),
        "local_total": len(local),
        "chain_only": [event for event in events if event["nullifier"].lower() not in local],
        "local_only": [
            record for key, record in local.items() if key not in chain_ids
        ],
        "unmapped": [
            event for event in events if event["identity"] is None or event["book"] is None
        ],
    }


def score_reconcile_apply(report: dict | None = None) -> dict:
    """把链上有、本地无的评分补录进本地库，按事件时间回填提交时间。"""
    report = report or score_reconcile_report()
    created = skipped = 0
    for event in report["chain_only"]:
        identity, book = event["identity"], event["book"]
        if identity is None or book is None:
            skipped += 1
            continue
        record, made = ScoreRecord.objects.get_or_create(
            identity=identity,
            book=book,
            defaults={
                "nullifier": event["nullifier"],
                "score": event["score"],
                "tx_hash": event["tx_hash"],
                "block_number": event["block"],
            },
        )
        if not made:
            skipped += 1
            continue
        ScoreRecord.objects.filter(pk=record.pk).update(
            created_at=datetime.fromtimestamp(event["timestamp"], tz=timezone.utc)
        )
        created += 1
    return {"created": created, "skipped": skipped}
