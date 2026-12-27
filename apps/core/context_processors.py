"""链状态注入：顶栏展示节点连通性、区块高度、合约地址与中继余额。"""
from django.core.cache import cache

CACHE_KEY = "chain_status_snapshot"
CACHE_SECONDS = 10


def _probe() -> dict:
    try:
        from chain import client

        w3 = client.get_web3()
        block = w3.eth.block_number
        relayer = w3.eth.accounts[0]
        balance = round(float(w3.from_wei(w3.eth.get_balance(relayer), "ether")), 2)
        contract = client.get_contract().address
        return {
            "connected": True,
            "block": block,
            "relayer": f"{relayer[:6]}…{relayer[-4:]}",
            "balance": balance,
            "contract": f"{contract[:6]}…{contract[-4:]}",
            "full_contract": contract,
            "error": "",
        }
    except Exception as err:  # noqa: BLE001
        return {
            "connected": False,
            "block": "-",
            "relayer": "-",
            "balance": "-",
            "contract": "-",
            "full_contract": "",
            "error": str(err)[:160],
        }


def chain_status(request):
    snapshot = cache.get(CACHE_KEY)
    if snapshot is None:
        snapshot = _probe()
        cache.set(CACHE_KEY, snapshot, CACHE_SECONDS)
    return {"chain_status": snapshot}
