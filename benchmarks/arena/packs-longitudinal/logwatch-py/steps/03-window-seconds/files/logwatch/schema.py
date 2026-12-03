"""Config fields of each rule type; loader.build_rules validates entries against this."""

SCHEMA = {
    "absence": {
        "required": ("window",),
        "optional": ("match", "severity"),
    },
    "threshold": {
        "required": ("window", "threshold"),
        "optional": ("match", "group_by", "severity"),
    },
}
