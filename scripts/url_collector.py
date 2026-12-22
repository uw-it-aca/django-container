#
#  Collect comprehensive list of all urls in the Django project and print
#  them in yaml format suitable for kgateway httproute, translating django
#  pattern semantics to kgateway regex.
#
#  Exclude urls intended for internal observability.
#

import re
from django.conf import settings
from django.urls import URLPattern, URLResolver, get_resolver
from django.urls.resolvers import RoutePattern, RegexPattern

# list preserves url ordering
url_patterns = []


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
        pattern = f"{re.sub(r"\(\?P<[^>]+>([^\)]+)\)", r"(\1)", f"{prefix}{pattern_regex}")}"

        # coalesce leading carets to catch lone '^' in prefix
        re.sub(r'^\^+', '^', pattern)

        # adjust django leading char regex to include path slash
        if pattern.startswith("^"):
            if not pattern.startswith("^/"):
                pattern = f"{pattern[:1]}/{pattern[1:]}"
        else:
            pattern = f"^{pattern}"

        # kgateway RegularExpression implicitly begins and ends pattern
        pattern = pattern.removeprefix('^').removesuffix('$')
        if pattern == "/":
            url_type = "Exact"
        elif re.match(r'^/[a-zA-Z0-9\/]*$', pattern):
            # simplify path to a prefix if it doesn't look like a regex
            url_type = "PathPrefix"
        else:
            url_type = "RegularExpression"
    else:
        pattern = f"{prefix}{entry.pattern}"
        url_type = None

    url_patterns.append((url_type, pattern))


def collect_urls(patterns=None, prefix=""):
    if patterns is None:
        patterns = get_resolver().url_patterns
    for entry in patterns:
        if isinstance(entry, URLPattern):
            add_url_pattern(prefix, entry)
        elif isinstance(entry, URLResolver):
            collect_urls(entry.url_patterns, prefix=f"{prefix}{entry.pattern}")

def print_yaml(pattern_type, url):
    print(f"- type: {pattern_type}\n  value: {url}")


# gather pattern_types and urls, dump suitable yaml for each
collect_urls()

seen_urls = set()
for pattern_type, url in url_patterns:
    if url not in seen_urls:
        if pattern_type is None:
            print(f"# unknown url type with value: {url}")
        elif re.match(r'/(?:metrics|health|ready)', url):
            print(f"# suppressing internal observability url: {url}")
        else:
            print_yaml(pattern_type, url)
    # else duplicate url already resolved

        seen_urls.add(url)

# collect non-urls.py urls
static_url = getattr(settings, "STATIC_URL")
if static_url:
    print_yaml('PathPrefix', static_url.rstrip('/'))
