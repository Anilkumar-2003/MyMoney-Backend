from django.urls import path

from accounts.views import ChangePinView, LoginView, LogoutView, MeView

urlpatterns = [
    path('login/', LoginView.as_view(), name='auth-login'),
    path('me/', MeView.as_view(), name='auth-me'),
    path('logout/', LogoutView.as_view(), name='auth-logout'),
    path('change-pin/', ChangePinView.as_view(), name='auth-change-pin'),
]
