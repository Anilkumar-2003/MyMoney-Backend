from django.urls import path

from transactions.views import (
    AppSettingsView,
    DashboardSummaryView,
    MonthlySummaryView,
    RecentTransactionsView,
    TransactionDetailView,
    TransactionListCreateView,
    TransactionsByCategoryView,
    TransactionsByDateView,
    TransactionsByMonthView,
    TransactionsByTypeView,
)

urlpatterns = [
    path('dashboard/', DashboardSummaryView.as_view(), name='dashboard-summary'),
    path('dashboard/recent/', RecentTransactionsView.as_view(), name='dashboard-recent'),
    path('transactions/by-date/', TransactionsByDateView.as_view(), name='transactions-by-date'),
    path('transactions/by-month/', TransactionsByMonthView.as_view(), name='transactions-by-month'),
    path('transactions/by-type/', TransactionsByTypeView.as_view(), name='transactions-by-type'),
    path('transactions/by-category/', TransactionsByCategoryView.as_view(), name='transactions-by-category'),
    path('transactions/monthly-summary/', MonthlySummaryView.as_view(), name='transactions-monthly-summary'),
    path('transactions/', TransactionListCreateView.as_view(), name='transactions-list-create'),
    path('transactions/<str:tx_id>/', TransactionDetailView.as_view(), name='transactions-detail'),
    path('settings/', AppSettingsView.as_view(), name='app-settings'),
]
