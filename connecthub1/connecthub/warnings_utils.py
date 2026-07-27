import functools
import warnings

# define a compatible warnings.deprecated handler for 3.11+
try:
    # Python 3.13+
    deprecated = warnings.deprecated
except AttributeError:
    # Python ≤ 3.12 fallback
    def deprecated(message: str):
        # decorator handling functions or classes
        def decorator(obj):
            if isinstance(obj, type):
                orig_init = obj.__init__

                # handle decorating classes
                @functools.wraps(orig_init)
                def new_init(self, *args, **kwargs):
                    warnings.warn(
                        message,
                        DeprecationWarning,
                        stacklevel=2,
                    )
                    return orig_init(self, *args, **kwargs)

                obj.__init__ = new_init
                return obj

            # handle decorating open functions
            @functools.wraps(obj)
            def wrapper(*args, **kwargs):
                warnings.warn(
                    message,
                    DeprecationWarning,
                    stacklevel=2,
                )
                return obj(*args, **kwargs)

            return wrapper

        return decorator
