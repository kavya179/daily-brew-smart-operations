"""Django admin registration for Brew Buddy chat history."""

from django.contrib import admin

from .models import ChatMessage


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'role',
        'mode',
        'source',
        'is_ai_generated',
        'input_tokens',
        'output_tokens',
        'token_source',
        'latency_ms',
        'created_at',
    )
    list_filter = ('role', 'mode', 'source', 'is_ai_generated', 'token_source')
    search_fields = ('session_key', 'content')
    readonly_fields = ('created_at',)
