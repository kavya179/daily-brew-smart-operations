"""URL routes for Part B – Brew Buddy AI Customer Assistant."""

from django.urls import path

from . import views

app_name = 'assistant'

urlpatterns = [
    path('', views.chat_view, name='chat'),
    path('kb/', views.kb_view, name='kb'),
    path('evaluation/', views.eval_results_view, name='eval_results'),
    path('api/chat/', views.chat_api_view, name='chat_api'),
    path('api/clear/', views.clear_chat_api_view, name='clear_api'),
]
