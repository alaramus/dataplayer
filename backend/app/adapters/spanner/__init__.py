from app.adapters.spanner import adapter  # noqa: F401
from app.adapters.spanner.locales.ar import MESSAGES as AR
from app.adapters.spanner.locales.de import MESSAGES as DE
from app.adapters.spanner.locales.es import MESSAGES as ES
from app.adapters.spanner.locales.fr import MESSAGES as FR
from app.adapters.spanner.locales.hi import MESSAGES as HI
from app.adapters.spanner.locales.ru import MESSAGES as RU
from app.adapters.spanner.locales.zh import MESSAGES as ZH
from app.core.translation import register

register("ru", RU)
register("fr", FR)
register("de", DE)
register("zh", ZH)
register("hi", HI)
register("es", ES)
register("ar", AR)
