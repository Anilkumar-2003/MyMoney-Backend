from decimal import Decimal
import re
from rest_framework import serializers

from transactions.services.transaction_service import (
    TRANSACTION_CATEGORIES,
    TRANSACTION_TYPES,
)

TIME_HHMM_PATTERN = re.compile(r'^([01]\d|2[0-3]):[0-5]\d$')


class TransactionInputSerializer(serializers.Serializer):
    amount = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=True,
    )
    type = serializers.ChoiceField(choices=TRANSACTION_TYPES, required=True)
    category = serializers.ChoiceField(choices=TRANSACTION_CATEGORIES, required=True)
    description = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        max_length=300,
        default='',
    )
    date = serializers.DateField(required=True, format='%Y-%m-%d', input_formats=['%Y-%m-%d'])

    def validate_type(self, value):
        return str(value).upper()


class AppSettingsSerializer(serializers.Serializer):
    currency = serializers.CharField(required=False, max_length=10, default='INR')
    reminders_enabled = serializers.BooleanField(required=False, default=True)
    reminder_start = serializers.RegexField(
        regex=TIME_HHMM_PATTERN,
        required=False,
        default='06:00',
        error_messages={'invalid': 'reminder_start must be in HH:MM 24-hour format.'},
    )
    reminder_end = serializers.RegexField(
        regex=TIME_HHMM_PATTERN,
        required=False,
        default='22:00',
        error_messages={'invalid': 'reminder_end must be in HH:MM 24-hour format.'},
    )
