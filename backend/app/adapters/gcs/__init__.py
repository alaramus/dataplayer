# Imported for the side effect: the driver registers itself on import.
from app.adapters.gcs import adapter  # noqa: F401
from app.adapters.gcs.locales.ar import MESSAGES as AR
from app.adapters.gcs.locales.de import MESSAGES as DE
from app.adapters.gcs.locales.es import MESSAGES as ES
from app.adapters.gcs.locales.fr import MESSAGES as FR
from app.adapters.gcs.locales.hi import MESSAGES as HI
from app.adapters.gcs.locales.ru import MESSAGES as RU
from app.adapters.gcs.locales.zh import MESSAGES as ZH
from app.core.translation import register

register("ru", RU)
register("fr", FR)
register("de", DE)
register("zh", ZH)
register("hi", HI)
register("es", ES)
register("ar", AR)
