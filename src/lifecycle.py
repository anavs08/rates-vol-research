"""Retrospective initial-execution snapshots, not a live position ledger.

CFTC Parts 43/45 v3.2, Appendix A and lifecycle example 1:
original dissemination IDs link to original reports. Amendments are not
corrections to original execution economics. Unknown histories are quarantined.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from audit import upper, value

CORRECTION_FIELDS = (
    'execution_timestamp', 'asset_class', 'unique_product_identifier',
    'notional_amount_leg_1', 'notional_currency_leg_1', 'option_premium_amount',
    'option_premium_currency', 'strike_price', 'strike_price_notation',
    'first_exercise_date', 'expiration_date', 'maturity_date_of_the_underlier',
    'package_indicator', 'non_standardized_term_indicator',
)


def timestamp(x):
    try:
        t = datetime.fromisoformat(x.replace('Z', '+00:00'))
        return t.astimezone(timezone.utc) if t.tzinfo is not None else None
    except (ValueError, AttributeError):
        return None


def initial_executions(records, *, link_only=None):
    """Return candidate original/corrected snapshots and aggregate diagnostics.

    Examine all messages before filtering by execution date or product. Direct
    original-ID links only; malformed/indirect links taint the whole component.
    Corrected economics are retrospective (not known at original execution).
    An optional list receives *additional* order-insensitive hypotheses for
    stress testing missing timestamps. They never enter the strict result.
    """
    by_id, graph = defaultdict(list), defaultdict(set)
    invalid = set()
    counts = Counter()
    for row in records:
        ident = value(row, 'dissemination_identifier')
        parent = value(row, 'original_dissemination_identifier')
        if parent in ('', '0'):
            parent = ''
        counts['messages'] += 1
        if not ident:
            counts['missing_message_id'] += 1
            if parent:
                invalid.add(parent)
            continue
        by_id[ident].append(row)
        graph[ident]
        if parent:
            graph[ident].add(parent)
            graph[parent].add(ident)
    snapshots = []
    seen = set()
    for node in graph:
        if node in seen:
            continue
        stack, component = [node], []
        seen.add(node)
        while stack:
            current = stack.pop()
            component.append(current)
            for neighbor in graph[current]:
                if neighbor not in seen:
                    seen.add(neighbor)
                    stack.append(neighbor)
        counts['components'] += 1
        if any(len(by_id[k]) != 1 or k in invalid for k in component):
            counts['ambiguous_or_orphan_component'] += 1
            continue
        events = [by_id[k][0] for k in component]
        roots = [r for r in events if upper(r, 'action_type') == 'NEWT'
                 and upper(r, 'event_type') == 'TRAD'
                 and value(r, 'original_dissemination_identifier') in ('', '0')]
        if len(roots) != 1:
            counts['no_unique_new_trade_root'] += 1
            continue
        root = roots[0]
        root_id = value(root, 'dissemination_identifier')
        rest = [r for r in events if r is not root]
        if not rest:
            counts['original_unlinked'] += 1
            snapshots.append(root)
            continue
        if any(value(r, 'original_dissemination_identifier') != root_id for r in rest):
            counts['indirect_or_conflicting_links'] += 1
            continue
        actions = {upper(r, 'action_type') for r in rest}
        if actions & {'EROR', 'ERROR', 'REVI', 'REVL'}:
            counts['error_or_revive_quarantined'] += 1
            continue
        if 'MODI' in actions:
            counts['amended_history_quarantined'] += 1
            continue
        if actions - {'CORR', 'TERM'}:
            counts['unknown_action_quarantined'] += 1
            continue
        times = [timestamp(value(r, 'dissemination_timestamp')) for r in [root] + rest]
        if (None in times or len(set(times)) != len(times)
                or any(t <= times[0] for t in times[1:])):
            counts['ambiguous_dissemination_order'] += 1
            # D2 identifies the original, but cannot order sibling corrections.
            # Never relax partially supplied, malformed or inconsistent times.
            if link_only is not None and not any(value(r, 'dissemination_timestamp') for r in events):
                if actions == {'TERM'}:
                    link_only.append(root)
                elif actions == {'CORR'} and len(rest) == 1:
                    candidate = corrected_snapshot(root, rest)
                    if candidate is not None:
                        link_only.append(candidate)
            continue
        ordered = [r for _, r in sorted(zip(times[1:], rest), key=lambda pair: pair[0])]
        corrections = [r for r in ordered if upper(r, 'action_type') == 'CORR']
        # A correction after termination may refer to the terminated contract.
        if corrections and 'TERM' in actions:
            counts['mixed_correction_termination_quarantined'] += 1
            continue
        if not corrections:
            # A later termination does not erase the historical execution price.
            counts['original_later_terminated'] += 1
            snapshots.append(root)
            continue
        latest = corrected_snapshot(root, corrections)
        if latest is None:
            counts['incomplete_or_conflicting_correction'] += 1
            continue
        counts['corrected_initial_execution'] += 1
        snapshots.append(latest)
    return snapshots, dict(counts)


def corrected_snapshot(root, corrections):
    """Use the last complete snapshot only, never fill holes from the root."""
    original_time = timestamp(value(root, 'execution_timestamp'))
    if original_time is None or any(
            timestamp(value(r, 'execution_timestamp')) != original_time
            or value(r, 'event_type')
            or any(not value(r, k) for k in CORRECTION_FIELDS) for r in corrections):
        return None
    latest = dict(corrections[-1])
    latest['original_execution_message_id'] = value(root, 'dissemination_identifier')
    return latest
