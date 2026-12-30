"""Ordered lesson modules and their deterministic JSON export.

A lesson keeps its item order as recorded by the editor. Assessment ids point
to quiz questions; evidence links point to the sources behind every item.
"""

from __future__ import annotations

import json

from hydroindex_content.models import Lesson, record_to_dict


def export_lesson(lesson: Lesson) -> str:
    """Export one lesson as deterministic UTF-8 JSON.

    Args:
        lesson: Lesson with ordered item ids.

    Returns:
        JSON text with stable key order and preserved item order.
    """
    return json.dumps(record_to_dict(lesson), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


__all__ = ["Lesson", "export_lesson"]
