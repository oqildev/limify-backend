"""
Standard API response utilities for consistent response format across all endpoints.

All list/paginated endpoints should use this format:
{
    "items": [...],          # Array of items (REQUIRED for lists)
    "cursor": {              # Pagination info (optional)
        "next": "...",       # Next page cursor
        "prev": "..."        # Previous page cursor (optional)
    },
    "total": 123,            # Total count (optional, if expensive don't include)
    "limit": 20,             # Items per page
    "hasMore": true          # Whether more items exist
}

Single item responses return the item directly or wrapped in semantic key:
- GET /tutors/:id -> { tutor data }
    - (legacy) bookings endpoints removed

Usage examples:
    from core.response import paginated_response, list_response
    
    # For paginated lists with cursor
    return paginated_response(
        items=serializer.data,
        next_cursor=next_cursor,
        limit=limit,
        has_more=has_more,
    )
    
    # For simple lists without pagination
    return list_response(items=serializer.data)
"""
from __future__ import annotations

from typing import Any, TypeVar
from rest_framework.response import Response

T = TypeVar("T")


def paginated_response(
    items: list[Any],
    *,
    next_cursor: str | None = None,
    prev_cursor: str | None = None,
    total: int | None = None,
    limit: int | None = None,
    has_more: bool | None = None,
    offset: int | None = None,
    status: int = 200,
    extra: dict[str, Any] | None = None,
) -> Response:
    """
    Create a standardized paginated response.
    
    Args:
        items: List of serialized items
        next_cursor: Cursor for next page (for cursor pagination)
        prev_cursor: Cursor for previous page (optional)
        total: Total count of items (omit if expensive to compute)
        limit: Number of items per page
        has_more: Whether more items exist beyond this page
        offset: Current offset (for offset pagination, mutually exclusive with cursor)
        status: HTTP status code (default 200)
        extra: Additional fields to include in response root
    
    Returns:
        DRF Response with standardized format
    """
    data: dict[str, Any] = {"items": items}
    
    # Cursor-based pagination
    if next_cursor is not None or prev_cursor is not None:
        cursor_obj: dict[str, str] = {}
        if next_cursor:
            cursor_obj["next"] = next_cursor
        if prev_cursor:
            cursor_obj["prev"] = prev_cursor
        data["cursor"] = cursor_obj
    
    # Offset-based pagination
    if offset is not None:
        data["offset"] = offset
    
    # Optional metadata
    if total is not None:
        data["total"] = total
    if limit is not None:
        data["limit"] = limit
    if has_more is not None:
        data["hasMore"] = has_more
    
    # Merge extra fields
    if extra:
        data.update(extra)
    
    return Response(data, status=status)


def list_response(
    items: list[Any],
    *,
    total: int | None = None,
    status: int = 200,
    extra: dict[str, Any] | None = None,
) -> Response:
    """
    Create a standardized list response without pagination.
    
    Args:
        items: List of serialized items
        total: Total count (optional, defaults to len(items))
        status: HTTP status code (default 200)
        extra: Additional fields to include in response root
    
    Returns:
        DRF Response with standardized format
    """
    data: dict[str, Any] = {"items": items}
    
    if total is not None:
        data["total"] = total
    
    if extra:
        data.update(extra)
    
    return Response(data, status=status)


def item_response(
    item: Any,
    *,
    status: int = 200,
    extra: dict[str, Any] | None = None,
) -> Response:
    """
    Create a response for a single item.
    
    For single item endpoints, we return the item data directly
    (not wrapped in 'items' array).
    
    Args:
        item: Serialized item data (dict)
        status: HTTP status code (default 200)
        extra: Additional fields to merge into response
    
    Returns:
        DRF Response
    """
    if isinstance(item, dict):
        data = {**item}
        if extra:
            data.update(extra)
    else:
        data = item
    
    return Response(data, status=status)


def success_response(
    message: str | None = None,
    *,
    status: int = 200,
    data: dict[str, Any] | None = None,
) -> Response:
    """
    Create a success response for operations that don't return data.
    
    Args:
        message: Optional success message
        status: HTTP status code (default 200)
        data: Optional additional data
    
    Returns:
        DRF Response
    """
    response_data: dict[str, Any] = {"success": True}
    
    if message:
        response_data["message"] = message
    
    if data:
        response_data.update(data)
    
    return Response(response_data, status=status)


def created_response(
    item: Any,
    *,
    extra: dict[str, Any] | None = None,
) -> Response:
    """
    Create a response for newly created resource (HTTP 201).
    
    Args:
        item: Serialized item data
        extra: Additional fields to merge
    
    Returns:
        DRF Response with status 201
    """
    return item_response(item, status=201, extra=extra)


# Pagination helpers

class CursorPaginator:
    """
    Helper class for cursor-based pagination.
    
    Usage:
        paginator = CursorPaginator(queryset, limit=20, cursor=request.GET.get('cursor'))
        items = paginator.get_page()
        return paginated_response(
            items=MySerializer(items, many=True).data,
            next_cursor=paginator.next_cursor,
            limit=paginator.limit,
            has_more=paginator.has_more,
        )
    """
    
    def __init__(
        self,
        queryset,
        *,
        limit: int = 20,
        cursor: str | None = None,
        cursor_field: str = "id",
        max_limit: int = 100,
    ):
        self.queryset = queryset
        self.limit = min(limit, max_limit)
        self.cursor = cursor
        self.cursor_field = cursor_field
        self.next_cursor: str | None = None
        self.has_more: bool = False
    
    def get_page(self) -> list:
        """Fetch one page of items."""
        qs = self.queryset
        
        # Apply cursor filter
        if self.cursor:
            qs = qs.filter(**{f"{self.cursor_field}__lt": self.cursor})
        
        # Fetch limit + 1 to check if more exist
        items = list(qs.order_by(f"-{self.cursor_field}")[:self.limit + 1])
        
        # Check if more items exist
        if len(items) > self.limit:
            self.has_more = True
            items = items[:self.limit]
        
        # Set next cursor
        if items and self.has_more:
            self.next_cursor = str(getattr(items[-1], self.cursor_field))
        
        return items


def offset_paginate(
    queryset,
    offset: int = 0,
    limit: int = 20,
    max_limit: int = 100,
) -> tuple[list, int, bool]:
    """
    Simple offset-based pagination helper.
    
    Args:
        queryset: Django queryset
        offset: Starting offset
        limit: Items per page
        max_limit: Maximum allowed limit
    
    Returns:
        Tuple of (items, next_offset, has_more)
    """
    limit = min(limit, max_limit)
    items = list(queryset[offset:offset + limit + 1])
    
    has_more = len(items) > limit
    if has_more:
        items = items[:limit]
    
    next_offset = offset + len(items) if has_more else None
    
    return items, next_offset, has_more
