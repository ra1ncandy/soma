"""Names for services and their environment variables."""
from opskit.helpers import slugify, snake_case, unique


def service_slug(name):
    return slugify(name)


def env_var(name):
    return snake_case(slugify(name, sep="_")).upper()


def distinct_slugs(names):
    return unique([service_slug(n) for n in names])
