from django.urls import path
from .views import (
    ConversationCreateView,
    ConversationListView,
    ConversationAttachmentPresignView,
    ConversationAttachmentDownloadPresignView,
    ConversationMessageCollectionView,
    ConversationMessageDeliveredView,
    ConversationMessageReadView,
    ConversationMessageSoftDeleteView,
    ConversationSoftDeleteView,
    GroupConversationCreateView,
    GroupConversationMessageCollectionView,
    GroupConversationMessageDeliveredView,
    GroupConversationMessageReadView,
    GroupConversationMessageSoftDeleteView,
    GroupConversationLeaveView,
    GroupConversationSoftDeleteView,
    InternalConversationMembershipView,
)

urlpatterns = [
    # /v1/conversations  (GET = list, POST = create)
    path("conversations", ConversationListView.as_view()),
    path("conversations/create", ConversationCreateView.as_view()),
    # /v1/conversations/:id/attachments/presign
    path("conversations/<uuid:conversation_id>/attachments/presign", ConversationAttachmentPresignView.as_view()),
    # /v1/conversations/:id/attachments/presign-download?key=...
    path("conversations/<uuid:conversation_id>/attachments/presign-download", ConversationAttachmentDownloadPresignView.as_view()),
    # /v1/conversations/:id/messages
    path("conversations/<uuid:conversation_id>/messages", ConversationMessageCollectionView.as_view()),
    # /v1/conversations/:id/messages/:message_id/delivered
    path(
        "conversations/<uuid:conversation_id>/messages/<int:message_id>/delivered",
        ConversationMessageDeliveredView.as_view(),
    ),
    # /v1/conversations/:id/messages/:message_id/read
    path(
        "conversations/<uuid:conversation_id>/messages/<int:message_id>/read",
        ConversationMessageReadView.as_view(),
    ),
    # /v1/conversations/:id/messages/:message_id (soft delete)
    path(
        "conversations/<uuid:conversation_id>/messages/<int:message_id>",
        ConversationMessageSoftDeleteView.as_view(),
    ),
    # /v1/conversations/:id (soft delete)
    path("conversations/<uuid:conversation_id>", ConversationSoftDeleteView.as_view()),
    # /v1/group-conversations
    path("group-conversations", GroupConversationCreateView.as_view()),
    # /v1/group-conversations/:id/messages
    path(
        "group-conversations/<uuid:conversation_id>/messages",
        GroupConversationMessageCollectionView.as_view(),
    ),
    # /v1/group-conversations/:id/messages/:message_id/delivered
    path(
        "group-conversations/<uuid:conversation_id>/messages/<uuid:message_id>/delivered",
        GroupConversationMessageDeliveredView.as_view(),
    ),
    # /v1/group-conversations/:id/messages/:message_id/read
    path(
        "group-conversations/<uuid:conversation_id>/messages/<uuid:message_id>/read",
        GroupConversationMessageReadView.as_view(),
    ),
    # /v1/group-conversations/:id/messages/:message_id (soft delete)
    path(
        "group-conversations/<uuid:conversation_id>/messages/<uuid:message_id>",
        GroupConversationMessageSoftDeleteView.as_view(),
    ),
    # /v1/group-conversations/:id (soft delete)
    path("group-conversations/<uuid:conversation_id>", GroupConversationSoftDeleteView.as_view()),
    # /v1/group-conversations/:id/leave
    path("group-conversations/<uuid:conversation_id>/leave", GroupConversationLeaveView.as_view()),
    # ── Internal (NestJS → Django membership check) ──
    path(
        "internal/conversations/<uuid:conversation_id>/members/<int:user_id>/",
        InternalConversationMembershipView.as_view(),
    ),
    path(
        "internal/conversations/<uuid:conversation_id>/members/<uuid:user_id>/",
        InternalConversationMembershipView.as_view(),
    ),
]
