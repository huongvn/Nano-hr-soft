from django.apps import apps
from django.conf import settings
from django.urls import include, path
from drf_yasg import openapi
from drf_yasg.views import get_schema_view
from rest_framework import permissions

from horilla_api.schema import OrderedTagSchemaGenerator

# What the Swagger/ReDoc pages present. No external terms or support links: the
# product's documentation links were removed with the Canopi rebrand (spec 001-ui-style).
API_INFO = openapi.Info(
    title="Canopi API",
    default_version="v1",
    description=(
        "API documentation for Canopi. Click the 'Authorize' button at the top to "
        "authenticate."
    ),
    license=openapi.License(name="BSD License"),
)

# Create schema view for Swagger and ReDoc
schema_view = get_schema_view(
    API_INFO,
    public=settings.DEBUG,
    permission_classes=(
        (permissions.AllowAny,) if settings.DEBUG else (permissions.IsAdminUser,)
    ),
    generator_class=OrderedTagSchemaGenerator,
)

urlpatterns = [
    # API Documentation URLs
    path(
        "swagger<format>/", schema_view.without_ui(cache_timeout=0), name="schema-json"
    ),
    path(
        "swagger/",
        schema_view.with_ui("swagger", cache_timeout=0),
        name="schema-swagger-ui",
    ),
    path("redoc/", schema_view.with_ui("redoc", cache_timeout=0), name="schema-redoc"),
    path("docs/", schema_view.with_ui("swagger", cache_timeout=0), name="schema-docs"),
    # API Endpoints (static configuration)
    path("auth/", include("horilla_api.api_urls.auth.urls")),
    path("base/", include("horilla_api.api_urls.base.urls")),
    path("employee/", include("horilla_api.api_urls.employee.urls")),
    path("notifications/", include("horilla_api.api_urls.notifications.urls")),
    # Screen-shaped aggregates for the mobile client; see api_views/mobile.
    path("mobile/", include("horilla_api.api_urls.mobile.urls")),
]

# Each module's endpoints import that module's models, so they are mounted
# only while the module is installed. Order matches the original listing.
for _app in (
    "asset",
    "payroll",
    "attendance",
    "leave",
    "helpdesk",
    "project",
    "onboarding",
    "offboarding",
    "recruitment",
    "pms",
):
    if apps.is_installed(_app):
        urlpatterns.append(
            path(f"{_app}/", include(f"horilla_api.api_urls.{_app}.urls"))
        )
