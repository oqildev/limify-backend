from __future__ import annotations
from rest_framework import serializers
from .models import FeeConfig


class FeeConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = FeeConfig
        fields = [
            "id",
            "key",
            "percent",
            "is_active",
            "valid_from",
            "valid_to",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_percent(self, value: int) -> int:
        if value < 0 or value > 100:
            raise serializers.ValidationError("percent must be between 0 and 100")
        return value


class FeeConfigUpdateSerializer(FeeConfigSerializer):
    class Meta(FeeConfigSerializer.Meta):
        read_only_fields = ["id", "created_at", "updated_at", "key"]
