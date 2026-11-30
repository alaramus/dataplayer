# CloudWatch Logs

以行的形式读取一个 AWS 区域的日志组，以及 CloudTrail 的事件历史：谁做了什么。
Lambda、EKS、RDS 以及其他写入 CloudWatch 的服务的日志无需任何设置即可查看。
不会写入任何内容。连接的一般用法见[连接](connections.md)页面。

## 你可以看到的内容

- 区域中的每个日志组，其事件按从旧到新排列
- 按时间、日志流和消息中的词筛选的事件
- 最近 90 天的 CloudTrail 管理事件，最新的在前
- 谁做了什么：用户、服务、事件、资源、来源地址和错误

## 连接

窗口的**连接**页面需要填写：

- **AWS 账号**：你的一个[云账号](cloud-accounts.md)。它需要
  CloudWatchLogsReadOnlyAccess，读取 CloudTrail 还需要 AWSCloudTrail_ReadOnlyAccess；
- **区域**：读取哪个区域的日志；留空即账号的区域。

## 读取事件

- 日志组的事件按 CloudWatch 给出的顺序从旧到新排列。没有时间筛选时读取最近一小时；
  筛选 **timestamp** 可读取其他时间。
- **log_stream** 按一个或多个流筛选；**message** 按其中包含的词筛选，每个词或短语不带引号。
- **CloudTrail 事件**按时间筛选，每次再加一列：事件、服务、用户、资源、是否只读、访问密钥。
- 分页最深到 10,000 个事件。不使用按 GB 计费的 Logs Insights。
