"""Bundled Markdown reference documents for the offline workbench."""

from __future__ import annotations

from datetime import UTC, datetime
from sqlite3 import IntegrityError
from uuid import NAMESPACE_URL, uuid5

from app.ingestion.chunker import chunk_document
from app.ingestion.parser import parse_document
from app.retrieval.base import EmbedderProtocol
from app.schemas import DocumentRecord
from app.storage.base import StorageProtocol

PRESET_DOCUMENTS = {
    "rk3568-linux-driver-troubleshooting.md": """# RK3568 嵌入式 Linux 驱动故障排查

## I2C 总线与 ERR_RK3568_I2C_NACK_0x12
ERR_RK3568_I2C_NACK_0x12 是本手册使用的板级诊断标识。先用逻辑分析仪确认
NACK 出现在地址阶段还是数据阶段。地址阶段失败时核对板级设备树中的 7 位地址、
从设备供电和复位时序。数据阶段失败时检查器件是否忙碌、寄存器地址宽度以及
combined transaction 所需的 repeated START。记录总线号、地址、失败帧和重试次数。

### 控制器地址与上拉电阻
出现 ERR_RK3568_I2C_NACK_0x12 时，核对现场设备树和手册，确认诊断记录中的
0xFDD60000 与目标控制器的寄存器映射一致。检查 pinctrl、时钟和复位是否已就绪，
再测量 SDA/SCL 的空闲电平与上升沿。按总线电压、速率和负载电容核查上拉电阻，
必要时降低时钟频率复测并比对波形。寄存器访问使用驱动映射及读写接口。

## DMA 与 CMA_ALLOC_FAIL_ENOMEM
CMA_ALLOC_FAIL_ENOMEM 表示本手册中的连续内存分配失败。记录申请字节数、对齐、
DMA mask 和失败时间，检查 /proc/meminfo 的 CmaTotal/CmaFree 与驱动日志。
空闲总量充分时继续检查可迁移页是否被长时间 DMA pin 住，以及设备可寻址区间。
先释放历史缓冲区并复测峰值并发，再评估是否调整 reserved-memory 中的 CMA 预留区。
验证时同时记录连续分配成功率、普通内存压力和吞吐。

## 字符设备 read 与用户态拷贝
copy_to_user 返回未能拷贝的字节数。读路径应按成功拷贝的实际字节数推进游标，
完全失败时返回 -EFAULT。先在锁内取得稳定的数据快照，再释放自旋锁并拷贝，
因为用户页缺页可能导致睡眠。用短缓冲区、无效指针和并发读者验证返回值与游标。

### 阻塞等待与 poll 唤醒
阻塞 read 在队列为空时通过 wait_event_interruptible 等待数据就绪，检查并传播
信号中断的返回值。O_NONBLOCK 读应立即返回 -EAGAIN。poll 回调先通过 poll_wait
登记同一等待队列，再根据就绪条件返回 EPOLLIN | EPOLLRDNORM。生产者先更新
队列状态，再调用 wake_up_interruptible，防止读者被唤醒却看不到新数据。
测试阻塞 read、非阻塞 read、epoll 以及设备移除时的退出行为。
""",
    "coding-agent-runtime-architecture.md": """# Coding Agent 运行时架构与工具调度规范

## 沙箱隔离与权限
每次任务使用独立工作目录和进程身份。宿主密钥目录、凭据存储与宿主服务套接字
保持隔离，写权限限定到任务工作区。工具执行前解析实际路径，检查符号链接后的
目标仍在授权范围内。网络由受控出口配置，审批记录绑定调用参数、工作区和有效期。
日志记录审批状态、操作类别与耗时，脱敏后再进入审计存储。

## 上下文窗口与压缩
达到上下文预算的 75% 时开始压缩已完成阶段。摘要保留用户目标、授权范围、冻结接口、
验收条件、待决问题、已执行验证与工件路径。原始工具输出保留在可索引日志中，摘要
使用文件路径和执行 ID 引用原始证据。压缩完成后先核对未闭合的 Tool Call 和审批状态，
恢复执行时从最近的已提交检查点继续。保留用户最近一次指令及后续更正。

## MCP 协议与工具能力
MCP 客户端通过 initialize 协商协议版本与能力，发送 initialized 通知后执行
tools/list。把服务端宣布的输入 schema 用于参数校验，通过 tools/call 传递
工具名与 arguments。连接切换后重新发现能力。工具输出作为待验证的数据处理，
调用方负责权限检查、结果大小限制及超时取消，防止工具返回的文本扩大当前授权。

### Tool Call 重试与指数退避
对幂等读操作与具有幂等键的写操作，重试仅覆盖瞬时网络错误、429 和可恢复的
5xx。默认基准间隔 250 ms，指数递增并加入 full jitter，上限 8 s，最多重试
3 次。上游提供 Retry-After 时按该值等待，同时受任务总超时约束。遇到参数校验失败、
权限拒绝或取消立即结束。写调用超时后先用幂等键查询状态，再决定是否重试。

## 多 Agent 分工与交付契约
协调者在派发时定义文件所有权、冻结接口、验收命令与交付格式。每个 worker 在
独立工作树提交，完成回执附上分支、提交 SHA、修改范围、测试结果和剩余问题。
跨包变更交由协调者解决。集成时先核对接口，再合并独占改动并运行全链路验证。
出现阻塞时提供最小诊断证据以及需要协调者决定的事项。
""",
    "microservice-gateway-sla-runbook.md": """# 微服务网关 SLA 与故障值班手册

## GW-5032 下游熔断
GW-5032 是本手册定义的网关下游熔断响应，HTTP 状态为 503。按路由和发布版本
检查断路器状态、下游超时率及网关 upstream_duration。过去 30 秒至少有
20 个样本且失败率达到 50% 时打开断路器，之后等待 30 秒进入半开状态。
半开最多并发 3 个探测，请求全部成功后关闭，有失败则重新打开并重置冷却计时。
先核对发布事件、下游健康检查、连接池和过载情况，再恢复流量。

## 令牌桶限流
默认读接口按租户分桶，令牌补充速率为 100 requests/s，桶容量为 200 tokens，
每个请求消耗 1 token。写接口独立分桶，速率 20 requests/s，容量 40 tokens。
桶为空返回 HTTP 429 和 Retry-After，等待提示按下一枚可用令牌的时间向上取整。
观察 rate_limit_rejected_total 与 GW-5032 计数以区分租户突发与下游故障。
变更限流配置后检查稳定流量和突发流量两种行为。

## P95 延迟 SLA 与发布门槛
网关端到端 P95 延迟目标为 250 ms，月度可用性目标为 99.9%。延迟从网关接收请求
起算至响应发完，按路由及版本统计。在同一 5 分钟窗口聚合延迟直方图后计算 P95，
并同时检查样本量、5xx 比例与 P99。变更期间，如灰度组 P95 连续两个窗口超过
250 ms，或灰度组 5xx 比例高于 1%，立即停止升量并执行回滚。

### 灰度回滚 SOP
1. 冻结发布流水线，记录告警窗口、受影响路由、灰度版本和当前流量比例。
2. 将灰度权重置零，把流量切回已验证的稳定版本，等待现有连接按超时策略退出。
3. 核对网关配置生效，观察 P95、5xx、GW-5032 和下游饱和度连续两个窗口恢复。
4. 保存发布版本、配置差异与指标截图。复盘先在隔离环境复测，再重新发起灰度。
""",
}


def seed_preset_documents(storage: StorageProtocol, embedder: EmbedderProtocol) -> int:
    """Index missing presets and return the number of documents created."""
    created = 0
    for name, content in PRESET_DOCUMENTS.items():
        doc_id = str(uuid5(NAMESPACE_URL, f"b2-hybrid-rag:preset:{name}"))
        existing = storage.get_document_by_name(name)
        if existing is not None and existing.is_preset:
            continue

        document = DocumentRecord(
            id=doc_id,
            name=name,
            file_type="md",
            size_bytes=len(content.encode("utf-8")),
            is_preset=True,
            embed_model=embedder.model_name,
            created_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        )
        chunks = chunk_document(
            parse_document(name, content),
            doc_id,
            name,
            document.chunk_size,
            document.chunk_overlap,
            document.embed_model,
        )
        document.chunk_count = len(chunks)
        embeddings = embedder.embed_texts([chunk.text for chunk in chunks])
        try:
            storage.save_document_with_chunks(document, chunks, embeddings)
        except IntegrityError:
            # A concurrent startup can win the insert under the same stable ID.
            existing = storage.get_document(doc_id)
            if existing is None or not existing.is_preset or existing.name != name:
                raise
        else:
            created += 1
    return created
