#
#  Collect comprehensive list of all urls in the Django project and print
#  them in yaml format suitable for kgateway httproute.
#
#  Exclude urls intended for internal observability.
#

import re
from django.urls import URLPattern, URLResolver, get_resolver
from django.urls.resolvers import RoutePattern, RegexPattern

url_patterns = {}


def leading_caret(pattern):
    return re.sub(r'^\^', '/', pattern) if pattern else pattern

def add_url_pattern(prefix, entry):
    global url_patterns

    if isinstance(entry.pattern, RoutePattern):
        pattern_route = leading_caret(entry.pattern._route) if prefix else entry.pattern._route
        pattern = leading_caret(f"{prefix}{pattern_route}")
        url_type = "Exact"
    elif isinstance(entry.pattern, RegexPattern):
        pattern_regex = leading_caret(entry.pattern._regex) if prefix else entry.pattern._regex
        pattern = f"{re.sub(r"\(\?P<[^>]+>([^\)]+)\)", r"\1", f"{prefix}{pattern_regex}")}"

        # coalesce leading carets to catch lone '^' in prefix
        re.sub(r'^\^+', '^', pattern)

        # adjust django leading char regex to include path slash
        if pattern.startswith("^"):
            if not pattern.startswith("^/"):
                pattern = f"{pattern[:1]}/{pattern[1:]}"
        else:
            pattern = f"^{pattern}"

        if pattern == "^/$":
            pattern = "/"
            url_type = "Exact"
        else:
            url_type = "RegularExpression"
    else:
        pattern = f"{prefix}{entry.pattern}"
        url_type = None

    url_patterns[pattern] = url_type


def collect_urls(patterns=None, prefix=""):
    if patterns is None:
        patterns = get_resolver().url_patterns
    for entry in patterns:
        if isinstance(entry, URLPattern):
            add_url_pattern(prefix, entry)
        elif isinstance(entry, URLResolver):
            collect_urls(entry.url_patterns, prefix=f"{prefix}{entry.pattern}")


collect_urls()

for url, pattern_type in url_patterns.items():
    if pattern_type is None:
        print(f"# unknown url type with value: {url}")
    elif re.match(r'/(?:metrics|health|ready)', url):
        print(f"# suppressing internal observability url: {url}")
    else:
        # suppress urls intended for internal observability
        print(f"- type: {pattern_type}\n  value: {url}")
