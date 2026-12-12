from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """Project user model, defined up front so it can evolve without a painful swap."""

    class Meta(AbstractUser.Meta):
        swappable = "AUTH_USER_MODEL"
