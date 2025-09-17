import logging
from functools import wraps
import json
from ..utils.serializers import json_default


def log_execution(func):
    """
    A "smart" decorator that logs the execution of an async method.
    It automatically finds the logger instance from `self.log`.
    """

    @wraps(func)
    async def wrapper(*args, **kwargs):
        func_name = func.__name__
        logger = None

        # Smartly find the logger from the class instance ('self')
        if (
            args
            and hasattr(args[0], "log")
            and isinstance(getattr(args[0], "log"), logging.Logger)
        ):
            logger = getattr(args[0], "log")
        else:
            # Fallback to the function's module logger if self.log is not found
            logger = logging.getLogger(func.__module__)

        try:
            # Omit 'self' (the first arg in class methods) from logs
            log_args = json.dumps(args[1:], default=json_default, ensure_ascii=False)
            log_kwargs = json.dumps(kwargs, default=json_default, ensure_ascii=False)
        except Exception:
            log_args = "Unserializable"
            log_kwargs = "Unserializable"

        logger.info(
            {"event": f"{func_name}.start", "args": log_args, "kwargs": log_kwargs}
        )

        try:
            result = await func(*args, **kwargs)

            try:
                # Limit the result log size to avoid spamming with large objects
                result_str = json.dumps(
                    result, default=json_default, ensure_ascii=False
                )
                if len(result_str) > 2048:
                    log_result = result_str[:2048] + "... (truncated)"
                else:
                    log_result = result_str
            except Exception:
                log_result = "Unserializable"

            logger.info({"event": f"{func_name}.success", "result": log_result})
            return result
        except Exception as e:
            logger.error(
                {
                    "event": f"{func_name}.error",
                    "error_type": type(e).__name__,
                    "error_message": str(e),
                },
                exc_info=True,
            )
            raise

    return wrapper
