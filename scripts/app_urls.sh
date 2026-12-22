#!/bin/bash
set -e

# call url_collector in django context
/app/bin/python /app/manage.py shell -v 0 < /scripts/url_collector.py
