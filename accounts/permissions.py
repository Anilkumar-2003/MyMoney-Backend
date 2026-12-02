from rest_framework.permissions import BasePermission


class IsPinAuthenticated(BasePermission):
    """Require an active PIN-authenticated session."""

    message = 'Authentication required. Please log in with your PIN.'

    def has_permission(self, request, view):
        return bool(request.user and getattr(request.user, 'is_authenticated', False))
