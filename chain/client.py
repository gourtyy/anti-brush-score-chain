"""链交互底层：连接节点、加载合约、派生身份密钥、发送交易。"""
from functools import lru_cache

from django.conf import settings
from eth_abi.packed import encode_packed
from eth_account import Account
from web3 import Web3

CURVE_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141


@lru_cache(maxsize=1)
def get_web3() -> Web3:
    return Web3(Web3.HTTPProvider(settings.CHAIN_RPC_URL, request_kwargs={"timeout": 10}))


@lru_cache(maxsize=1)
def load_abi() -> list:
    import json

    data = json.loads(settings.CHAIN_ABI_PATH.read_text(encoding="utf-8"))
    abi = data.get("abi") if isinstance(data, dict) else data
    if not isinstance(abi, list) or not abi:
        raise RuntimeError("合约 ABI 文件无效")
    return abi


def discover_contract() -> str:
    """扫描最近的区块，找到能响应本 ABI 的合约地址。"""
    w3 = get_web3()
    latest = w3.eth.block_number
    abi = load_abi()
    found = ""
    for number in range(max(0, latest - settings.CHAIN_SCAN_BLOCKS), latest + 1):
        for tx in w3.eth.get_block(number, full_transactions=True).transactions:
            if tx["to"] is not None:
                continue
            address = w3.eth.get_transaction_receipt(tx["hash"])["contractAddress"]
            if not address:
                continue
            try:
                w3.eth.contract(address=address, abi=abi).functions.computeNullifier(
                    bytes(32), bytes(32)
                ).call()
                found = address
            except Exception:  # noqa: BLE001
                continue
    return found


@lru_cache(maxsize=1)
def get_contract():
    w3 = get_web3()
    address = settings.CHAIN_CONTRACT_ADDRESS or discover_contract()
    if not address:
        raise RuntimeError(
            "未找到已部署的 ScoreContractV2：请先在 Remix 部署，或在 .env 中填写 CONTRACT_ADDRESS"
        )
    return w3.eth.contract(address=Web3.to_checksum_address(address), abi=load_abi())


def anchor_hash_for(net_id: str) -> bytes:
    """网号 + 平台盐 → 锚定哈希，明文网号不上链。"""
    return Web3.keccak(text=f"{settings.CHAIN_ANCHOR_SALT}|anchor|{net_id}")


def commitment_for(address: str, anchor_hash: bytes) -> bytes:
    return Web3.keccak(
        encode_packed(["address", "bytes32"], [Web3.to_checksum_address(address), anchor_hash])
    )


def account_for(anchor_hash: bytes) -> Account:
    """由主种子 + anchorHash 确定性派生身份私钥，实现私钥不落库。"""
    seed = settings.CHAIN_MASTER_SEED.encode()
    counter = 0
    while True:
        digest = Web3.keccak(seed + anchor_hash + counter.to_bytes(4, "big"))
        if 0 < int.from_bytes(digest, "big") < CURVE_N:
            return Account.from_key(digest)
        counter += 1


def sign_score(anchor_hash: bytes, book_id: bytes, score: int) -> bytes:
    digest = get_contract().functions.scoreDigest(anchor_hash, book_id, score).call()
    return Account.unsafe_sign_hash(digest, account_for(anchor_hash).key).signature


def send(fn, account: Account | None = None) -> str:
    """发送交易。account 为空时用节点已解锁账户（中继），否则本地签名广播。"""
    w3 = get_web3()
    if account is None:
        sender = w3.eth.accounts[0]
        tx = fn.build_transaction(
            {
                "from": sender,
                "nonce": w3.eth.get_transaction_count(sender, "pending"),
                "gas": int(fn.estimate_gas({"from": sender}) * 1.2),
                "gasPrice": w3.eth.gas_price,
                "chainId": w3.eth.chain_id,
            }
        )
        try:
            return w3.eth.send_transaction(tx).to_0x_hex()
        except Exception as err:  # noqa: BLE001
            if "unlock" not in str(err).lower() and "authentication" not in str(err).lower():
                raise
            raise RuntimeError("节点账户未解锁，请改用私钥签名发送") from err

    tx = fn.build_transaction(
        {
            "from": account.address,
            "nonce": w3.eth.get_transaction_count(account.address, "pending"),
            "gas": int(fn.estimate_gas({"from": account.address}) * 1.2),
            "gasPrice": w3.eth.gas_price,
            "chainId": w3.eth.chain_id,
        }
    )
    signed = w3.eth.account.sign_transaction(tx, account.key)
    return w3.eth.send_raw_transaction(signed.raw_transaction).to_0x_hex()


def wait_receipt(tx_hash: str):
    return get_web3().eth.wait_for_transaction_receipt(tx_hash, timeout=60)


def revert_text(err: Exception) -> str:
    """把 web3 异常整理成可读的 revert 原因。"""
    if err.args and isinstance(err.args[0], dict):
        data = err.args[0]
        for key in ("reason", "message"):
            if data.get(key):
                return str(data[key])
    text = str(err)
    marker = "revert "
    if marker in text:
        return text.split(marker, 1)[1].split("'")[0].strip()
    return text.strip()[:200]
