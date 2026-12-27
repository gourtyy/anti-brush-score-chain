"""数据模型：链上存凭证，链下存明细。"""
from django.conf import settings
from django.db import models


class Book(models.Model):
    """被评分的作品。链上 bookId = keccak256("book:" + pk)。"""

    title = models.CharField(max_length=120, verbose_name="书名")
    author = models.CharField(max_length=60, verbose_name="作者")
    category = models.CharField(max_length=30, blank=True, verbose_name="分类")
    is_active = models.BooleanField(default=True, verbose_name="上架")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        verbose_name = "作品"
        verbose_name_plural = "作品"

    def __str__(self) -> str:
        return f"{self.title}（{self.author}）"


class Identity(models.Model):
    """模拟网号身份。私钥不落库，由主种子 + anchorHash 确定性派生。"""

    PROVIDER_MOCK = "mock"
    PROVIDER_NCIDAS = "ncidas"
    PROVIDER_CHOICES = [(PROVIDER_MOCK, "模拟网号"), (PROVIDER_NCIDAS, "国家网络身份")]

    nickname = models.CharField(max_length=60, verbose_name="昵称")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="identities",
        verbose_name="所属用户",
    )
    net_id = models.CharField(max_length=80, unique=True, verbose_name="网号（模拟）")
    anchor_hash = models.CharField(max_length=66, unique=True, verbose_name="锚定哈希")
    commitment = models.CharField(max_length=66, verbose_name="承诺值")
    address = models.CharField(max_length=42, unique=True, verbose_name="链上地址")
    provider = models.CharField(
        max_length=16, choices=PROVIDER_CHOICES, default=PROVIDER_MOCK, verbose_name="锚定来源"
    )
    is_anchored = models.BooleanField(default=False, verbose_name="已上链锚定")
    register_tx = models.CharField(max_length=66, blank=True, verbose_name="锚定交易哈希")
    is_active = models.BooleanField(default=True, verbose_name="启用")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        verbose_name = "身份"
        verbose_name_plural = "身份"

    def __str__(self) -> str:
        return f"{self.nickname}（{self.address[:10]}…）"


class ScoreRecord(models.Model):
    """一次成功上链的评分。链上存 nullifier 与分数，链下存业务明细。"""

    identity = models.ForeignKey(Identity, on_delete=models.CASCADE, verbose_name="身份")
    book = models.ForeignKey(Book, on_delete=models.CASCADE, verbose_name="作品")
    nullifier = models.CharField(max_length=66, unique=True, verbose_name="票据编号")
    score = models.PositiveSmallIntegerField(verbose_name="分数")
    tx_hash = models.CharField(max_length=66, verbose_name="交易哈希")
    block_number = models.BigIntegerField(default=0, verbose_name="区块高度")
    gas_used = models.BigIntegerField(default=0, verbose_name="消耗 Gas")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="提交时间")

    class Meta:
        verbose_name = "评分记录"
        verbose_name_plural = "评分记录"
        unique_together = ("identity", "book")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.identity.nickname} → {self.book.title}：{self.score} 分"


class AnchorVerifyLog(models.Model):
    """网号核验流水，用于演示锚定过程。"""

    provider = models.CharField(max_length=16, verbose_name="核验渠道")
    request_id = models.CharField(max_length=64, blank=True, verbose_name="核验会话 ID")
    net_id = models.CharField(max_length=80, blank=True, verbose_name="网号（模拟）")
    anchor_hash = models.CharField(max_length=66, blank=True, verbose_name="锚定哈希")
    result = models.CharField(max_length=20, verbose_name="核验结果")
    detail = models.CharField(max_length=200, blank=True, verbose_name="说明")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="时间")

    class Meta:
        verbose_name = "锚定核验记录"
        verbose_name_plural = "锚定核验记录"
        ordering = ["-created_at"]


class AttemptLog(models.Model):
    """被合约或业务层拦截的尝试，用于攻击模拟统计。"""

    KIND_REPLAY = "replay"
    KIND_SYBIL = "sybil"
    KIND_FORGED = "forged"
    KIND_RANGE = "range"
    KIND_OTHER = "other"
    KIND_CHOICES = [
        (KIND_REPLAY, "重放刷分"),
        (KIND_SYBIL, "多身份协同"),
        (KIND_FORGED, "伪造身份/签名"),
        (KIND_RANGE, "越界分数"),
        (KIND_OTHER, "其他"),
    ]

    kind = models.CharField(max_length=16, choices=KIND_CHOICES, default=KIND_OTHER, verbose_name="类型")
    identity = models.ForeignKey(
        Identity, null=True, blank=True, on_delete=models.SET_NULL, verbose_name="身份"
    )
    book = models.ForeignKey(
        Book, null=True, blank=True, on_delete=models.SET_NULL, verbose_name="作品"
    )
    nullifier = models.CharField(max_length=66, blank=True, verbose_name="票据编号")
    reason = models.CharField(max_length=200, verbose_name="拦截原因")
    tx_hash = models.CharField(max_length=66, blank=True, verbose_name="交易哈希")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="时间")

    class Meta:
        verbose_name = "拦截记录"
        verbose_name_plural = "拦截记录"
        ordering = ["-created_at"]


class AttackRun(models.Model):
    """一次攻击模拟的结果，供论文引用。"""

    MODE_REPLAY = "replay"
    MODE_SYBIL = "sybil"
    MODE_FORGED = "forged"
    MODE_CHOICES = [
        (MODE_REPLAY, "重放攻击"),
        (MODE_SYBIL, "协同刷分"),
        (MODE_FORGED, "伪造提交"),
    ]

    mode = models.CharField(max_length=16, choices=MODE_CHOICES, verbose_name="攻击类型")
    book = models.ForeignKey(
        Book, null=True, blank=True, on_delete=models.SET_NULL, verbose_name="目标作品"
    )
    attempts = models.PositiveIntegerField(default=0, verbose_name="发起次数")
    succeeded = models.PositiveIntegerField(default=0, verbose_name="成功次数")
    blocked = models.PositiveIntegerField(default=0, verbose_name="拦截次数")
    detail = models.JSONField(default=dict, verbose_name="明细")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="时间")

    class Meta:
        verbose_name = "攻击模拟"
        verbose_name_plural = "攻击模拟"
        ordering = ["-created_at"]

    @property
    def block_rate(self) -> float:
        return round(self.blocked / self.attempts * 100, 1) if self.attempts else 0

    def __str__(self) -> str:
        return f"{self.get_mode_display()}：{self.blocked}/{self.attempts} 被拦截"
