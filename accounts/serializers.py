from rest_framework import serializers


class PinLoginSerializer(serializers.Serializer):
    pin = serializers.CharField(required=True, allow_blank=False, max_length=12, trim_whitespace=True)


class ChangePinSerializer(serializers.Serializer):
    current_pin = serializers.CharField(required=True, allow_blank=False, max_length=12, trim_whitespace=True)
    new_pin = serializers.CharField(required=True, allow_blank=False, max_length=12, trim_whitespace=True)
