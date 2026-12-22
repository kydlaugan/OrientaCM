"""Point d'entrée WSGI pour Gunicorn / production."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "scoguide_project.settings")
application = get_wsgi_application()
