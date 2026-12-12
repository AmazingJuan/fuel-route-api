"""WSGI entry point, used by Gunicorn in production."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

application = get_wsgi_application()

# Each worker loads the gazetteer and the station index before serving traffic.
from fuel_route.routing.warmup import warm_up  # noqa: E402

warm_up()
