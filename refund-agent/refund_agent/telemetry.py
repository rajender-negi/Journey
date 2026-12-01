"""OpenTelemetry with the GenAI semantic conventions (gen_ai.* attributes).

Set OTEL_EXPORTER_OTLP_ENDPOINT (for example a Dynatrace or Langfuse OTLP endpoint, with OTEL_EXPORTER_OTLP_HEADERS
for the token) to export traces. Without it, spans are created but not exported.
"""
import os
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider

_provider = TracerProvider(resource=Resource.create({"service.name": os.getenv("OTEL_SERVICE_NAME", "refund-agent")}))
if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    _provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
trace.set_tracer_provider(_provider)
tracer = trace.get_tracer("refund_agent")


@contextmanager
def agent_span(thread_id: str):
    with tracer.start_as_current_span("invoke_agent refund-agent") as s:
        s.set_attribute("gen_ai.operation.name", "invoke_agent")
        s.set_attribute("gen_ai.agent.name", "refund-agent")
        s.set_attribute("gen_ai.conversation.id", thread_id)
        yield s


@contextmanager
def model_span(model: str):
    with tracer.start_as_current_span(f"chat {model}") as s:
        s.set_attribute("gen_ai.operation.name", "chat")
        s.set_attribute("gen_ai.provider.name", "anthropic")
        s.set_attribute("gen_ai.request.model", model)
        yield s


@contextmanager
def tool_span(name: str, args: dict):
    with tracer.start_as_current_span(f"execute_tool {name}") as s:
        s.set_attribute("gen_ai.operation.name", "execute_tool")
        s.set_attribute("gen_ai.tool.name", name)
        yield s
