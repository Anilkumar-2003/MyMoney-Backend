import logging
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed, NotAuthenticated, PermissionDenied, Throttled
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)


def custom_exception_handler(exc, context):
    """Return consistent JSON error payloads without leaking internal details."""
    response = exception_handler(exc, context)

    if response is not None:
        detail = response.data
        if isinstance(exc, (NotAuthenticated, AuthenticationFailed)):
            response.status_code = status.HTTP_401_UNAUTHORIZED
            message = detail.get('detail') if isinstance(detail, dict) else 'Authentication required.'
            response.data = {'error': str(message), 'code': 'authentication_required'}
        elif isinstance(exc, PermissionDenied):
            message = detail.get('detail') if isinstance(detail, dict) else 'Forbidden.'
            response.data = {'error': str(message), 'code': 'forbidden'}
        elif isinstance(exc, Throttled):
            response.data = {
                'error': 'Too many requests. Please try again later.',
                'code': 'rate_limited',
                'retry_after': exc.wait,
            }
        elif isinstance(detail, dict) and 'error' not in detail:
            if 'detail' in detail:
                response.data = {'error': str(detail['detail']), 'code': 'request_error'}
            else:
                response.data = {
                    'error': 'Validation failed.',
                    'code': 'validation_error',
                    'details': detail,
                }
        return response

    logger.exception('Unhandled server exception in API view')
    return Response(
        {'error': 'An unexpected server error occurred.', 'code': 'server_error'},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )

