from app.core.translation import register
from app.updates.locales.ar import MESSAGES as AR
from app.updates.locales.de import MESSAGES as DE
from app.updates.locales.es import MESSAGES as ES
from app.updates.locales.fr import MESSAGES as FR
from app.updates.locales.hi import MESSAGES as HI
from app.updates.locales.ru import MESSAGES as RU
from app.updates.locales.zh import MESSAGES as ZH

register("ru", RU)
register("fr", FR)
register("de", DE)
register("zh", ZH)
register("hi", HI)
register("es", ES)
register("ar", AR)
