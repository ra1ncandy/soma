"""Config fields of each rule type; loader.build_rules validates entries against this."""

SCHEMA = {
    "threshold": {
        "required": ("window", "threshold"),
        "optional": ("match", "group_by", "severity"),
    },
}
