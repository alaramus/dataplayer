# DataPlayer एक नज़र में

DataPlayer उन स्रोतों को जोड़ता है जिनके साथ आप काम करते हैं — डेटाबेस, फ़ाइल स्टोरेज, कतारें, SSH के ज़रिए चलने वाले सर्वर और अन्य — और आपको उन्हें एक ही जगह पढ़ने और बदलने देता है। यह पेज बताता है कि चीज़ें कहाँ हैं; हर हिस्से का अपना पेज है।

## चार स्थान

बाएँ रेल के ऊपर का स्विच तय करता है कि स्क्रीन पर क्या दिखे:

- **डेटा**: आपके कनेक्शन, उनके कैटलॉग, और उनसे खुली टेबल, फ़ाइलें और क्वेरी। देखें [कार्यक्षेत्र](workspace.md) और [कनेक्शन](connections.md)।
- **पाइपलाइन**: कैनवास पर रखे कनेक्शन, और वे लिंक जो एक से दूसरे में पंक्तियाँ और फ़ाइलें कॉपी करते हैं — हाथ से या शेड्यूल पर। देखें [पाइपलाइन](pipelines.md)।
- **डैशबोर्ड**: एजेंट और आपके कनेक्शन द्वारा भेजी गई मेट्रिक्स, समय के साथ चित्रित। देखें [डैशबोर्ड](dashboards.md)।
- **AI**: एजेंट के साथ बातचीत, जो उन्हीं कनेक्शन से आपका डेटा पढ़ता और बदलता है। देखें [AI एजेंट](assistant.md)।

स्थान बदलने पर जो खुला था वह बना रहता है: **डेटा** पर लौटने पर वही टैब मिलते हैं।

## किनारों पर

- **हेडर** में खोज का फ़ील्ड है, जो कनेक्शन, टेबल, फ़ाइलें, सहेजी गई क्वेरी, पाइपलाइन, डैशबोर्ड, चैट और इस गाइड के पेज ढूँढता है। Ctrl+K (Mac पर ⌘K) कर्सर को उसमें रखता है। देखें [खोज](search.md)।
- **उपयोगकर्ता मेनू**, ऊपर दाईं ओर, **प्राथमिकताएँ**, एडमिनिस्ट्रेटर के लिए **एडमिन**, और **साइन आउट करें** खोलता है। देखें [प्राथमिकताएँ और आपका खाता](preferences.md)।
- **रेल**, दोनों ओर, टूल आइकन के रूप में रखती हैं: ऊपर बाएँ स्थान-स्विच और **त्वरित चैट**; नीचे बाएँ **सेवाएँ**, **टर्मिनल**, **क्वेरी** और **खोज अनुक्रमणिका**; ऊपर दाएँ टैब समूह सहेजना और खोलना। कोई टूल अपनी रेल की दूसरी जगह या दूसरी रेल पर खींचा जा सकता है।
- **नीचे का पैनल** **सेवाएँ**, **टर्मिनल**, **क्वेरी**, **खोज अनुक्रमणिका** के लिए खुलता है, और एडमिनिस्ट्रेटर के लिए **लॉग** के लिए। देखें [सेवाएँ और टर्मिनल](services.md)।
- **नीचे दाईं ओर की गतिविधि घंटी** **गतिविधि** खोलती है: क्या आपके जवाब का इंतज़ार कर रहा है, क्या चल रहा है, और हाल में क्या हुआ।

## कहाँ पढ़ें

- किसी स्रोत का प्रकार — उसका अपना पेज: [PostgreSQL](source-postgres.md), [MySQL और MariaDB](source-mysql.md), [SQLite](source-sqlite.md), [DuckDB](source-duckdb.md), [ClickHouse](source-clickhouse.md), [BigQuery](source-bigquery.md), [Spanner](source-spanner.md), [Cloud Logging](source-cloud-logging.md), [Cloud Monitoring](source-cloud-monitoring.md), [CloudWatch Logs](source-cloudwatch-logs.md), [CloudWatch Metrics](source-cloudwatch-metrics.md), [Amazon DynamoDB](source-dynamodb.md), [Cassandra और ScyllaDB](source-cassandra.md), [MongoDB](source-mongodb.md), [Redis](source-redis.md), [ZooKeeper](source-zookeeper.md), [Kafka](source-kafka.md), [RabbitMQ](source-rabbitmq.md), [Binance](source-binance.md), [Bybit](source-bybit.md), [OKX](source-okx.md), [Coinbase Exchange](source-coinbase.md), [फ़ाइलें](source-file.md), [SSH](source-ssh.md), [FTP](source-ftp.md), [Docker](source-docker.md), [Kubernetes](source-kubernetes.md), [S3](source-s3.md) और [Google Cloud Storage](source-gcs.md)। पंक्तियाँ पढ़ना और बदलना, ढाँचा बदलना, SQL कंसोल और रिपोर्ट उसी स्रोत के लिए वहीं बताए गए हैं;
- कनेक्शन जोड़ना, साझा करना और सेट करना — [कनेक्शन](connections.md);
- कॉलम, टैब, विंडो और टैब समूह — [कार्यक्षेत्र](workspace.md);
- शेड्यूल पर डेटा ले जाना — [पाइपलाइन](pipelines.md);
- समय के साथ मेट्रिक्स और चार्ट — [डैशबोर्ड](dashboards.md);
- एजेंट, क्विक चैट और बाहरी AI एजेंट को जोड़ना — [AI एजेंट](assistant.md);
- यहाँ शुरू किए गए सर्वर, टर्मिनल और बैकअप — [सेवाएँ और टर्मिनल](services.md)।
