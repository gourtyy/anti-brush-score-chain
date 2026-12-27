"""核心反刷分机制回归测试：去重、伪造、越权、前置校验。

运行：python manage.py test apps.core
这些用例不依赖 Ganache，链上调用全部用 mock 替换。
"""
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.core.models import AttemptLog, Book, Identity, ScoreRecord
from chain import service

User = get_user_model()


def make_identity(user, nickname="读者甲", net_id="NID-T-0001", anchored=True):
    suffix = str(len(Identity.objects.all()) + 1)
    return Identity.objects.create(
        nickname=nickname,
        user=user,
        net_id=net_id,
        anchor_hash="0x" + suffix.rjust(64, "a"),
        commitment="0x" + suffix.rjust(64, "b"),
        address="0x" + suffix.rjust(40, "c"),
        is_anchored=anchored,
    )


class ScoreViewTests(TestCase):
    """打分页的业务前置校验，全部在调用链之前拦截。"""

    def setUp(self):
        self.user = User.objects.create_user(username="reader", password="reader123456")
        self.identity = make_identity(self.user)
        self.book = Book.objects.create(title="测试书", author="作者")
        self.client.force_login(self.user)

    def _post(self, identity, book, score=8):
        return self.client.post(
            "/score/", {"identity": identity.pk, "book": book.pk, "score": score}
        )

    def test_duplicate_score_blocked_before_chain(self):
        """同一身份对同一本书再次提交：本地预检拦截，不调用合约。"""
        ScoreRecord.objects.create(
            identity=self.identity,
            book=self.book,
            score=8,
            nullifier="0x" + "d" * 64,
            tx_hash="0x" + "e" * 64,
        )
        with patch("apps.core.views.service.submit_score") as submit:
            resp = self._post(self.identity, self.book, 9)
        submit.assert_not_called()
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(ScoreRecord.objects.count(), 1)
        self.assertTrue(
            AttemptLog.objects.filter(kind=AttemptLog.KIND_REPLAY, book=self.book).exists()
        )

    def test_scoring_other_users_identity_forbidden(self):
        """用别人的身份打分：403，不产生任何记录。"""
        other = User.objects.create_user(username="other", password="other12345")
        other_identity = make_identity(other, "读者乙", "NID-T-0002")
        with patch("apps.core.views.service.submit_score") as submit:
            resp = self._post(other_identity, self.book, 10)
        submit.assert_not_called()
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(ScoreRecord.objects.count(), 0)

    def test_inactive_book_rejected(self):
        """下架作品不能打分。"""
        self.book.is_active = False
        self.book.save(update_fields=["is_active"])
        with patch("apps.core.views.service.submit_score") as submit:
            resp = self._post(self.identity, self.book, 9)
        submit.assert_not_called()
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(ScoreRecord.objects.count(), 0)

    def test_unanchored_identity_rejected(self):
        """未完成链上锚定的身份不能打分。"""
        pending = make_identity(self.user, "待锚定", "NID-T-0003", anchored=False)
        with patch("apps.core.views.service.submit_score") as submit:
            resp = self._post(pending, self.book, 9)
        submit.assert_not_called()
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(ScoreRecord.objects.count(), 0)


class RevertClassificationTests(TestCase):
    """合约 revert 应被翻译成中文并归入正确的拦截类型。"""

    def setUp(self):
        self.user = User.objects.create_user(username="reader2", password="reader123456")
        self.identity = make_identity(self.user)
        self.book = Book.objects.create(title="另一本书", author="作者")

    def _submit_with_revert(self, message):
        contract = MagicMock()
        contract.functions.computeNullifier.return_value.call.return_value = b"\x11" * 32
        with patch("chain.service.client.get_contract", return_value=contract), patch(
            "chain.service.client.sign_score", return_value=b"signature"
        ), patch(
            "chain.service.client.send",
            side_effect=Exception({"message": f"execution reverted: {message}"}),
        ):
            return service.submit_score(self.identity, self.book, 9)

    def test_duplicate_revert_is_replay(self):
        with self.assertRaises(service.BusinessError) as ctx:
            self._submit_with_revert("nullifier already used")
        self.assertIn("打过分", str(ctx.exception))
        self.assertTrue(AttemptLog.objects.filter(kind=AttemptLog.KIND_REPLAY).exists())

    def test_signature_revert_is_forged(self):
        with self.assertRaises(service.BusinessError) as ctx:
            self._submit_with_revert("signature mismatch")
        self.assertIn("签名校验失败", str(ctx.exception))
        self.assertTrue(AttemptLog.objects.filter(kind=AttemptLog.KIND_FORGED).exists())

    def test_out_of_range_revert_is_range(self):
        with self.assertRaises(service.BusinessError) as ctx:
            self._submit_with_revert("score must be 1-10")
        self.assertIn("1-10", str(ctx.exception))
        self.assertTrue(AttemptLog.objects.filter(kind=AttemptLog.KIND_RANGE).exists())
