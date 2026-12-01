"""Shared progress calculation; main.py decides when a preparation stage starts."""
import website


def update_stage(stage, message, elapsed, total, duration):
    website.update_progress(stage, message, elapsed / total * 100,
                            duration=duration, end_percent=(elapsed + duration) / total * 100,
                            section="progress")
