from contextvars import ContextVar
from time import perf_counter
from sqlalchemy import event
from .db import engine

query_times = ContextVar("pulsewatch_query_times", default=None)

@event.listens_for(engine.sync_engine, "before_cursor_execute")
def before_query(conn, cursor, statement, parameters, context, executemany):
    if query_times.get() is not None:
        context.pulsewatch_started = perf_counter()

@event.listens_for(engine.sync_engine, "after_cursor_execute")
def after_query(conn, cursor, statement, parameters, context, executemany):
    times = query_times.get()
    if times is not None and hasattr(context, "pulsewatch_started"):
        times.append((perf_counter() - context.pulsewatch_started) * 1000)
