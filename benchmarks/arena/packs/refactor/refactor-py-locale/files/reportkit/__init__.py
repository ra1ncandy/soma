"""reportkit: render data as templated text and tables."""
from reportkit.registry import format_value, register
from reportkit.template import render_template
from reportkit.table import ColumnSpec, render_table

__all__ = ["format_value", "register", "render_template", "ColumnSpec", "render_table"]
