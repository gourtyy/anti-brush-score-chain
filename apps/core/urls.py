from django.urls import path

from apps.core import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("identity/", views.identity_list, name="identity_list"),
    path("anchor/<int:pk>/", views.identity_anchor, name="identity_anchor"),
    path("score/", views.score_index, name="score_index"),
    path("my-scores/", views.my_scores, name="my_scores"),
    path("books/", views.book_manage, name="book_manage"),
    path("books/<int:pk>/edit/", views.book_edit, name="book_edit"),
    path("ranking/", views.ranking, name="ranking"),
    path("stats/", views.stats_index, name="stats_index"),
    path("stats/reconcile/", views.reconcile_scores, name="reconcile_scores"),
    path("attempts/", views.attempts_index, name="attempts_index"),
    path("attack/", views.attack_index, name="attack_index"),
    path("export/<str:kind>/", views.export_csv, name="export_csv"),
]
