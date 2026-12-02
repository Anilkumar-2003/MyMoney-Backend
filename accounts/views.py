from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsPinAuthenticated
from accounts.serializers import ChangePinSerializer, PinLoginSerializer
from accounts.services import (
    InvalidPinError,
    InvalidPinFormatError,
    PinNotConfiguredError,
    RateLimitExceededError,
    change_user_pin,
    get_client_ip,
    verify_pin_login,
)
from database.mongodb import DatabaseError


@method_decorator(csrf_protect, name='dispatch')
class LoginView(APIView):
    """Authenticate administrator using a 4-6 digit PIN and issue an HttpOnly session cookie."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PinLoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'success': False, 'error': 'PIN is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        pin = serializer.validated_data['pin']
        client_ip = get_client_ip(request._request)

        try:
            user = verify_pin_login(pin, client_ip)
        except RateLimitExceededError as exc:
            return Response(
                {'success': False, 'error': str(exc), 'retry_after': exc.retry_after},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        except (InvalidPinError, InvalidPinFormatError) as exc:
            return Response(
                {'success': False, 'error': str(exc)},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        except PinNotConfiguredError as exc:
            return Response(
                {'success': False, 'error': str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except DatabaseError:
            return Response(
                {'success': False, 'error': 'Database connection unavailable. Please try again.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        session = request._request.session
        session.flush()
        session['authenticated'] = True
        session['user_id'] = str(user['_id'])
        session['username'] = user['username']
        session.cycle_key()

        return Response(
            {
                'success': True,
                'authenticated': True,
                'message': 'Login successful',
            },
            status=status.HTTP_200_OK,
        )


@method_decorator(ensure_csrf_cookie, name='dispatch')
class MeView(APIView):
    """Check current session authentication state and issue a CSRF cookie."""

    permission_classes = [AllowAny]

    def get(self, request):
        is_auth = bool(request.user and getattr(request.user, 'is_authenticated', False))
        if is_auth:
            return Response(
                {
                    'authenticated': True,
                    'user': {
                        'id': request.user.id,
                        'username': request.user.username,
                    },
                },
                status=status.HTTP_200_OK,
            )
        return Response({'authenticated': False}, status=status.HTTP_200_OK)


class LogoutView(APIView):
    """Destroy the current authenticated session."""

    permission_classes = [IsPinAuthenticated]

    def post(self, request):
        request._request.session.flush()
        return Response(
            {'success': True, 'message': 'Logged out successfully'},
            status=status.HTTP_200_OK,
        )


class ChangePinView(APIView):
    """Verify current PIN, hash and store new PIN in MongoDB, and invalidate sessions."""

    permission_classes = [IsPinAuthenticated]

    def post(self, request):
        serializer = ChangePinSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'success': False, 'error': 'Current PIN and new PIN are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            change_user_pin(
                request.user.id,
                serializer.validated_data['current_pin'],
                serializer.validated_data['new_pin'],
            )
        except InvalidPinFormatError as exc:
            return Response({'success': False, 'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except InvalidPinError as exc:
            return Response({'success': False, 'error': str(exc)}, status=status.HTTP_401_UNAUTHORIZED)
        except PinNotConfiguredError as exc:
            return Response({'success': False, 'error': str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except DatabaseError:
            return Response(
                {'success': False, 'error': 'Database connection unavailable. Please try again.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        request._request.session.flush()
        return Response(
            {
                'success': True,
                'message': 'PIN changed successfully. Please log in again.',
                'reauth_required': True,
            },
            status=status.HTTP_200_OK,
        )
