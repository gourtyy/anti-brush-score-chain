from apps.accounts.permissions import allowed_menus


def nav_menus(request):
    """把当前用户可见菜单注入模板，驱动侧边栏与页面标题。"""
    menus = allowed_menus(request.user)
    current = ""
    match = getattr(request, "resolver_match", None)
    if match:
        for menu in menus:
            if menu.url_name and menu.url_name == match.url_name:
                current = menu.name
                break
    return {"nav_menus": menus, "current_menu_name": current}
