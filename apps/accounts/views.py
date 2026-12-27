"""登录之外的账号操作：读者自助注册（注册即绑定模拟网号）。"""
import uuid

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect, render

from apps.accounts.models import Role, User, UserRole
from apps.core.models import AnchorVerifyLog, Identity
from chain import service


def register(request):
    if request.user.is_authenticated:
        messages.info(request, "你当前已登录，如需注册新身份请先退出登录")
        return redirect("dashboard")

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        password2 = request.POST.get("password2", "")
        display_name = request.POST.get("display_name", "").strip() or username
        net_id = request.POST.get("net_id", "").strip()

        errors = []
        if not username or not net_id:
            errors.append("用户名和模拟网号都不能为空")
        try:
            validate_password(
                password, user=User(username=username, display_name=display_name)
            )
        except ValidationError as err:
            errors.extend(err.messages)
        if password != password2:
            errors.append("两次输入的密码不一致")
        if User.objects.filter(username=username).exists():
            errors.append("该用户名已被注册")
        if net_id and (
            User.objects.filter(net_id=net_id).exists()
            or Identity.objects.filter(net_id=net_id).exists()
        ):
            errors.append("该网号已绑定其他账号")

        if errors:
            for item in errors:
                messages.error(request, item)
            return render(request, "register.html", {"form": request.POST})

        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    username=username,
                    password=password,
                    display_name=display_name,
                    net_id=net_id,
                )
                role = Role.objects.filter(code="reader").first()
                if role:
                    UserRole.objects.create(user=user, role=role)

                identity = service.build_identity(display_name, net_id)
                identity.user = user
                identity.save()
                AnchorVerifyLog.objects.create(
                    provider=Identity.PROVIDER_MOCK,
                    request_id=uuid.uuid4().hex[:16],
                    net_id=net_id,
                    anchor_hash=identity.anchor_hash,
                    result="verified",
                    detail="注册时模拟网证核验通过",
                )
        except Exception as err:  # noqa: BLE001
            messages.error(request, f"注册失败，账号与身份均未写入：{err}")
            return render(request, "register.html", {"form": request.POST})

        login(request, user)
        messages.success(
            request,
            "注册成功，你的读者身份已生成；待平台完成链上锚定后即可提交评分",
        )
        return redirect("identity_list")

    return render(request, "register.html")
