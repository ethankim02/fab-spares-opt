from fabspares.catalog import Catalog, Group, Part


def part(sku, groups, cost=10_000.0, shape=1.0, scale=20_000.0, lead=30.0, cv=0.3, repairable=False, **kw):
    base = dict(sku=sku, name=sku, unit_cost=cost, shape=shape, scale_h=scale, repairable=repairable,
                repair_tat_days=kw.pop("tat", 20.0) if repairable else 0.0, ber_prob=kw.pop("ber", 0.1) if repairable else 0.0,
                lead_days=lead, lead_cv=cv, swap_hours=4.0, expedite_prob=0.8, expedite_days=2.0,
                expedite_premium_frac=0.25, usage=groups)
    base.update(kw)
    return Part(**base)


def small_catalog(slack=(0, 1)):
    groups = {"A": Group("A", 3, slack[0], 5000.0), "B": Group("B", 5, slack[1], 2000.0)}
    parts = [
        part("P1", {"A": 1}, cost=40_000, scale=15_000, lead=60),
        part("P2", {"A": 1, "B": 1}, cost=8_000, scale=25_000, lead=30),
        part("P3", {"B": 2}, cost=3_000, scale=12_000, lead=20, shape=2.5),
    ]
    return Catalog(groups, parts)
