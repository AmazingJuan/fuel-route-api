"""Settings shared by every environment.

Configuration comes from environment variables (Twelve-Factor, Two Scoops ch. 5).
Environment-specific modules (local, test, production) import from here and
override only what differs.
"""

from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent
APPS_DIR = BASE_DIR / "fuel_route"
DATA_DIR = BASE_DIR / "data"

env = environ.Env()
if env.bool("DJANGO_READ_DOT_ENV_FILE", default=True):
    env.read_env(str(BASE_DIR / ".env"))

# ------------------------------------------------------------------------------
# General
# ------------------------------------------------------------------------------
DEBUG = env.bool("DJANGO_DEBUG", default=False)
TIME_ZONE = "UTC"
LANGUAGE_CODE = "en-us"
USE_I18N = False
USE_TZ = True

# ------------------------------------------------------------------------------
# Databases: PostgreSQL everywhere (Two Scoops 2.1: same engine in every env)
# ------------------------------------------------------------------------------
DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default="postgres://spotter:spotter@localhost:5432/spotter",
    )
}
DATABASES["default"]["ATOMIC_REQUESTS"] = False
DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ------------------------------------------------------------------------------
# Cache: Redis in docker-compose/production, local memory otherwise
# ------------------------------------------------------------------------------
CACHES = {"default": env.cache("CACHE_URL", default="locmemcache://")}

# ------------------------------------------------------------------------------
# URLs and apps
# ------------------------------------------------------------------------------
ROOT_URLCONF = "config.urls"
# Admin under a configurable path (Two Scoops 21.8).
ADMIN_URL = env("DJANGO_ADMIN_URL", default="admin/")
WSGI_APPLICATION = "config.wsgi.application"

DJANGO_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.admin",
]
THIRD_PARTY_APPS = [
    "rest_framework",
    "drf_spectacular",
]
LOCAL_APPS = [
    "fuel_route.core",
    "fuel_route.users",
    "fuel_route.geocoding",
    "fuel_route.stations",
    "fuel_route.routing",
]
INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# Custom user model from day one (Two Scoops ch. 22), even if the API is anonymous.
AUTH_USER_MODEL = "users.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ------------------------------------------------------------------------------
# Middleware
# ------------------------------------------------------------------------------
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# ------------------------------------------------------------------------------
# Static files and templates
# ------------------------------------------------------------------------------
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    }
]

# ------------------------------------------------------------------------------
# Security defaults (hardened further in production.py)
# ------------------------------------------------------------------------------
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True

# ------------------------------------------------------------------------------
# Django REST Framework
# ------------------------------------------------------------------------------
REST_FRAMEWORK = {
    # The API is a public, read-only computation: no authentication, so no
    # session/CSRF coupling on POST. Permissions are still declared explicitly.
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": env("API_ANON_THROTTLE_RATE", default="120/min")},
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "EXCEPTION_HANDLER": "fuel_route.core.api.exception_handler.problem_details_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Fuel Route API",
    "DESCRIPTION": (
        "Plans the cheapest fuel stops for a truck driving between two US "
        "locations (500 mi range, 10 mpg), using a single routing call."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

# ------------------------------------------------------------------------------
# Domain settings
# ------------------------------------------------------------------------------
FUEL_ROUTE = {
    "VEHICLE_RANGE_MILES": env.float("VEHICLE_RANGE_MILES", default=500.0),
    "VEHICLE_MPG": env.float("VEHICLE_MPG", default=10.0),
    "DEFAULT_CORRIDOR_MILES": env.float("DEFAULT_CORRIDOR_MILES", default=10.0),
    # An empty truck may drive this far to its first station (fuel billed there).
    "START_GRACE_MILES": env.float("START_GRACE_MILES", default=30.0),
    # Purchases smaller than this are folded into the previous stop (0 = exact optimum).
    "MIN_STOP_GALLONS": env.float("MIN_STOP_GALLONS", default=5.0),
    "ROUTE_SAMPLE_MILES": env.float("ROUTE_SAMPLE_MILES", default=0.5),
    "PLAN_CACHE_TIMEOUT": env.int("PLAN_CACHE_TIMEOUT", default=60 * 60 * 24),
    "COORDINATE_CACHE_PRECISION": 4,
    "FUEL_PRICES_CSV": DATA_DIR / "raw" / "fuel-prices-for-be-assessment.csv",
    "CITY_GEOCODES_CSV": DATA_DIR / "geocoded" / "city_geocodes.csv",
    "GAZETTEER_FILE": DATA_DIR / "gazetteer" / "2025_Gaz_place_national.txt",
}

ROUTING_PROVIDER = {
    "BACKEND": "fuel_route.routing.providers.osrm.OSRMProvider",
    "BASE_URL": env("OSRM_BASE_URL", default="https://router.project-osrm.org"),
    "CONNECT_TIMEOUT": env.float("ROUTING_CONNECT_TIMEOUT", default=3.0),
    "READ_TIMEOUT": env.float("ROUTING_READ_TIMEOUT", default=15.0),
    "MAX_RETRIES": env.int("ROUTING_MAX_RETRIES", default=2),
    "USER_AGENT": "spotter-fuel-route-assessment/1.0",
}

# ------------------------------------------------------------------------------
# Logging: one logger per module (Two Scoops ch. 29), structured key=value text
# ------------------------------------------------------------------------------
LOG_LEVEL = env("DJANGO_LOG_LEVEL", default="INFO")
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "%(asctime)s level=%(levelname)s logger=%(name)s %(message)s",
        },
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "verbose"},
    },
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {
        "fuel_route": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
        "django.request": {"handlers": ["console"], "level": "WARNING", "propagate": False},
    },
}
