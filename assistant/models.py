"""Database models for Part B – Brew Buddy AI Customer Assistant."""

from django.db import models


class ChatMessage(models.Model):
    """Stores persistent chat history per browser session in SQLite."""

    ROLE_CHOICES = [
        ('user', 'User'),
        ('assistant', 'Assistant'),
    ]

    session_key = models.CharField(max_length=64, db_index=True)
    role = models.CharField(max_length=16, choices=ROLE_CHOICES)
    mode = models.CharField(max_length=16, default='improved')
    source = models.CharField(max_length=32, default='user')
    is_ai_generated = models.BooleanField(default=False)
    content = models.TextField()
    retrieved_kb_ids = models.JSONField(default=list, blank=True)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    token_source = models.CharField(max_length=16, default='estimated')
    latency_ms = models.FloatField(default=0.0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']

    def __str__(self) -> str:
        return f"[{self.role} | {self.mode}] {self.content[:50]}"
