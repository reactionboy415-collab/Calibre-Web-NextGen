# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""Duplicate-books logic for legacy /duplicates route."""
from flask import render_template, flash, redirect, url_for, request
from flask_babel import gettext as _

from . import logger, db, ub, helper
from .cw_login import current_user
from .usermanagement import admin_required


log = logger.create()


def find_duplicate_candidate_ids_sql(settings):
    """Return SQL to find potential duplicate groups.

    Groups by title (always) and optionally author_sort. Returns a list of
    comma-separated book IDs for each group with >1 book.
    """
    parts = ["LOWER(TRIM(title))"]
    if settings.match_author:
        # Fix: wrap the author_sort expression in TRIM() to remove trailing spaces
        # left behind when an ampersand is present (e.g., 'Shelley, Mary & Editor' -> 'Shelley, Mary ')
        parts.append("LOWER(TRIM(CASE WHEN INSTR(author_sort, '&') > 0 THEN SUBSTR(author_sort, 1, INSTR(author_sort, '&') - 1) ELSE author_sort END))")

    group_by = ", ".join(parts)
    return f"SELECT group_concat(id) FROM books GROUP BY {group_by} HAVING count(*) > 1"


def trigger_scan(allow_sync_fallback=True):
    """Queue or run a full duplicate scan.

    Normally called from the /duplicates UI. allow_sync_fallback=False is used
    by the API to avoid freezing gevent workers.
    """
    from .tasks import queue_task
    try:
        from .cwa_db_loader import load_cwa_db
        CWA_DB = load_cwa_db().CWA_DB
        from .duplicate_index import clear_duplicate_index, update_duplicate_index

        # We clear first to ensure the 'needs scan' state is correct if it fails
        settings = CWA_DB().cwa_settings
        clear_duplicate_index(settings)

        task = queue_task("full_duplicate_scan")
        if task:
            log.info("Queued full duplicate scan")
            if request.path.startswith('/api/v1'):
                from flask import jsonify
                return jsonify({"success": True, "queued": True, "message": "Scan queued."})
            flash(_("Duplicate scan queued."), category="success")
            return redirect(url_for('duplicate_index.get_duplicate_groups'))
    except Exception:
        log.error("Could not queue duplicate scan", exc_info=True)

    if not allow_sync_fallback:
        from flask import jsonify
        return jsonify({"error": {"code": "service_unavailable", "message": "Could not queue scan and sync fallback disabled"}}, 503)

    log.warning("Falling back to synchronous duplicate scan")
    update_duplicate_index(settings)
    return redirect(url_for('duplicate_index.get_duplicate_groups'))
