import inspect
import os

import redis
from redis.asyncio.retry import Retry as AsyncRetry
from redis.backoff import NoBackoff
from redis.retry import Retry as SyncRetry

print("redis version:", redis.__version__)
print("redis package dir:", os.path.dirname(redis.__file__))

# Show how sync Redis connection uses retry
conn_cls = redis.Connection
print("\n--- redis.Connection.send_command / can_read ---")
for meth in ("send_command", "can_read", "read_response"):
    fn = getattr(conn_cls, meth, None)
    if fn:
        src = inspect.getsource(fn)
        for line in src.splitlines():
            if "retry" in line.lower() or "call_with_retry" in line:
                print(f"{meth}: {line.strip()}")

# Show retry_call source
print("\n--- redis.Connection.retry_call source (retry usage) ---")
try:
    src = inspect.getsource(redis.Connection.retry_call)
    print(src[:1500])
except Exception as e:
    print("retry_call source err:", e)

# Show sync Retry.call_with_retry signature
print("\n--- Sync Retry.call_with_retry ---")
print(inspect.signature(SyncRetry.call_with_retry))
print("iscoroutine:", inspect.iscoroutinefunction(SyncRetry.call_with_retry))

print("\n--- Async Retry.call_with_retry ---")
print(inspect.signature(AsyncRetry.call_with_retry))
print("iscoroutine:", inspect.iscoroutinefunction(AsyncRetry.call_with_retry))

# Reproduce: create sync Redis with Async Retry, attempt ping against dead port
print("\n--- Runtime reproduction: sync Redis + async Retry, ping dead port ---")
import socket
sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.bind(("127.0.0.1", 0))
dead_port = sock.getsockname()[1]
sock.close()
print("using dead port:", dead_port)

_NO_RETRY = AsyncRetry(NoBackoff(), 0)
client = redis.Redis(host="127.0.0.1", port=dead_port, socket_timeout=1.0, socket_connect_timeout=1.0, retry=_NO_RETRY, retry_on_timeout=False)
try:
    res = client.ping()
    print("ping() returned:", repr(res), "type:", type(res).__name__)
except Exception as e:
    print("ping() raised:", type(e).__name__, str(e)[:200])
