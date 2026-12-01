"""Run each component call in a try block and keep its name in errors."""


class ComponentFeedback:
    def __init__(self):
        self.components = []

    def setup(self, name, component_type, **settings):
        print(f"[{name}] Setup: {settings}", flush=True)
        try:
            component = component_type()
            # Remember partial setup too, so cleanup can still be attempted.
            self.components.append((name, component))
            component.setup_pins(**settings)
        except Exception as error:
            print(f"[{name}] SETUP FAILED: {error}", flush=True)
            raise RuntimeError(f"{name} setup failed: {error}") from error
        print(f"[{name}] Setup OK", flush=True)
        return component

    def run(self, name, operation, **settings):
        print(f"[{name}] Starting: {settings}", flush=True)
        try:
            result = operation(**settings)
        except Exception as error:
            print(f"[{name}] OPERATION FAILED: {error}", flush=True)
            raise RuntimeError(f"{name} operation failed: {error}") from error
        print(f"[{name}] Finished", flush=True)
        return result

    def close(self):
        first_error = None
        # Attempt every shutdown, even if one component's cleanup fails.
        for name, component in reversed(self.components):
            try:
                component.close()
                print(f"[{name}] Closed", flush=True)
            except Exception as error:
                print(f"[{name}] CLEANUP FAILED: {error}", flush=True)
                if first_error is None:
                    first_error = RuntimeError(f"{name} cleanup failed: {error}")
        self.components.clear()
        return first_error
