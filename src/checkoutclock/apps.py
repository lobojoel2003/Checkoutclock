from django.apps import AppConfig


class CheckoutclockConfig(AppConfig):
    name = "checkoutclock"
    verbose_name = "Checkoutclock"

    def ready(self) -> None:
        from checkoutclock import checks  # noqa: F401  (registers system checks)
