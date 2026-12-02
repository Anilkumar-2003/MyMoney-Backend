from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsPinAuthenticated
from database.mongodb import DatabaseError
from transactions.serializers import AppSettingsSerializer, TransactionInputSerializer
from transactions.services.dashboard_service import (
    get_dashboard_summary,
    get_monthly_expense_summary,
    get_recent_transactions,
)
from transactions.services.transaction_service import (
    InvalidObjectIdError,
    TransactionNotFoundError,
    ValidationServiceError,
    create_transaction,
    delete_transaction,
    get_app_settings,
    get_transaction_by_id,
    list_transactions,
    update_app_settings,
    update_transaction,
)


def _parse_int(value, name: str, default=None):
    if value in (None, ''):
        return default
    try:
        return int(value)
    except (ValueError, TypeError) as exc:
        raise ValidationServiceError(f'{name} must be an integer.') from exc


def _service_error_response(exc: Exception) -> Response:
    if isinstance(exc, (InvalidObjectIdError, ValidationServiceError)):
        return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, TransactionNotFoundError):
        return Response({'error': str(exc)}, status=status.HTTP_404_NOT_FOUND)
    if isinstance(exc, DatabaseError):
        return Response(
            {'error': 'Database service temporarily unavailable. Please try again.'},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    return Response(
        {'error': 'An unexpected error occurred.'},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


class DashboardSummaryView(APIView):
    permission_classes = [IsPinAuthenticated]

    def get(self, request):
        try:
            month = _parse_int(request.query_params.get('month'), 'month')
            year = _parse_int(request.query_params.get('year'), 'year')
            summary = get_dashboard_summary(request.user.id, month=month, year=year)
            return Response(summary, status=status.HTTP_200_OK)
        except Exception as exc:
            return _service_error_response(exc)


class RecentTransactionsView(APIView):
    permission_classes = [IsPinAuthenticated]

    def get(self, request):
        try:
            limit = _parse_int(request.query_params.get('limit'), 'limit', default=5)
            items = get_recent_transactions(request.user.id, limit=limit)
            return Response({'items': items}, status=status.HTTP_200_OK)
        except Exception as exc:
            return _service_error_response(exc)


class TransactionListCreateView(APIView):
    permission_classes = [IsPinAuthenticated]

    def get(self, request):
        try:
            page = _parse_int(request.query_params.get('page'), 'page', default=1)
            limit = _parse_int(request.query_params.get('limit'), 'limit', default=10)
            month = _parse_int(request.query_params.get('month'), 'month')
            year = _parse_int(request.query_params.get('year'), 'year')
            data = list_transactions(
                request.user.id,
                page=page,
                limit=limit,
                tx_type=request.query_params.get('type'),
                category=request.query_params.get('category'),
                date_str=request.query_params.get('date'),
                month=month,
                year=year,
            )
            return Response(data, status=status.HTTP_200_OK)
        except Exception as exc:
            return _service_error_response(exc)

    def post(self, request):
        serializer = TransactionInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'error': 'Invalid transaction data.', 'details': serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            tx = create_transaction(request.user.id, serializer.validated_data)
            return Response(tx, status=status.HTTP_201_CREATED)
        except Exception as exc:
            return _service_error_response(exc)


class TransactionDetailView(APIView):
    permission_classes = [IsPinAuthenticated]

    def get(self, request, tx_id):
        try:
            tx = get_transaction_by_id(request.user.id, tx_id)
            return Response(tx, status=status.HTTP_200_OK)
        except Exception as exc:
            return _service_error_response(exc)

    def put(self, request, tx_id):
        serializer = TransactionInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'error': 'Invalid transaction data.', 'details': serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            tx = update_transaction(request.user.id, tx_id, serializer.validated_data)
            return Response(tx, status=status.HTTP_200_OK)
        except Exception as exc:
            return _service_error_response(exc)

    def delete(self, request, tx_id):
        try:
            delete_transaction(request.user.id, tx_id)
            return Response(
                {'success': True, 'message': 'Transaction deleted successfully.'},
                status=status.HTTP_200_OK,
            )
        except Exception as exc:
            return _service_error_response(exc)


class TransactionsByDateView(APIView):
    permission_classes = [IsPinAuthenticated]

    def get(self, request):
        date_str = request.query_params.get('date')
        if not date_str:
            return Response({'error': 'date query parameter is required (YYYY-MM-DD).'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            page = _parse_int(request.query_params.get('page'), 'page', default=1)
            limit = _parse_int(request.query_params.get('limit'), 'limit', default=20)
            data = list_transactions(request.user.id, page=page, limit=limit, date_str=date_str)
            return Response(data, status=status.HTTP_200_OK)
        except Exception as exc:
            return _service_error_response(exc)


class TransactionsByMonthView(APIView):
    permission_classes = [IsPinAuthenticated]

    def get(self, request):
        try:
            month = _parse_int(request.query_params.get('month'), 'month')
            year = _parse_int(request.query_params.get('year'), 'year')
            if month is None or year is None:
                return Response(
                    {'error': 'month and year query parameters are required.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            page = _parse_int(request.query_params.get('page'), 'page', default=1)
            limit = _parse_int(request.query_params.get('limit'), 'limit', default=20)
            data = list_transactions(request.user.id, page=page, limit=limit, month=month, year=year)
            return Response(data, status=status.HTTP_200_OK)
        except Exception as exc:
            return _service_error_response(exc)


class TransactionsByTypeView(APIView):
    permission_classes = [IsPinAuthenticated]

    def get(self, request):
        tx_type = request.query_params.get('type')
        if not tx_type:
            return Response({'error': 'type query parameter is required (CREDIT or DEBIT).'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            page = _parse_int(request.query_params.get('page'), 'page', default=1)
            limit = _parse_int(request.query_params.get('limit'), 'limit', default=20)
            data = list_transactions(request.user.id, page=page, limit=limit, tx_type=tx_type)
            return Response(data, status=status.HTTP_200_OK)
        except Exception as exc:
            return _service_error_response(exc)


class TransactionsByCategoryView(APIView):
    permission_classes = [IsPinAuthenticated]

    def get(self, request):
        category = request.query_params.get('category')
        if not category:
            return Response({'error': 'category query parameter is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            page = _parse_int(request.query_params.get('page'), 'page', default=1)
            limit = _parse_int(request.query_params.get('limit'), 'limit', default=20)
            data = list_transactions(request.user.id, page=page, limit=limit, category=category)
            return Response(data, status=status.HTTP_200_OK)
        except Exception as exc:
            return _service_error_response(exc)


class MonthlySummaryView(APIView):
    permission_classes = [IsPinAuthenticated]

    def get(self, request):
        try:
            year = _parse_int(request.query_params.get('year'), 'year')
            summary = get_monthly_expense_summary(request.user.id, year=year)
            return Response(summary, status=status.HTTP_200_OK)
        except Exception as exc:
            return _service_error_response(exc)


class AppSettingsView(APIView):
    permission_classes = [IsPinAuthenticated]

    def get(self, request):
        try:
            settings_data = get_app_settings(request.user.id)
            return Response(settings_data, status=status.HTTP_200_OK)
        except Exception as exc:
            return _service_error_response(exc)

    def put(self, request):
        serializer = AppSettingsSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'error': 'Invalid settings payload.', 'details': serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            updated = update_app_settings(request.user.id, serializer.validated_data)
            return Response(updated, status=status.HTTP_200_OK)
        except Exception as exc:
            return _service_error_response(exc)
