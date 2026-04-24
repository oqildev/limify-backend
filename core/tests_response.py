"""
Tests for core.response module - standard API response format.
"""
import pytest
from rest_framework.test import APIRequestFactory
from core.response import (
    paginated_response,
    list_response,
    item_response,
    success_response,
    created_response,
    CursorPaginator,
    offset_paginate,
)


class TestPaginatedResponse:
    """Tests for paginated_response function."""

    def test_basic_paginated_response(self):
        items = [{"id": 1}, {"id": 2}]
        resp = paginated_response(items=items)
        
        assert resp.status_code == 200
        assert resp.data["items"] == items

    def test_with_cursor_pagination(self):
        items = [{"id": 1}]
        resp = paginated_response(
            items=items,
            next_cursor="abc123",
            limit=20,
            has_more=True,
        )
        
        assert resp.data["items"] == items
        assert resp.data["cursor"]["next"] == "abc123"
        assert resp.data["limit"] == 20
        assert resp.data["hasMore"] is True

    def test_with_total(self):
        items = [{"id": 1}]
        resp = paginated_response(items=items, total=100)
        
        assert resp.data["total"] == 100

    def test_with_offset_pagination(self):
        items = [{"id": 1}]
        resp = paginated_response(
            items=items,
            offset=20,
            limit=10,
            has_more=True,
        )
        
        assert resp.data["offset"] == 20
        assert resp.data["limit"] == 10
        assert resp.data["hasMore"] is True

    def test_with_extra_fields(self):
        items = [{"id": 1}]
        resp = paginated_response(
            items=items,
            extra={"customField": "value"},
        )
        
        assert resp.data["customField"] == "value"


class TestListResponse:
    """Tests for list_response function."""

    def test_basic_list_response(self):
        items = [{"id": 1}, {"id": 2}]
        resp = list_response(items=items)
        
        assert resp.status_code == 200
        assert resp.data["items"] == items

    def test_with_total(self):
        items = [{"id": 1}]
        resp = list_response(items=items, total=50)
        
        assert resp.data["total"] == 50

    def test_with_extra_fields(self):
        items = [{"id": 1}]
        resp = list_response(
            items=items,
            extra={"meta": {"version": "1.0"}},
        )
        
        assert resp.data["meta"]["version"] == "1.0"


class TestItemResponse:
    """Tests for item_response function."""

    def test_basic_item_response(self):
        item = {"id": 1, "name": "Test"}
        resp = item_response(item=item)
        
        assert resp.status_code == 200
        assert resp.data["id"] == 1
        assert resp.data["name"] == "Test"

    def test_with_extra_fields(self):
        item = {"id": 1}
        resp = item_response(item=item, extra={"computed": True})
        
        assert resp.data["id"] == 1
        assert resp.data["computed"] is True

    def test_custom_status(self):
        item = {"id": 1}
        resp = item_response(item=item, status=201)
        
        assert resp.status_code == 201


class TestSuccessResponse:
    """Tests for success_response function."""

    def test_basic_success(self):
        resp = success_response()
        
        assert resp.status_code == 200
        assert resp.data["success"] is True

    def test_with_message(self):
        resp = success_response(message="Operation completed")
        
        assert resp.data["message"] == "Operation completed"

    def test_with_data(self):
        resp = success_response(data={"count": 5})
        
        assert resp.data["count"] == 5


class TestCreatedResponse:
    """Tests for created_response function."""

    def test_created_response(self):
        item = {"id": 1, "name": "New item"}
        resp = created_response(item=item)
        
        assert resp.status_code == 201
        assert resp.data["id"] == 1


class TestOffsetPaginate:
    """Tests for offset_paginate helper."""

    def test_basic_pagination(self):
        # Mock queryset as list
        class MockQueryset(list):
            def __getitem__(self, key):
                if isinstance(key, slice):
                    return list.__getitem__(self, key)
                return list.__getitem__(self, key)
        
        qs = MockQueryset(range(100))
        items, next_offset, has_more = offset_paginate(qs, offset=0, limit=20)
        
        assert len(items) == 20
        assert next_offset == 20
        assert has_more is True

    def test_last_page(self):
        class MockQueryset(list):
            def __getitem__(self, key):
                if isinstance(key, slice):
                    return list.__getitem__(self, key)
                return list.__getitem__(self, key)
        
        qs = MockQueryset(range(25))
        items, next_offset, has_more = offset_paginate(qs, offset=20, limit=20)
        
        assert len(items) == 5
        assert next_offset is None
        assert has_more is False

    def test_max_limit_enforcement(self):
        class MockQueryset(list):
            def __getitem__(self, key):
                if isinstance(key, slice):
                    return list.__getitem__(self, key)
                return list.__getitem__(self, key)
        
        qs = MockQueryset(range(200))
        items, _, _ = offset_paginate(qs, offset=0, limit=150, max_limit=50)
        
        # Should be capped at max_limit
        assert len(items) == 50


class TestResponseFormat:
    """Tests to ensure consistent response format."""

    def test_list_always_has_items_key(self):
        """All list responses must have 'items' key."""
        resp = list_response(items=[])
        assert "items" in resp.data
        
        resp = paginated_response(items=[])
        assert "items" in resp.data

    def test_cursor_structure(self):
        """Cursor must have next/prev keys."""
        resp = paginated_response(
            items=[],
            next_cursor="next123",
            prev_cursor="prev456",
        )
        
        assert "cursor" in resp.data
        assert resp.data["cursor"]["next"] == "next123"
        assert resp.data["cursor"]["prev"] == "prev456"

    def test_has_more_is_boolean(self):
        """hasMore should be boolean, not truthy value."""
        resp = paginated_response(items=[], has_more=True)
        assert resp.data["hasMore"] is True
        
        resp = paginated_response(items=[], has_more=False)
        assert resp.data["hasMore"] is False
