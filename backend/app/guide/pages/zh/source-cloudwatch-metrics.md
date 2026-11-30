# CloudWatch Metrics

Amazon 对一个 AWS 区域的自身度量，绘制在你的[仪表板](dashboards.md)上，与 DataPlayer
的代理和连接报告的内容并列：EC2 实例、RDS 和 Aurora 数据库、Lambda 函数、EKS 集群、
S3 存储桶和 DynamoDB 表。连接的一般用法见[连接](connections.md)页面。

## 你可以看到的内容

- 每个 EC2 实例的 CPU 和网络
- 每个 RDS 或 Aurora 实例的 CPU、连接数、可用内存和可用存储
- 每个 Lambda 函数的调用次数、错误和持续时间
- 每个 EKS 集群节点的 CPU 和内存及其运行中的 Pod，需开启 Container Insights
- 每个 S3 存储桶的字节数和对象数
- 每个 DynamoDB 表消耗的读写容量
- 当前的读数，以表格形式

## 连接

窗口的**连接**页面需要填写：

- **AWS 账号**：你的一个[云账号](cloud-accounts.md)。它需要 CloudWatchReadOnlyAccess；
- **区域**：读取哪个区域的度量；留空即账号的区域。

## 在仪表板上

在仪表板空间**来源**窗口的**连接**视图中为该连接开启报告，并选择频率。在**添加小部件**
中选择该连接，会提供六种现成布局：**EC2 实例**、**RDS 数据库**、**Lambda 函数**、
**EKS 集群**、**S3 存储桶**和 **DynamoDB 表**。

- 查找度量是免费的；读取由 AWS 按度量计费，因此频繁轮询大区域会产生少量费用。
- S3 每天测量一次存储桶的字节数和对象数。
