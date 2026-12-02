from bson import ObjectId
from rest_framework.authentication import SessionAuthentication


class MongoUserPrincipal:
    """Lightweight authenticated user principal backed by MongoDB ObjectId."""

    def __init__(self, user_id: str, username: str):
        self.id = str(user_id)
        self.pk = str(user_id)
        self.object_id = ObjectId(user_id)
        self.username = username
        self.is_authenticated = True
        self.is_active = True

    def __str__(self) -> str:
        return self.username


class PinSessionAuthentication(SessionAuthentication):
    """Session-based authentication storing MongoDB user_id in Django's secure session."""

    def authenticate(self, request):
        django_request = request._request
        session = getattr(django_request, 'session', None)
        if not session:
            return None

        if not session.get('authenticated'):
            return None

        user_id = session.get('user_id')
        username = session.get('username', 'admin')
        if not user_id or not ObjectId.is_valid(str(user_id)):
            return None

        self.enforce_csrf(request)
        return (MongoUserPrincipal(str(user_id), username), None)

    def authenticate_header(self, request):
        return 'Session'
