#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ScoreContractV2 验证脚本（web3.py + 本地 Ganache）。

特点：
  1) 合约地址自动发现（扫描链上合约创建交易，用本 ABI 探测），也可手动传参覆盖；
  2) 身份私钥在运行时随生成，仅存在于内存，不需要你提供任何私钥；
  3) 发送方（中继）用节点已解锁账户，注册由身份地址本地签名后直接广播；
  4) 每项输出 ✅/❌ 与交易哈希或 revert 原因。

用法：
  python verify_contract_v2.py                      # 自动发现合约，默认 7545
  python verify_contract_v2.py 0x合约地址            # 指定合约地址
  环境变量：RPC_URL（默认 http://127.0.0.1:7545）
"""

import json
import os
import re
import sys
from pathlib import Path

from eth_account import Account
from web3 import Web3

OK = "✅"
NO = "❌"
RPC_URL = os.getenv("RPC_URL", "http://127.0.0.1:7545")
ABI_FILE = Path(__file__).resolve().parent / "contracts" / "ScoreContractV2.json"
SCAN_BLOCKS = 300

results = []


def revert_text(err: Exception) -> str:
    """从 web3 异常里提取干净的 revert 原因。"""
    if err.args and isinstance(err.args[0], dict):
        data = err.args[0]
        for key in ("reason", "message"):
            if data.get(key):
                return str(data[key])
    match = re.search(r"revert(?:ed)?\s*:?\s*([^'\n]+)", str(err))
    if match:
        return match.group(1).strip()
    return str(err).strip()[:200]


def check(name: str, fn, expected=None, expect_error: str | None = None):
    """执行一项检查并按结果打印。"""
    try:
        value = fn()
        if expect_error:
            results.append(False)
            print(f"  {NO} {name} → 预期 revert，实际执行成功：{value}")
            return
        if expected is not None and value != expected:
            results.append(False)
            print(f"  {NO} {name} → 实际 {value}，期望 {expected}")
            return
        results.append(True)
        print(f"  {OK} {name} → {value}")
    except Exception as err:  # noqa: BLE001
        text = revert_text(err)
        if expect_error and expect_error in text:
            results.append(True)
            print(f"  {OK} {name} → revert: {expect_error}")
        elif expect_error:
            results.append(False)
            print(f"  {NO} {name} → 原因不符：{text}")
        else:
            results.append(False)
            print(f"  {NO} {name} → 异常：{text}")


def load_abi() -> list:
    if not ABI_FILE.exists():
        sys.exit(f"{NO} 找不到 ABI 文件：{ABI_FILE}")
    data = json.loads(ABI_FILE.read_text(encoding="utf-8"))
    abi = data.get("abi") if isinstance(data, dict) else data
    if not isinstance(abi, list) or not abi:
        sys.exit(f"{NO} {ABI_FILE.name} 中没有可用的 ABI")
    return abi


def discover_contract(w3, abi) -> str:
    """扫描最近的区块，找出能用本 ABI 调通的合约，返回最新的那个。"""
    latest = w3.eth.block_number
    found = []
    for number in range(max(0, latest - SCAN_BLOCKS), latest + 1):
        for tx in w3.eth.get_block(number, full_transactions=True).transactions:
            if tx["to"] is not None:
                continue
            receipt = w3.eth.get_transaction_receipt(tx["hash"])
            address = receipt["contractAddress"]
            if not address:
                continue
            try:
                w3.eth.contract(address=address, abi=abi).functions.computeNullifier(
                    bytes(32), bytes(32)
                ).call()
                found.append((number, address))
            except Exception:  # noqa: BLE001
                continue
    if not found:
        return ""
    return found[-1][1]


def main() -> int:
    abi = load_abi()
    w3 = Web3(Web3.HTTPProvider(RPC_URL))
    if not w3.is_connected():
        sys.exit(f"{NO} 无法连接 {RPC_URL}，请先启动 Ganache")

    if len(sys.argv) > 1:
        address = Web3.to_checksum_address(sys.argv[1])
        print(f"合约地址（手动指定）: {address}")
    else:
        address = discover_contract(w3, abi)
        if not address:
            sys.exit(f"{NO} 未在最近 {SCAN_BLOCKS} 个区块中找到 ScoreContractV2，请先部署或用参数指定地址")
        print(f"合约地址（自动发现）: {address}")

    contract = w3.eth.contract(address=address, abi=abi)

    relayer = w3.eth.accounts[0]
    identity = Account.create()
    print(f"中继账户  : {relayer}（余额 {w3.from_wei(w3.eth.get_balance(relayer), 'ether')} ETH）")
    print(f"模拟身份  : {identity.address}（私钥仅存在于本次运行内存）")

    funding = w3.eth.send_transaction(
        {"from": relayer, "to": identity.address, "value": w3.to_wei(1, "ether")}
    )
    w3.eth.wait_for_transaction_receipt(funding)

    def send_signed(fn, signer) -> str:
        tx = fn.build_transaction(
            {
                "from": signer.address,
                "nonce": w3.eth.get_transaction_count(signer.address),
                "gas": int(fn.estimate_gas({"from": signer.address}) * 1.2),
                "gasPrice": w3.eth.gas_price,
                "chainId": w3.eth.chain_id,
            }
        )
        signed = w3.eth.account.sign_transaction(tx, signer.key)
        return w3.eth.send_raw_transaction(signed.raw_transaction).to_0x_hex()

    def sign(signer, anchor_hash, book_id, score) -> bytes:
        digest = contract.functions.scoreDigest(anchor_hash, book_id, score).call()
        return Account.unsafe_sign_hash(digest, signer.key).signature

    def submit(anchor_hash, book_id, score, signature) -> str:
        return contract.functions.submitScore(
            anchor_hash, book_id, score, signature
        ).transact({"from": relayer})

    from eth_abi.packed import encode_packed

    anchor = Web3.keccak(text="NID-202341503-8f3a")
    other_anchor = Web3.keccak(text="NID-999999999-aaaa")
    commitment = Web3.keccak(encode_packed(["address", "bytes32"], [identity.address, anchor]))
    book1 = Web3.keccak(text="book-001")
    book2 = Web3.keccak(text="book-002")
    nullifier1 = contract.functions.computeNullifier(anchor, book1).call()

    print("\n[1] 身份锚定")
    check(
        "未注册身份提交应被拒",
        lambda: contract.functions.submitScore(
            anchor, book1, 8, sign(identity, anchor, book1, 8)
        ).call({"from": relayer}),
        expect_error="identity not anchored",
    )
    check(
        "错误 commitment 注册应被拒",
        lambda: contract.functions.register(anchor, Web3.keccak(text="wrong")).call(
            {"from": identity.address}
        ),
        expect_error="commitment mismatch",
    )
    check("首次 register", lambda: send_signed(contract.functions.register(anchor, commitment), identity) is not None, expected=True)
    check(
        "同一网号重复注册应被拒",
        lambda: contract.functions.register(anchor, commitment).call({"from": relayer}),
        expect_error="anchor already registered",
    )
    check(
        "同一地址绑定第二个网号应被拒",
        lambda: contract.functions.register(
            other_anchor,
            Web3.keccak(encode_packed(["address", "bytes32"], [identity.address, other_anchor])),
        ).call({"from": identity.address}),
        expect_error="address already anchored",
    )

    print("\n[2] 打分与去重")
    check("首次 submitScore(8)", lambda: submit(anchor, book1, 8, sign(identity, anchor, book1, 8)) is not None, expected=True)
    check("分数回读", lambda: contract.functions.getScore(nullifier1).call(), expected=8)
    check("书籍统计 count/sum", lambda: contract.functions.getBookStat(book1).call(), expected=[1, 8])
    check(
        "同一 nullifier 重放应被拒",
        lambda: submit(anchor, book1, 8, sign(identity, anchor, book1, 8)),
        expect_error="nullifier already used",
    )
    check(
        "改分重放同样被拒",
        lambda: submit(anchor, book1, 10, sign(identity, anchor, book1, 10)),
        expect_error="nullifier already used",
    )

    print("\n[3] 参数与签名防线")
    check(
        "score=0 应被拒",
        lambda: submit(anchor, book2, 0, sign(identity, anchor, book2, 0)),
        expect_error="score must be 1-10",
    )
    check(
        "score=11 应被拒",
        lambda: submit(anchor, book2, 11, sign(identity, anchor, book2, 11)),
        expect_error="score must be 1-10",
    )
    check(
        "他人签名冒用身份应被拒",
        lambda: submit(anchor, book2, 9, sign(Account.create(), anchor, book2, 9)),
        expect_error="signature mismatch",
    )
    check(
        "篡改分数导致签名失配",
        lambda: submit(anchor, book2, 10, sign(identity, anchor, book2, 1)),
        expect_error="signature mismatch",
    )

    print("\n[4] 跨书行为")
    check("同一身份投另一本书应成功", lambda: submit(anchor, book2, 9, sign(identity, anchor, book2, 9)) is not None, expected=True)
    check("第二本书统计", lambda: contract.functions.getBookStat(book2).call(), expected=[1, 9])
    check("第一本书统计不受影响", lambda: contract.functions.getBookStat(book1).call(), expected=[1, 8])
    check(
        "跨书 nullifier 不同",
        lambda: contract.functions.computeNullifier(anchor, book2).call() != nullifier1,
        expected=True,
    )

    passed = sum(results)
    print("\n" + "=" * 60)
    print(f"结果：{passed}/{len(results)} 项通过")
    print("=" * 60)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
