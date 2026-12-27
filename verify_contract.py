#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ScoreContract 反刷分合约验证脚本（web3.py + Ganache）。

5 项测试：
  1. 新 nullifier 提交 submitScore(nullifier, 8) 成功
  2. 同一 nullifier 再次提交必须被 revert
  3. 新 nullifier 提交 score=0 必须被 revert
  4. register(commitment) 首次成功
  5. 同一 commitment 再次 register 必须被 revert

用法：
  python verify_contract.py

若节点账户未解锁，脚本会自动改用私钥签名发送，需设置环境变量：
  PowerShell:  $env:PRIVATE_KEY="0x...."
  CMD:         set PRIVATE_KEY=0x....
"""

import json
import os
import re
import secrets
import sys
from pathlib import Path

from web3 import Web3
from web3.exceptions import ContractLogicError

RPC_URL = "http://127.0.0.1:7545"
# 链上实际部署地址（Ganache 第 1 块部署）——注意与你提供的地址相差一位，已按链上回执校正
CONTRACT_ADDRESS = "0xdC253d48Bf8a3eD9AA6021954A355ab70026C49C"
ABI_FILE = Path(__file__).resolve().with_name("ScoreContract.json")

OK = "✅"
NO = "❌"
# 节点返回这些关键字时，说明账户未解锁，需要私钥签名发送
LOCK_HINTS = ("unlock", "authentication needed", "unknown account", "signer", "not available")


def load_abi(path: Path) -> list:
    """兼容两种产物格式：纯 ABI 数组，或含 abi 字段的编译产物对象。"""
    data = json.loads(path.read_text(encoding="utf-8"))
    abi = data.get("abi") if isinstance(data, dict) else data
    if not isinstance(abi, list) or not abi:
        sys.exit(f"{NO} {path.name} 中没有可用的 ABI")
    return abi


def is_locked_error(err: Exception) -> bool:
    text = str(err).lower()
    return any(hint in text for hint in LOCK_HINTS)


def send_tx(w3, fn, account: str) -> str:
    """发送交易：优先用节点已解锁账户，失败则回退到私钥签名。

    返回交易哈希。交易本身 revert 时（gas 预估阶段）抛出 ContractLogicError。
    """
    tx = fn.build_transaction(
        {
            "from": account,
            "nonce": w3.eth.get_transaction_count(account),
            "gas": fn.estimate_gas({"from": account}),  # revert 原因在此抛出
            "gasPrice": w3.eth.gas_price,
            "chainId": w3.eth.chain_id,
        }
    )

    try:
        return w3.eth.send_transaction(tx).to_0x_hex()
    except Exception as err:  # noqa: BLE001 - 需要区分"未解锁"与其他错误
        if not is_locked_error(err):
            raise

    private_key = os.getenv("PRIVATE_KEY") or os.getenv("GANACHE_PRIVATE_KEY")
    if not private_key:
        raise RuntimeError(
            "账户未解锁且未提供私钥：请设置环境变量 PRIVATE_KEY=0x... 后重试"
        )

    signed = w3.eth.account.sign_transaction(tx, private_key)
    return w3.eth.send_raw_transaction(signed.raw_transaction).to_0x_hex()


def wait_receipt(w3, tx_hash: str) -> int:
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
    if receipt["status"] != 1:
        raise RuntimeError(f"交易执行失败（status=0），哈希 {tx_hash}")
    return receipt["blockNumber"]


def revert_reason(err: Exception) -> str:
    """从 web3 异常中提取 revert 原因文本（兼容 Ganache 的嵌套结构）。"""
    if err.args and isinstance(err.args[0], dict):
        data = err.args[0]
        for key in ("reason", "message"):
            if data.get(key):
                return str(data[key])
    match = re.search(r"revert(?:ed)?\s*:?\s*([^'\n]+)", str(err))
    if match:
        return match.group(1).strip()
    return str(err).strip() or err.__class__.__name__


def new_bytes32() -> bytes:
    return secrets.token_bytes(32)


def main() -> int:
    abi = load_abi(ABI_FILE)

    w3 = Web3(Web3.HTTPProvider(RPC_URL))
    if not w3.is_connected():
        sys.exit(f"{NO} 无法连接 {RPC_URL}，请先启动 Ganache")

    try:
        address = Web3.to_checksum_address(CONTRACT_ADDRESS)
    except ValueError as err:
        sys.exit(f"{NO} 合约地址非法：{err}")

    contract = w3.eth.contract(address=address, abi=abi)
    if not w3.eth.get_code(address):
        sys.exit(f"{NO} 地址 {address} 上没有合约代码，请确认部署地址")

    account = w3.eth.accounts[0]
    print("=" * 62)
    print("ScoreContract 反刷分机制验证")
    print(f"RPC        : {RPC_URL}")
    print(f"chainId    : {w3.eth.chain_id}   当前区块: {w3.eth.block_number}")
    print(f"合约地址    : {address}")
    print(f"发送账户    : {account}  (余额 {w3.from_wei(w3.eth.get_balance(account), 'ether')} ETH)")
    print("=" * 62)

    results = []

    # ---------- 测试 1：新 nullifier 提交分数 ----------
    nullifier = new_bytes32()
    print(f"\n[测试 1] 新 nullifier 提交 submitScore(, 8)")
    print(f"  nullifier = 0x{nullifier.hex()}")
    try:
        tx_hash = send_tx(w3, contract.functions.submitScore(nullifier, 8), account)
        block = wait_receipt(w3, tx_hash)
        on_chain = contract.functions.getScore(nullifier).call()
        if on_chain != 8:
            raise RuntimeError(f"链上分数为 {on_chain}，期望 8")
        print(f"  交易哈希 = {tx_hash}  (区块 {block})")
        print(f"  getScore 回读 = {on_chain}")
        print(f"  {OK} 提交成功，分数已上链")
        results.append(True)
    except Exception as err:  # noqa: BLE001
        print(f"  异常 = {err.__class__.__name__}: {err}")
        print(f"  {NO} 预期成功，实际失败")
        results.append(False)

    # ---------- 测试 2：同一 nullifier 重放，必须被 revert ----------
    print(f"\n[测试 2] 同一 nullifier 再次提交（应被 revert：刷分重放拦截）")
    print(f"  nullifier = 0x{nullifier.hex()}")
    try:
        tx_hash = send_tx(w3, contract.functions.submitScore(nullifier, 8), account)
        wait_receipt(w3, tx_hash)
        print(f"  交易哈希 = {tx_hash} —— 交易竟然成功上链")
        print(f"  {NO} 预期 revert，实际成功（防重放失效）")
        results.append(False)
    except ContractLogicError as err:
        print(f"  revert 原因 = {revert_reason(err)}")
        print(f"  {OK} 已被 revert，防重放生效")
        results.append(True)
    except Exception as err:  # noqa: BLE001
        print(f"  异常 = {err.__class__.__name__}: {err}")
        print(f"  {NO} 未按预期 revert")
        results.append(False)

    # ---------- 测试 3：score=0 越界，必须被 revert ----------
    bad_nullifier = new_bytes32()
    print(f"\n[测试 3] 新 nullifier 提交 score=0（应被 revert：分数区间校验）")
    print(f"  nullifier = 0x{bad_nullifier.hex()}")
    try:
        tx_hash = send_tx(w3, contract.functions.submitScore(bad_nullifier, 0), account)
        wait_receipt(w3, tx_hash)
        print(f"  交易哈希 = {tx_hash} —— 交易竟然成功上链")
        print(f"  {NO} 预期 revert，实际成功（区间校验失效）")
        results.append(False)
    except ContractLogicError as err:
        print(f"  revert 原因 = {revert_reason(err)}")
        print(f"  {OK} 已被 revert，分数区间校验生效")
        results.append(True)
    except Exception as err:  # noqa: BLE001
        print(f"  异常 = {err.__class__.__name__}: {err}")
        print(f"  {NO} 未按预期 revert")
        results.append(False)

    # ---------- 测试 4：首次 register ----------
    commitment = new_bytes32()
    print(f"\n[测试 4] 首次注册 register(commitment)")
    print(f"  commitment = 0x{commitment.hex()}")
    try:
        tx_hash = send_tx(w3, contract.functions.register(commitment), account)
        block = wait_receipt(w3, tx_hash)
        registered = contract.functions.registeredCommitments(commitment).call()
        if not registered:
            raise RuntimeError("registeredCommitments 仍为 False")
        print(f"  交易哈希 = {tx_hash}  (区块 {block})")
        print(f"  注册状态回读 = {registered}")
        print(f"  {OK} 注册成功")
        results.append(True)
    except Exception as err:  # noqa: BLE001
        print(f"  异常 = {err.__class__.__name__}: {err}")
        print(f"  {NO} 预期成功，实际失败")
        results.append(False)

    # ---------- 测试 5：重复 register，必须被 revert ----------
    print(f"\n[测试 5] 同一 commitment 再次注册（应被 revert：重复承诺拦截）")
    print(f"  commitment = 0x{commitment.hex()}")
    try:
        tx_hash = send_tx(w3, contract.functions.register(commitment), account)
        wait_receipt(w3, tx_hash)
        print(f"  交易哈希 = {tx_hash} —— 交易竟然成功上链")
        print(f"  {NO} 预期 revert，实际成功（重复注册未被拦截）")
        results.append(False)
    except ContractLogicError as err:
        print(f"  revert 原因 = {revert_reason(err)}")
        print(f"  {OK} 已被 revert，重复注册拦截生效")
        results.append(True)
    except Exception as err:  # noqa: BLE001
        print(f"  异常 = {err.__class__.__name__}: {err}")
        print(f"  {NO} 未按预期 revert")
        results.append(False)

    # ---------- 汇总 ----------
    passed = sum(results)
    print("\n" + "=" * 62)
    print(f"结果：{passed}/{len(results)} 项通过")
    for idx, ok in enumerate(results, start=1):
        print(f"  测试 {idx}: {OK if ok else NO}")
    print("=" * 62)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
