import asyncio
import logging
from functools import wraps
import httpx


def retry_on_exception(
    max_retries: int = 3, delay: int = 2, exception_to_catch=httpx.TimeoutException
):
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            for attempt in range(max_retries):
                try:
                    return await func(*args, **kwargs)
                except exception_to_catch as e:
                    logging.getLogger("app.decorators").warning(
                        f"Attempt {attempt + 1}/{max_retries} failed: {e}"
                    )
                    if attempt < max_retries - 1:
                        await asyncio.sleep(delay)
                    else:
                        logging.getLogger("app.decorators").error(
                            f"Function failed after {max_retries} retries."
                        )
                        raise e

        return wrapper

    return decorator
