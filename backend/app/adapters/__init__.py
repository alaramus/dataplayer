# Imported for the side effect: drivers register themselves on import.
from app.adapters import (  # noqa: F401
    bigquery,
    binance,
    bybit,
    cassandra,
    clickhouse,
    cloud_logging,
    cloud_monitoring,
    cloudwatch_logs,
    cloudwatch_metrics,
    coinbase,
    docker,
    duckdb,
    dynamodb,
    file,
    ftp,
    gcs,
    kafka,
    kubernetes,
    mail,
    mongodb,
    mysql,
    okx,
    postgres,
    rabbitmq,
    redis,
    s3,
    spanner,
    sqlite,
    ssh,
    zookeeper,
)

# Providers of cloud accounts' secrets register the same way (D449).
from app.adapters.cloud import aws, azure, gcp, vault  # noqa: F401
from app.adapters.locales.ar import MESSAGES as AR
from app.adapters.locales.de import MESSAGES as DE
from app.adapters.locales.es import MESSAGES as ES
from app.adapters.locales.fr import MESSAGES as FR
from app.adapters.locales.hi import MESSAGES as HI
from app.adapters.locales.ru import MESSAGES as RU
from app.adapters.locales.zh import MESSAGES as ZH
from app.core.translation import register

register("ru", RU)
register("fr", FR)
register("de", DE)
register("zh", ZH)
register("hi", HI)
register("es", ES)
register("ar", AR)
