from rest_framework import viewsets, permissions
from rest_framework.pagination import CursorPagination, PageNumberPagination
from rest_framework.views import APIView
from rest_framework.response import Response
from core.response import list_response
from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiResponse
from drf_spectacular.types import OpenApiTypes
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError

from .models import Subject, Tag, Level, LevelScheme, SubjectCategory
from .serializers import (
    SubjectSerializer, 
    TagSerializer,
    SubjectCardSerializer,
    SubjectDetailSerializer,
    SubjectSearchSerializer,
    SubjectSearchResponseSerializer,
    SubjectCategoryOptionSerializer,
    SubjectHighlightsQuerySerializer,
    SubjectHighlightsResponseSerializer,
)
from .services import search_subjects, get_subject_stats, get_homepage_subject_cards
from core.problem import problem

class ByIdCursorPagination(CursorPagination):
    ordering = "id"  # stable, unique ordering for cursor pagination


class SubjectPageNumberPagination(PageNumberPagination):
    """
    PageNumberPagination for legacy SubjectViewSet.
    Returns format: {"next": null, "previous": null, "results": [...]}
    """
    page_size = 100  # Large page size to minimize pagination
    page_size_query_param = "page_size"
    max_page_size = 1000

    def get_paginated_response(self, data):
        return Response({
            "next": self.get_next_link(),
            "previous": self.get_previous_link(),
            "results": data,
        })


class SubjectViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Legacy subject viewset - kept for backward compatibility.
    Returns format: {"next": null, "previous": null, "results": [...]}
    Use SubjectSearchView for the new Subjects page API.
    """
    queryset = Subject.objects.all()
    serializer_class = SubjectSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = SubjectPageNumberPagination


class SubjectSearchView(APIView):
    """
    Search and filter subjects for the Subjects listing page.
    Supports: search, category, level, rating, sort, pagination.
    """
    permission_classes = [permissions.AllowAny]

    @extend_schema(
        summary="Search and filter subjects",
        description="Search subjects with filters (category, level, rating) and pagination",
        parameters=[
            OpenApiParameter(name="q", required=False, type=str, location=OpenApiParameter.QUERY, description="Search in name/description"),
            OpenApiParameter(name="category", required=False, type=str, location=OpenApiParameter.QUERY, description="One of SubjectCategory values"),
            OpenApiParameter(name="level", required=False, type=str, location=OpenApiParameter.QUERY, description="Offer level tag (e.g. elementary, middle_school, A1)"),
            OpenApiParameter(name="ratingMin", required=False, type=OpenApiTypes.NUMBER, location=OpenApiParameter.QUERY, description="Minimum subject average rating (0-5)"),
            OpenApiParameter(name="sort", required=False, type=str, location=OpenApiParameter.QUERY, description="popularity|rating|price_low|price_high|name"),
            OpenApiParameter(name="page", required=False, type=int, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="limit", required=False, type=int, location=OpenApiParameter.QUERY, description="1-50"),
        ],
        responses={
            200: SubjectSearchResponseSerializer,
            400: OpenApiResponse(description="Validation error (RFC7807)"),
        },
    )
    def get(self, request):
        serializer = SubjectSearchSerializer(data=request.query_params)
        if not serializer.is_valid():
            # Raise to route through REST_FRAMEWORK[EXCEPTION_HANDLER] => RFC7807
            raise ValidationError({"code": "VALIDATION_ERROR", **serializer.errors})
        
        params = serializer.validated_data
        items, pagination_meta, listing_stats, stats_by_slug = search_subjects(params)
        
        # Serialize items
        serializer = SubjectCardSerializer(items, many=True, context={"statsBySlug": stats_by_slug})
        
        return Response({
            "items": serializer.data,
            "stats": listing_stats,
            "pagination": pagination_meta,
        })


class SubjectCategoriesView(APIView):
    """List available subject categories for UI filters."""

    permission_classes = [permissions.AllowAny]

    @extend_schema(
        summary="List subject categories",
        responses={200: SubjectCategoryOptionSerializer(many=True)},
    )
    def get(self, request):
        items = [
            {"value": value, "label": label}
            for value, label in SubjectCategory.choices
        ]
        items.sort(key=lambda it: (it["label"] or "").lower())
        return Response(items)


class SubjectDetailView(APIView):
    """
    Get detailed information about a subject including stats.
    """
    permission_classes = [permissions.AllowAny]

    @extend_schema(
        summary="Get subject details",
        description="Get detailed information about a subject including tutors count, price range, rating, and levels",
        responses={
            200: SubjectDetailSerializer,
            404: OpenApiResponse(description="Subject not found"),
        },
    )
    def get(self, request, subject_id_or_slug):
        # Try by ID first, then by slug
        try:
            subject_id = int(subject_id_or_slug)
            subject = get_object_or_404(Subject, id=subject_id)
        except ValueError:
            subject = get_object_or_404(Subject, slug=subject_id_or_slug)
        
        serializer = SubjectDetailSerializer(subject)
        return Response(serializer.data)


class SubjectHighlightsView(APIView):
    """Homepage cards: "Qualified teachers for each subject"."""

    permission_classes = [permissions.AllowAny]

    @extend_schema(
        summary="Homepage subject cards",
        description="Top subjects by qualified tutor count for the homepage section.",
        parameters=[
            OpenApiParameter(name="limit", required=False, type=int, location=OpenApiParameter.QUERY, description="1-24"),
        ],
        responses={200: SubjectHighlightsResponseSerializer},
    )
    def get(self, request):
        qs = SubjectHighlightsQuerySerializer(data=request.query_params)
        qs.is_valid(raise_exception=True)
        items = get_homepage_subject_cards(limit=qs.validated_data.get("limit", 12))
        return list_response(items=items)

class TagViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Tag.objects.all()
    serializer_class = TagSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = ByIdCursorPagination


class LevelsView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(responses={200: None}, description="Levels by scheme or grouped if no scheme provided. Use ?scheme=CEFR|AGEBAND|GENERIC3|K12|NONE")
    def get(self, request):
        scheme = request.query_params.get("scheme")
        if scheme:
            # normalize and validate
            normalized = scheme.upper().strip()
            valid = {sc for sc, _ in LevelScheme.choices}
            if normalized not in valid:
                return Response({"detail": "Unknown scheme"}, status=400)
            if normalized == LevelScheme.NONE:
                return Response([])
            codes = list(Level.objects.filter(scheme=normalized).order_by("order").values_list("code", flat=True))
            return Response(codes)
        # Grouped
        grouped = {}
        for sc, _ in LevelScheme.choices:
            if sc == LevelScheme.NONE:
                grouped[sc] = []
            else:
                grouped[sc] = list(Level.objects.filter(scheme=sc).order_by("order").values_list("code", flat=True))
        return Response(grouped)

        @extend_schema(responses={200: None}, description="List of available schemes")
        def list_schemes(self, request):
            schemes = [sc for sc, _ in LevelScheme.choices]
            return Response(schemes)

class SubjectLevelsView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(responses={200: None}, description="Levels for a specific subject slug according to its scheme")
    def get(self, request, slug: str):
        subj = Subject.objects.filter(slug=slug).first()
        if not subj:
            return Response({"detail": "Subject not found"}, status=404)
        if subj.level_scheme == LevelScheme.NONE:
            return Response([])
        codes = list(Level.objects.filter(scheme=subj.level_scheme).order_by("order").values_list("code", flat=True))
        return Response(codes)


class LevelSchemesView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(responses={200: None}, description="List of supported level schemes")
    def get(self, request):
        return Response([sc for sc, _ in LevelScheme.choices])


class ExamsView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(responses={200: None}, description="List of supported exam/prep tags")
    def get(self, request):
        return Response(["IELTS", "TOEFL", "Cambridge", "Business English"]) 
