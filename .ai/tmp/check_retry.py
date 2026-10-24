import inspect
import redis
import redis.asyncio.retry
import redis.retry as sync_retry

print("redis version:", redis.__version__)
async_r = redis.asyncio.retry.Retry
print("async Retry.call_with_retry iscoroutinefunction:", inspect.iscoroutinefunction(async_r.call_with_retry))
sync_r = sync_retry.Retry
print("sync Retry.call_with_retry iscoroutinefunction:", inspect.iscoroutinefunction(sync_r.call_with_retry))
print("same class:", async_r is sync_r)
