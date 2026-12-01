"""Core's own words: the emails and why a form's field was refused. Registered
on import, by whichever of `email` and `schemas` is imported first."""

from app.core.locales.ar import MESSAGES as AR
from app.core.locales.de import MESSAGES as DE
from app.core.locales.es import MESSAGES as ES
from app.core.locales.fr import MESSAGES as FR
from app.core.locales.hi import MESSAGES as HI
from app.core.locales.ru import MESSAGES as RU
from app.core.locales.zh import MESSAGES as ZH
from app.core.translation import register

register("ru", RU)
register("de", DE)
register("es", ES)
register("fr", FR)
register("zh", ZH)
register("hi", HI)
register("ar", AR)
