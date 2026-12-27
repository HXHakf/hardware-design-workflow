"""Batch arithmetic for reviewed BOMs. No purchasing, approval or EDA operations."""
from datetime import datetime
from decimal import Decimal
import math
import re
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


def quote_terms(quote):
    if quote is None:
        return None
    require(isinstance(quote, dict), 'quote must be object or null')
    terms = {'minimum_order_quantity': 1, 'order_multiple': 1, **quote}
    for key in ('minimum_order_quantity', 'order_multiple', 'tier_quantity', 'purchase_quantity'):
        require(type(terms.get(key)) is int and terms[key] > 0, f'invalid quote {key}')
    money(terms.get('unit_price'))
    return terms


def purchase_lines(bom):
    """Group only identified board parts. Keep the original evidence untouched."""
    grouped = {}
    for index, row in enumerate(bom):
        code = row.get('lcsc')
        if isinstance(code, str):
            code = code.strip().upper()
        key = ('line', index)
        if not row.get('external') and isinstance(code, str) and re.fullmatch(r'C[0-9]+', code):
            key = ('lcsc', code)
        if key not in grouped:
            grouped[key] = dict(row, component_ids=list(row.get('component_ids', [])),
                                source_rows=[index])
            continue
        first = grouped[key]
        require((first['model'], first['package']) == (row['model'], row['package']),
                f'{code}: inconsistent model or package for one order code')
        first['source_rows'].append(index)
        first['component_ids'].extend(row['component_ids'])
        first['quantity'] += row['quantity']
    return list(grouped.values())


def batch_cost(design, sources):
    """Sum landed quantities once per purchasing line. Fees are for the whole batch."""
    builds = design['build_quantity']
    groups = {'board': {}, 'external': {}, 'fees': {}}
    totals, net, items, missing = {}, {}, [], []

    def add(group, currency, amount):
        values = groups[group]
        values[currency] = values.get(currency, Decimal(0)) + amount
        totals[currency] = totals.get(currency, Decimal(0)) + amount

    for row in purchase_lines(design['bom']):
        group = 'external' if row.get('external') else 'board'
        needed = row['quantity'] * builds
        item = dict(group=group, model=row['model'], package=row['package'], needed=needed,
                    purchase_quantity=None, surplus=None)
        item.update(quantity=row['quantity'], component_ids=row['component_ids'], source_rows=row['source_rows'])
        if row.get('lcsc'):
            item['lcsc'] = row['lcsc']
        items.append(item)
        quotes = [quote_terms(design['bom'][i].get('quote')) for i in row['source_rows']]
        for terms in quotes:
            if terms is not None:
                check_source(terms, sources)
        quote = quotes[0]
        # Keep the rest of the estimate usable. Never silently choose a seller,
        # a price tier or a quotation for a different purchase quantity.
        title = f"{row.get('lcsc') or row['model']} / {row['package']}"
        if any(q != quote for q in quotes[1:]):
            item['review'] = f"{title} 报价不一致或缺失，按合并净用量 {needed} 件复核"
            missing.append(item['review'])
            continue
        if quote is None:
            missing.append(title)
            continue
        minimum, step = quote['minimum_order_quantity'], quote['order_multiple']
        buy = ((max(needed, minimum) + step - 1) // step) * step
        if quote['purchase_quantity'] != buy and len(quotes) > 1:
            item['review'] = f"{title} 合并后应买 {buy} 件，原报价数量为 {quote['purchase_quantity']} 件"
            item['required_purchase_quantity'] = buy
            missing.append(item['review'])
            continue
        require(quote['purchase_quantity'] == buy, 'quote purchase quantity differs from build, order minimum or multiple')
        require(quote['tier_quantity'] <= buy, 'invalid quote pricing tier')
        price = money(quote['unit_price'])
        currency = quote['currency']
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
    # A pre-grouping result for the same files may have charged several minima.
    # Leave unrelated, previously reviewed price bases unchanged.
    lines = purchase_lines(design['bom'])
    if len(lines) != len(design['bom']):
        basis['purchase_groups'] = [line['source_rows'] for line in lines]
    fields = dict(bom_sha256=bom_hash, netlist_sha256=net_hash,
                  quote_basis_sha256=digest(basis))
    current = digest(fields)
    if previous is not None:
        require(previous == current, 'cost basis changed; compare exports, quantities, scope and prices')
    return {**fields, 'sha256': current, 'authorizes_pcb': False}
