# Imported for the side effect: the driver registers itself on import.
from app.adapters.cloud_monitoring import adapter  # noqa: F401
from app.adapters.cloud_monitoring.locales.ar import MESSAGES as AR
from app.adapters.cloud_monitoring.locales.de import MESSAGES as DE
from app.adapters.cloud_monitoring.locales.es import MESSAGES as ES
from app.adapters.cloud_monitoring.locales.fr import MESSAGES as FR
from app.adapters.cloud_monitoring.locales.hi import MESSAGES as HI
from app.adapters.cloud_monitoring.locales.ru import MESSAGES as RU
from app.adapters.cloud_monitoring.locales.zh import MESSAGES as ZH
from app.core.translation import register

register("ru", RU)
register("fr", FR)
register("de", DE)
register("zh", ZH)
register("hi", HI)
register("es", ES)
register("ar", AR)
