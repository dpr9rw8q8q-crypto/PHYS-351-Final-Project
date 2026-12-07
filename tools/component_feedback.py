"""Close each step's hardware reliably; log failures without routine success noise."""


class ComponentFeedback:
    def __init__(self):
        self.components = []

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        cleanup_error = self.close()
        if cleanup_error is not None and error is None:
            raise cleanup_error

    def setup(self, name, component_type, **settings):
        try:
            component = component_type()
            # Remember partial setup too, so cleanup can still be attempted.
            self.components.append((name, component))
            component.setup_pins(**settings)
        except Exception as error:
            print(f"[{name}] SETUP FAILED: {error}", flush=True)
            raise RuntimeError(f"{name} setup failed: {error}") from error
        return component

    def run(self, name, operation, **settings):
        try:
            return operation(**settings)
        except Exception as error:
            print(f"[{name}] OPERATION FAILED: {error}", flush=True)
            raise RuntimeError(f"{name} operation failed: {error}") from error

    def close(self):
        first_error = None
        # Attempt every shutdown, even if one component's cleanup fails.
        for name, component in reversed(self.components):
            try:
                component.close()
            except Exception as error:
                print(f"[{name}] CLEANUP FAILED: {error}", flush=True)
                if first_error is None:
                    first_error = RuntimeError(f"{name} cleanup failed: {error}")
        self.components.clear()
        return first_error
