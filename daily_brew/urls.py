"""
Root URL configuration for Daily Brew – Smart Operations Platform.
Routes traffic to Django admin, Brew Buddy AI assistant, and Operations dashboard.
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('assistant/', include('assistant.urls')),
    path('', include('operations.urls')),
]
