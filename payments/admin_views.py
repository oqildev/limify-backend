from __future__ import annotations
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAdminUser
from drf_spectacular.utils import extend_schema, OpenApiResponse
from django.shortcuts import get_object_or_404
from django.db import transaction

from .models import FeeConfig
from .serializers import FeeConfigSerializer, FeeConfigUpdateSerializer
from authapp.models import AuditLog


@extend_schema(tags=["Admin", "Fees"], summary="List & create fees", responses={200: FeeConfigSerializer(many=True)})
class AdminFeeListCreateView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        qs = FeeConfig.objects.all().order_by("-created_at")
        return Response(FeeConfigSerializer(qs, many=True).data)

    @transaction.atomic
    def post(self, request):
        ser = FeeConfigSerializer(data=request.data)
        if not ser.is_valid():
            return Response(ser.errors, status=status.HTTP_400_BAD_REQUEST)
        obj = FeeConfig(**ser.validated_data)
        obj.created_by = request.user
        obj.updated_by = request.user
        obj.save()
        # If activating, make it exclusive and bust cache
        if obj.is_active:
            FeeConfig.activate_exclusive(obj)
        AuditLog.write("admin.fee.create", user=request.user, entity="fee", entity_id=str(obj.id), meta={"percent": obj.percent, "key": obj.key})
        return Response(FeeConfigSerializer(obj).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Admin", "Fees"], summary="Retrieve/Update/Delete fee")
class AdminFeeDetailView(APIView):
    permission_classes = [IsAdminUser]

    def get_object(self, id: int) -> FeeConfig:
        return get_object_or_404(FeeConfig, id=id)

    def get(self, request, id: int):
        obj = self.get_object(id)
        return Response(FeeConfigSerializer(obj).data)

    @transaction.atomic
    def patch(self, request, id: int):
        obj = self.get_object(id)
        ser = FeeConfigUpdateSerializer(obj, data=request.data, partial=True)
        if not ser.is_valid():
            return Response(ser.errors, status=status.HTTP_400_BAD_REQUEST)
        obj = ser.save(updated_by=request.user)
        if ser.validated_data.get("is_active"):
            FeeConfig.activate_exclusive(obj)
        AuditLog.write("admin.fee.update", user=request.user, entity="fee", entity_id=str(obj.id), meta=ser.validated_data)
        return Response(FeeConfigSerializer(obj).data)

    @transaction.atomic
    def delete(self, request, id: int):
        obj = self.get_object(id)
        obj.delete()
        AuditLog.write("admin.fee.delete", user=request.user, entity="fee", entity_id=str(id))
        return Response(status=status.HTTP_204_NO_CONTENT)
