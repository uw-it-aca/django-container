#!/bin/bash
set -e

/app/bin/python /app/manage.py shell -v 0 < /scripts/url_collector.py
