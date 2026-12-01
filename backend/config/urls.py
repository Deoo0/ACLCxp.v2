"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import path, include, re_path
from apps.events.media import event_image

urlpatterns = [
    path("api/seasons/", include("apps.seasons.urls")),
    re_path(r"^media/houses/(?P<filename>[a-f0-9]{32}\.(?:jpg|png))$", event_image, {"folder": "houses"}),
    re_path(r"^media/events/(?P<filename>[a-f0-9]{32}\.(?:jpg|png))$", event_image),
    path("api/competitions/", include("apps.results.urls")),
    path("admin/", admin.site.urls),
    path("api/events/", include("apps.events.urls")),
    path("api/", include("apps.analytics.urls")),
    # App URLs
    path("api/users/", include("apps.users.urls")),
    path("api/houses/", include("apps.houses.urls")),
    path("api/auth/", include("apps.authentication.urls")),
    path("api/ai/", include("apps.ai.urls")),
]
