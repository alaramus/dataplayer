# Cloud Monitoring

Google 对 Google Cloud 项目的自有测量，绘制在您的[仪表板](dashboards.md)上，与 DataPlayer 的代理和连接报告的指标并列：GKE 节点和命名空间的 CPU 和内存、Cloud SQL 实例、BigQuery 和 Cloud Storage 存储桶。读取 Google 内置指标免费。连接的一般用法见[连接](connections.md)页面。

## 你可以看到的内容

- 每个 GKE 节点的 CPU 和内存，占其可分配给 Pod 部分的比例
- 每个 GKE 命名空间使用的 CPU 核数和内存
- 每个 Cloud SQL 实例的 CPU、内存、磁盘和连接数
- 进行中的 BigQuery 查询、已分配的槽位、每个数据集的字节数
- 每个存储桶的字节数、对象数、请求数和发送字节数
- 此刻的读数，以表格显示

## 连接

窗口的**连接**页面会询问：

- **Google Cloud 账号**：您的某个[云账号](cloud-accounts.md)。它需要项目上的 Monitoring Viewer；
- **项目**：读取谁的指标；留空为该账号密钥文件中的项目。

## 在仪表板上

在仪表板空间**来源**窗口的**连接**视图中为该连接开启报告，并选择频率。每次轮询读取 Google 拥有的每项测量的最新值。在**添加小部件**中选择该连接时，会提供四个现成布局：**GKE 节点和命名空间**、**Cloud SQL 实例**、**来自 Cloud Monitoring 的 BigQuery** 和 **Cloud Storage 存储桶**。

- 百分比是相对于节点可分配给 Pod 的部分，或实例的 CPU、内存和磁盘。
- Google 每天测量一次存储桶的字节数和对象数；新存储桶要一天后才显示。
- 项目未使用的产品读取不到任何内容，其布局保持为空。

## 目录

**当前读数**是一张表格，列出一次轮询此刻读取的内容：测量项、所属对象、值和单位。
