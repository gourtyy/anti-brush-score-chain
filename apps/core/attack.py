"""攻击模拟：重放刷分、协同刷分、伪造提交。

模拟身份统一用 ``NID-ATK-`` 前缀，并在库里标记为停用（is_active=False），
既不出现在读者的身份列表，也能被身份池复用，避免每次运行都新建身份并上链锚定。
"""
import uuid

from eth_account import Account
from web3 import Web3

from apps.core.models import AttemptLog, AttackRun, Book, Identity, ScoreRecord
from chain import client, service

SIMULATED_NET_PREFIX = "NID-ATK-"


def simulated_identities():
    """全部模拟攻击身份（与真实读者身份区分）。"""
    return Identity.objects.filter(net_id__startswith=SIMULATED_NET_PREFIX)


def _pool(prefix: str, count: int, book: Book | None = None, anchor: bool = True) -> list[Identity]:
    """身份池：优先复用尚未对目标书投过票的模拟身份，不足的部分才新建并锚定。"""
    pool = list(
        simulated_identities()
        .filter(nickname__startswith=prefix, is_active=False, is_anchored=anchor)
        .order_by("pk")
    )
    if book is not None:
        voted = set(
            ScoreRecord.objects.filter(book=book, identity__in=pool).values_list(
                "identity_id", flat=True
            )
        )
        pool = [item for item in pool if item.pk not in voted]

    picked = pool[:count]
    while len(picked) < count:
        net_id = f"{SIMULATED_NET_PREFIX}{uuid.uuid4().hex[:10]}"
        identity = service.build_identity(f"{prefix}{len(picked) + 1}", net_id)
        identity.is_active = False
        identity.save()
        if anchor:
            service.register_identity(identity)
        picked.append(identity)
    return picked



def run_replay(book: Book, attempts: int = 20) -> AttackRun:
    """同一身份对同一本书连续提交，只应有 1 次成功。"""
    before = service.local_stat(book)
    # 重放攻击固定复用同一攻击者：首次运行 1 次成功，再次运行应全部被拦
    attacker = _pool("重放攻击者", 1)[0]

    succeeded = blocked = 0
    for _ in range(attempts):
        try:
            service.submit_score(attacker, book, 10)
            succeeded += 1
        except service.BusinessError:
            blocked += 1

    after = service.local_stat(book)
    return AttackRun.objects.create(
        mode=AttackRun.MODE_REPLAY,
        book=book,
        attempts=attempts,
        succeeded=succeeded,
        blocked=blocked,
        detail={"before": before, "after": after, "attacker": attacker.address},
    )


def run_sybil(book: Book, identity_count: int = 5, score: int = 10) -> AttackRun:
    """多个身份对同一本书集中打极端分，观察均值与截尾均值的变化。"""
    before = service.local_stat(book)
    attackers = _pool("协同账号", identity_count, book=book)

    succeeded = blocked = 0
    for attacker in attackers:
        try:
            service.submit_score(attacker, book, score)
            succeeded += 1
        except service.BusinessError:
            blocked += 1

    after = service.local_stat(book)
    return AttackRun.objects.create(
        mode=AttackRun.MODE_SYBIL,
        book=book,
        attempts=identity_count,
        succeeded=succeeded,
        blocked=blocked,
        detail={
            "before": before,
            "after": after,
            "score": score,
            "identities": [item.address for item in attackers],
        },
    )


def run_forged(book: Book) -> AttackRun:
    """三类伪造尝试：未锚定身份、冒用他人身份、篡改分数。"""
    contract = client.get_contract()
    book_id = service.book_id_of(book)
    cases = []

    unanchored = _pool("未锚定账号", 1, anchor=False)[0]
    try:
        service.submit_score(unanchored, book, 8)
        cases.append({"name": "未锚定身份提交", "blocked": False, "reason": "竟然成功"})
    except service.BusinessError as err:
        cases.append({"name": "未锚定身份提交", "blocked": True, "reason": str(err)})

    owner = _pool("被冒用者", 1)[0]
    impostor = _pool("冒用者", 1)[0]
    anchor_owner = Web3.to_bytes(hexstr=owner.anchor_hash)
    digest = contract.functions.scoreDigest(anchor_owner, book_id, 8).call()
    forged_sig = Account.unsafe_sign_hash(digest, client.account_for(
        Web3.to_bytes(hexstr=impostor.anchor_hash)
    ).key).signature
    try:
        client.send(contract.functions.submitScore(anchor_owner, book_id, 8, forged_sig))
        cases.append({"name": "冒用他人身份", "blocked": False, "reason": "竟然成功"})
    except Exception as err:  # noqa: BLE001
        reason = service.translate(err)
        AttemptLog.objects.create(
            kind=AttemptLog.KIND_FORGED, identity=impostor, book=book, reason=reason[:200]
        )
        cases.append({"name": "冒用他人身份", "blocked": True, "reason": reason})

    anchor_owner_bytes = Web3.to_bytes(hexstr=owner.anchor_hash)
    tampered_sig = client.sign_score(anchor_owner_bytes, book_id, 1)
    try:
        client.send(contract.functions.submitScore(anchor_owner_bytes, book_id, 10, tampered_sig))
        cases.append({"name": "篡改分数（签 1 投 10）", "blocked": False, "reason": "竟然成功"})
    except Exception as err:  # noqa: BLE001
        reason = service.translate(err)
        AttemptLog.objects.create(
            kind=AttemptLog.KIND_FORGED, identity=owner, book=book, reason=reason[:200]
        )
        cases.append({"name": "篡改分数（签 1 投 10）", "blocked": True, "reason": reason})

    blocked = sum(1 for case in cases if case["blocked"])
    return AttackRun.objects.create(
        mode=AttackRun.MODE_FORGED,
        book=book,
        attempts=len(cases),
        succeeded=len(cases) - blocked,
        blocked=blocked,
        detail={"cases": cases},
    )
