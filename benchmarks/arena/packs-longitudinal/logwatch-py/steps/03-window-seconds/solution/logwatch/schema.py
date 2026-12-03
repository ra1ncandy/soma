"""Config fields of each rule type; loader.build_rules validates entries against this."""

SCHEMA = {
    "absence": {
        "required": ("window_seconds",),
        "optional": ("match", "severity"),
    },
    "threshold": {
        "required": ("window_seconds", "threshold"),
        "optional": ("match", "group_by", "severity"),
    },
}
