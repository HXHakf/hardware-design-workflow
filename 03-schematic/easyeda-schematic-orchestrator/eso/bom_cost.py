"""Batch arithmetic for reviewed BOMs. No purchasing, approval or EDA operations."""
from datetime import datetime
from decimal import Decimal
import math
import sys
from pathlib import Path

from .core import Refused, digest, file_digest


def require(condition, message):
    if not condition:
        raise Refused('design review: ' + message)


def money(value):
    # Compare to the output range directly. math.isfinite() first casts Python ints to float.
    require(type(value) in (int, float) and 0 <= value <= sys.float_info.max, 'invalid amount')
    return Decimal(str(value))


def check_source(quote, sources):
    currency = quote.get('currency')
    require(isinstance(currency, str) and currency.strip() and quote.get('source_id') in sources,
            'quote currency/source required')
    try:
        datetime.fromisoformat(quote['queried_at'].replace('Z', '+00:00'))
    except (AttributeError, KeyError, TypeError, ValueError):
        raise Refused('design review: quote queried_at must be ISO timestamp') from None
    return currency


def amounts(values, divisor=1):
    result = {k: float(v / divisor) for k, v in values.items()}
    require(all(math.isfinite(x) for x in result.values()), 'non-finite subtotal')
    return result


def batch_cost(design, sources):
    """Sum landed quantities once per purchasing line. Fees are for the whole batch."""
    builds = design['build_quantity']
    groups = {'board': {}, 'external': {}, 'fees': {}}
    totals, net, items, missing = {}, {}, [], []

    def add(group, currency, amount):
        values = groups[group]
        values[currency] = values.get(currency, Decimal(0)) + amount
        totals[currency] = totals.get(currency, Decimal(0)) + amount

    for row in design['bom']:
        group = 'external' if row.get('external') else 'board'
        needed = row['quantity'] * builds
        item = dict(group=group, model=row['model'], package=row['package'], needed=needed,
                    purchase_quantity=None, surplus=None)
        items.append(item)
        quote = row.get('quote')
        if quote is None:
            missing.append(row['model'] + ' / ' + row['package'])
            continue
        require(isinstance(quote, dict), 'quote must be object or null')
        minimum = quote.get('minimum_order_quantity', 1)
        step = quote.get('order_multiple', 1)
        require(all(type(n) is int and n > 0 for n in (minimum, step)), 'invalid order minimum or multiple')
        buy = ((max(needed, minimum) + step - 1) // step) * step
        require(type(quote.get('purchase_quantity')) is int and quote['purchase_quantity'] == buy,
                'quote purchase quantity differs from build, order minimum or multiple')
        tier = quote.get('tier_quantity')
        require(type(tier) is int and 0 < tier <= buy, 'invalid quote pricing tier')
        price = money(quote.get('unit_price'))
        currency = check_source(quote, sources)
        add(group, currency, price * buy)
        net[currency] = net.get(currency, Decimal(0)) + price * needed
        item.update(purchase_quantity=buy, surplus=buy-needed, currency=currency,
                    subtotal=float(price * buy), queried_at=quote['queried_at'], source_id=quote['source_id'])

    fees = design.get('batch_fees', [])
    require(isinstance(fees, list), 'batch_fees must be a list')
    categories = set()
    for fee in fees:
        require(isinstance(fee, dict), 'fee row required')
        name = fee.get('category')
        require(isinstance(name, str) and name.strip() == name and name and name not in categories,
                'unique batch fee category required')
        categories.add(name)
        if fee.get('amount') is None:
            missing.append(name)
        else:
            add('fees', check_source(fee, sources), money(fee['amount']))

    require(type(design.get('complete_cost_comparison', False)) is bool, 'complete_cost_comparison must be boolean')
    if 'binding_budget' in design or design.get('complete_cost_comparison'):
        require(not missing, 'binding budget/cost comparison has unknown quotes')
    result = dict(complete=not missing, missing_quotes=missing, build_quantity=builds,
                  known_subtotal=amounts(totals), known_net_per_unit=amounts(net, builds),
                  known_allocated_per_unit=amounts(totals, builds), items=items, batch_fees=fees,
                  subtotals={k: amounts(v) for k, v in groups.items()})
    if 'binding_budget' in design:
        budget = design['binding_budget']
        require(isinstance(budget, dict) and isinstance(budget.get('currency'), str), 'invalid binding budget')
        cur = budget['currency']
        cap = money(budget.get('amount'))
        require(set(totals) == {cur} and totals[cur] <= cap, 'budget exceeded or incompatible currency')
        result['budget_remaining'] = amounts({cur: cap - totals[cur]})
    return result


def cost_basis(checked, bom, netlist, previous=None):
    """Bind the reviewed price basis to the two native exports, without claiming their semantic parity."""
    require(checked['review_mode'] == 'new', 'a reviewed BOM and design are required')
    require(bom and netlist, 'provide distinct BOM and netlist exports')
    bom, netlist = Path(bom), Path(netlist)
    try:
        for path in (bom, netlist):
            require(path.is_file() and path.stat().st_size, 'empty or missing export')
        require(not bom.samefile(netlist), 'provide distinct BOM and netlist exports')
        bom_hash, net_hash = file_digest(bom), file_digest(netlist)
    except OSError as exc:
        raise Refused('design review: could not read both exports') from exc
    design = checked['design']
    basis = {k: design[k] for k in ('build_quantity', 'bom', 'batch_fees', 'binding_budget') if k in design}
    fields = dict(bom_sha256=bom_hash, netlist_sha256=net_hash,
                  quote_basis_sha256=digest(basis))
    current = digest(fields)
    if previous is not None:
        require(previous == current, 'cost basis changed; compare exports, quantities, scope and prices')
    return {**fields, 'sha256': current, 'authorizes_pcb': False}
