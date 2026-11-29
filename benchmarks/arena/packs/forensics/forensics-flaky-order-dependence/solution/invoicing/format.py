"""Money formatting."""


class Formatter:
    DEFAULTS = {"currency": "USD", "places": 2, "symbol": True}
    SYMBOLS = {"USD": "$", "EUR": "EUR "}

    def __init__(self, **opts):
        self.opts = dict(self.DEFAULTS)
        self.opts.update(opts)

    def money(self, cents):
        text = "%.*f" % (self.opts["places"], cents / 100)
        if self.opts["symbol"]:
            cur = self.opts["currency"]
            text = self.SYMBOLS.get(cur, cur + " ") + text
        return text
